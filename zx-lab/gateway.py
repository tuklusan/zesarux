#!/usr/bin/env python3
"""zx-networking gateway: frame protocol over PulseAudio crossover(s),
TCP relay with routing table, PING/CAT/ERASE/file service, bridging
between multiple attached Spectrums.
Frame: AA*8 D5 dst4 src4 type seq len payload CRC16/CCITT.
Types: 0 DATA 1 ACK 4 PING 5 PONG 6 CATREQ 7 CATREP
       8 ERASEREQ (payload name) 9 ERASEREP (payload status+text)
Pulses: 0=2ms high, 1=4ms high, 4ms low gap, 31200 Hz s16le. TCP only.
Env:
  ZXGW_ADDR=10.0.0.1
  ZXGW_CAP/ZXGW_PLAY   single endpoint Pulse devices (default A crossover)
  ZXGW_ENDPOINTS=cap:play,cap:play   multiple Spectrum endpoints
  ZXGW_LOCAL=10.0.0.2=0,10.0.0.3=1  static local addr -> endpoint
                       (also learned from source addresses)
  ZXGW_NOAUDIO=1       dummy endpoint, TX logged only (blackhole gw)
  ZXGW_ROUTES=10.0.0.3=host:port;10.0.0.4=blackhole;10.0.0.0/24=host:port;default=host:port
  ZXGW_TCP_LISTEN=port, ZXGW_TCP_REMOTE=host:port (legacy default route)
  ZXGW_FILE_ROM=0       serve files slow (default: ROM cassette blocks)
  ZXGW_FILES_DIR=dir    extra files served by name from dir
"""
import os, queue, socket, struct, subprocess, sys, threading, time

GW = bytes(int(x) for x in os.environ.get("ZXGW_ADDR", "10.0.0.1").split("."))
RATE = 31200
FILES = {}  # name -> BASIC program bytes served on GET:<name>, ERASE deletes

def prog_bytes(text):
    line = b'\x00\x0a' + bytes([len(text) + 4]) + b'\x00\xf5"' + text + b'"\x0d'
    return line + b'\x00\x14\x02\x00\xe2\x0d'  # 20 STOP
FILES["prog"] = prog_bytes(b"FROM GATEWAY")
FILES["hello"] = prog_bytes(b"HELLO FILE")
FILE_ROM = os.environ.get("ZXGW_FILE_ROM", "1") != "0"
ROM_CHUNK = 2048
_files_dir = os.environ.get("ZXGW_FILES_DIR")
if _files_dir and os.path.isdir(_files_dir):
    for _n in sorted(os.listdir(_files_dir)):
        _p = os.path.join(_files_dir, _n)
        if os.path.isfile(_p):
            FILES[_n] = open(_p, "rb").read()

def crc16(data):
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc

def frame(dst, src, typ, seq, payload=b""):
    body = dst + src + bytes([typ, seq, len(payload)]) + payload
    return b"\xaa" * 8 + b"\xd5" + body + struct.pack(">H", crc16(body))

def ip(b): return ".".join(str(x) for x in b)

class Audio:
    def __init__(self, idx, cap, play):
        self.idx = idx; self.txlock = threading.Lock(); self.cap = None
        if cap is None:  # NOAUDIO dummy
            self.play = None; return
        env = dict(os.environ)
        self.cap = subprocess.Popen(["parec", "-d", cap,
            "--format=s16le", f"--rate={RATE}", "--channels=1"],
            stdout=subprocess.PIPE, env=env)
        self.play = subprocess.Popen(["pacat", "-d", play,
            "--format=s16le", f"--rate={RATE}", "--channels=1",
            "--latency-msec=50"], stdin=subprocess.PIPE, env=env)
    def tx(self, data):
        if self.play is None:
            print(f"ep{self.idx} TX (noaudio, dropped)", flush=True); return
        out = bytearray()
        def level(v, ms): out.extend(struct.pack("<h", v) * int(RATE * ms / 1000))
        level(-16000, 50)
        for byte in data:
            for i in range(7, -1, -1):
                level(16000, 4 if (byte >> i) & 1 else 2)
                level(-16000, 4)
        level(-16000, 50)
        with self.txlock:
            self.play.stdin.write(bytes(out)); self.play.stdin.flush()
    def tx_rom(self, dst, src, seq, payload):
        """ROM cassette block: pilot 2168T x3223, sync 667/735T,
        flag FF + 16B zx header + payload + XOR, 0=2x855T 1=2x1710T."""
        if self.play is None:
            print(f"ep{self.idx} TX rom (noaudio, dropped)", flush=True); return
        hdr = dst + src + bytes([0, seq]) + struct.pack("<H", len(payload)) + b"\0" * 4
        body = b"\xff" + hdr + payload
        x = 0
        for b in body: x ^= b
        body += bytes([x])
        pulses = [2168] * 3223 + [667, 735]
        for byte in body:
            for i in range(7, -1, -1):
                half = 1710 if (byte >> i) & 1 else 855
                pulses += [half, half]
        out = bytearray(struct.pack("<h", -16000) * int(RATE * 0.05))
        level, cum, prev = 16000, 0, 0
        for dur in pulses:
            cum += dur
            boundary = round(cum * RATE / 3500000)
            out += struct.pack("<h", level) * max(1, boundary - prev)
            prev = boundary; level = -level
        out += struct.pack("<h", level) * int(RATE * 0.05)
        with self.txlock:
            self.play.stdin.write(bytes(out)); self.play.stdin.flush()
    def bits(self):
        # Yields slow-frame bits (int) and ROM cassette bodies (bytes,
        # type 10: dst4 src4 10 seq len16le payload). ROM pulses at
        # 31200Hz: pilot 2168T~=19 samples, sync 667/735T~=6,
        # 0 half 855T~=8, 1 half 1710T~=15. Slow pulses >=62 samples.
        if self.cap is None: return
        state = None; count = 0
        pilot = 0; rom = None; half = None; byte = 0; nbits = 0; sync = 0
        while True:
            chunk = self.cap.stdout.read(4096)
            if not chunk: return
            s = struct.unpack("<%dh" % (len(chunk) // 2), chunk)
            for v in s:
                hi = v > 0
                if state is None: state = hi; count = 1; continue
                if hi == state: count += 1; continue
                # completed run: level=state, length=count
                lvl, n = state, count; state = hi; count = 1
                if lvl and n >= 31:  # slow high pulse 2/4ms
                    ms = n * 1000.0 / RATE
                    if ms >= 1.0:
                        yield 1 if ms >= 3.0 else 0
                    pilot = 0; rom = None; sync = 0; continue
                if n >= 40:  # slow low gap / idle: reset ROM hunt
                    pilot = 0; rom = None; sync = 0; continue
                if rom is None:
                    if sync == 1:
                        if 3 <= n <= 10:  # second sync pulse
                            rom = bytearray(); half = None; byte = 0; nbits = 0
                        sync = 0; pilot = 0
                    elif 13 <= n <= 27:
                        pilot += 1
                    elif pilot > 100 and 3 <= n <= 10:
                        sync = 1
                    else:
                        pilot = 0
                    continue
                # ROM data: pairs of half-pulses
                if half is None: half = n; continue
                bit = 1 if half + n >= 23 else 0; half = None
                byte = (byte << 1) | bit; nbits += 1
                if nbits < 8: continue
                rom.append(byte); byte = 0; nbits = 0
                if len(rom) == 1 and rom[0] != 0xFF:
                    rom = None; pilot = 0; continue
                if len(rom) >= 13:
                    plen = rom[11] | (rom[12] << 8)  # hdr len at 1+10
                    if plen > 8192:
                        rom = None; pilot = 0; continue
                    if len(rom) == 1 + 16 + plen + 1:
                        x = 0
                        for b in rom: x ^= b
                        if x == 0:
                            hdr, payload = bytes(rom[1:17]), bytes(rom[17:17 + plen])
                            yield (hdr[:4] + hdr[4:8] + bytes([10, hdr[9]])
                                   + struct.pack("<H", plen) + payload)
                        rom = None; pilot = 0

def frames(audio):
    shift = 0; nbits = 0; cur = None; need = 0
    for bit in audio.bits():
        if isinstance(bit, bytes):  # ROM cassette body, relay as-is
            yield bit; cur = None; shift = 0; continue
        if cur is None:
            shift = ((shift << 1) | bit) & 0xFFFFFF
            if shift == 0xAAAAD5:
                cur = bytearray(); nbits = 0; byte = 0; need = 11
        else:
            byte = (byte << 1) | bit; nbits += 1
            if nbits == 8:
                cur.append(byte); byte = 0; nbits = 0
                if len(cur) == 11: need = 11 + cur[10] + 2
                if len(cur) >= need:
                    body, crc = bytes(cur[:-2]), struct.unpack(">H", cur[-2:])[0]
                    if crc16(body) == crc and cur[8] <= 9 and cur[10] <= 64:
                        yield body
                    cur = None; shift = 0

# ---------- routing table ----------
def parse_routes():
    routes = []  # (prefixlen, network_int, endpoint or 'blackhole')
    spec = os.environ.get("ZXGW_ROUTES", "")
    for ent in spec.replace(",", ";").split(";"):
        ent = ent.strip()
        if not ent: continue
        dst, _, ep = ent.partition("=")
        dst, ep = dst.strip(), ep.strip()
        if dst == "default":
            routes.append((0, 0, ep))
        elif "/" in dst:
            addr, plen = dst.split("/")
            n = int.from_bytes(bytes(int(x) for x in addr.split(".")), "big")
            routes.append((int(plen), n, ep))
        else:
            n = int.from_bytes(bytes(int(x) for x in dst.split(".")), "big")
            routes.append((32, n, ep))
    remote = os.environ.get("ZXGW_TCP_REMOTE")
    if remote and not any(r[0] == 0 for r in routes):
        routes.append((0, 0, remote))
    return routes

ROUTES = parse_routes()
def route_lookup(dst):
    n = int.from_bytes(dst, "big"); best = None
    for plen, net, ep in ROUTES:
        mask = (0xFFFFFFFF << (32 - plen)) & 0xFFFFFFFF if plen else 0
        if n & mask == net & mask and (best is None or plen > best[0]):
            best = (plen, ep)
    return best[1] if best else None

class TcpRelay:
    """Length-prefixed frame bodies over TCP. Connects to every route
    endpoint, accepts on ZXGW_TCP_LISTEN. Incoming -> on_frame(body, via)."""
    def __init__(self, on_frame):
        self.on_frame = on_frame; self.peers = {}; self.lock = threading.Lock()
        endpoints = {ep for _, _, ep in ROUTES if ep != "blackhole" and not ep.startswith("listen:")}
        for ep in endpoints:
            h, p = ep.rsplit(":", 1)
            threading.Thread(target=self._connect, args=(ep, h, int(p)), daemon=True).start()
        listen = os.environ.get("ZXGW_TCP_LISTEN")
        if listen:
            threading.Thread(target=self._listen, args=(int(listen),), daemon=True).start()
    def _serve(self, conn, label, register=None):
        print(f"TCP relay connected {label}", flush=True)
        if register:
            with self.lock: self.peers[register] = conn
        buf = b""
        try:
            while True:
                data = conn.recv(4096)
                if not data: break
                buf += data
                while len(buf) >= 2:
                    n = struct.unpack(">H", buf[:2])[0]
                    if len(buf) < 2 + n: break
                    body, buf = buf[2:2 + n], buf[2 + n:]
                    if len(body) >= 11:
                        print(f"TCP in via {label} type{body[8]} dst{ip(body[:4])} src{ip(body[4:8])} seq{body[9]}", flush=True)
                        self.on_frame(body, label)
        except OSError as e:
            print("TCP relay rx error:", e, flush=True)
        if register:
            with self.lock:
                if self.peers.get(register) is conn: del self.peers[register]
        conn.close()
    def _listen(self, port):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", port)); srv.listen(5)
        print("TCP relay listen", port, flush=True)
        while True:
            conn, addr = srv.accept()
            threading.Thread(target=self._serve,
                args=(conn, f"listen:{port}<-{addr[0]}:{addr[1]}"),
                kwargs={"register": f"listen:{port}"}, daemon=True).start()
    def _connect(self, ep, host, port):
        while True:
            try:
                conn = socket.create_connection((host, port), timeout=5)
                conn.settimeout(None)
                self._serve(conn, ep, register=ep)
            except OSError as e:
                print(f"TCP relay connect {ep} failed:", e, flush=True)
            time.sleep(2)
    def send(self, endpoint, body):
        with self.lock: conn = self.peers.get(endpoint)
        if conn is None:
            print(f"route {endpoint}: no TCP connection, dropped dst{ip(body[:4])}", flush=True)
            return False
        try:
            conn.sendall(struct.pack(">H", len(body)) + body)
            print(f"relayed via TCP to {endpoint} dst{ip(body[:4])} type{body[8]}", flush=True)
            return True
        except OSError as e:
            print("TCP relay tx failed:", e, flush=True)
            return False

class Gateway:
    def __init__(self):
        if os.environ.get("ZXGW_NOAUDIO"):
            specs = [(None, None)]
        elif os.environ.get("ZXGW_ENDPOINTS"):
            specs = [tuple(e.split(":")) for e in os.environ["ZXGW_ENDPOINTS"].split(",")]
        else:
            specs = [(os.environ.get("ZXGW_CAP", "zx_a_to_b.monitor"),
                      os.environ.get("ZXGW_PLAY", "zx_b_to_a"))]
        self.eps = [Audio(i, c, p) for i, (c, p) in enumerate(specs)]
        self.local = {}  # addr bytes -> endpoint idx
        for ent in os.environ.get("ZXGW_LOCAL", "").split(","):
            if "=" in ent:
                a, i = ent.split("=")
                self.local[bytes(int(x) for x in a.split("."))] = int(i)
        self.q = queue.Queue(); self.pending = []
        self.seq = 1; self.uploads = {}
        self.tcp = TcpRelay(lambda body, via: self.q.put((body, None, via)))
        for a in self.eps:
            threading.Thread(target=self._reader, args=(a,), daemon=True).start()
        print(f"gateway {ip(GW)} up, {len(self.eps)} endpoint(s), "
              f"routes={[(p, ip(n.to_bytes(4,'big')), e) for p, n, e in ROUTES]} "
              f"local={ {ip(k): v for k, v in self.local.items()} }", flush=True)
    def _reader(self, audio):
        for b in frames(audio):
            self.q.put((b, audio.idx, None))
    def ep_for(self, dst, hint=None):
        if hint is not None: return hint
        return self.local.get(dst, 0)
    def send(self, dst, typ, payload=b"", s=None, ep=None):
        if s is None:
            s = self.seq; self.seq = (self.seq + 1) & 0xFF
        e = self.ep_for(dst, ep)
        self.eps[e].tx(frame(dst, GW, typ, s, payload))
        print(f"ep{e} TX type{typ} dst{ip(dst)} seq{s} len{len(payload)}", flush=True)
        return s
    def send_reliable(self, dst, payload, ep=None, fmt="slow"):
        s = self.seq; self.seq = (self.seq + 1) & 0xFF
        for attempt in range(8):
            e = self.ep_for(dst, ep)
            if fmt == "rom":
                self.eps[e].tx_rom(dst, GW, s, payload)
            else:
                self.eps[e].tx(frame(dst, GW, 0, s, payload))
            print(f"ep{e} TX DATA {fmt} dst{ip(dst)} seq{s} len{len(payload)} try{attempt+1}", flush=True)
            deadline = time.time() + (30 if fmt == "rom" else 10)
            while time.time() < deadline:
                try: item = self.q.get(timeout=max(0.1, deadline - time.time()))
                except queue.Empty: break
                b = item[0]
                print(f"RX(ackwait) type{b[8]} dst{ip(b[:4])} src{ip(b[4:8])} seq{b[9]} ep{item[1]}", flush=True)
                if b[8] == 1 and b[9] == s and b[:4] == GW and b[4:8] == dst:
                    return True
                self.pending.append(item)  # not our ACK: handle later
        return False
    def handle(self, body, ingress, via):
        dst, src, typ, s = body[:4], body[4:8], body[8], body[9]
        if typ == 10:  # ROM cassette block, len16le
            ln = struct.unpack("<H", body[10:12])[0]; payload = body[12:12 + ln]
        else:
            ln = body[10]; payload = body[11:11 + ln]
        print(f"RX ep{ingress} via{via} type{typ} dst{ip(dst)} src{ip(src)} seq{s} len{ln}"
              + ("" if typ == 10 else f" {payload!r}"), flush=True)
        if ingress is not None and src != GW:
            if self.local.get(src) != ingress:
                self.local[src] = ingress
                print(f"learned {ip(src)} on ep{ingress}", flush=True)
        if dst == GW or dst == b"\xff\xff\xff\xff":
            self.service(dst, src, typ, s, payload, ingress)
            if dst == b"\xff\xff\xff\xff":  # broadcast to other endpoints
                for i, a in enumerate(self.eps):
                    if i != ingress: a.tx(frame(dst, src, typ, s, payload))
            return
        if dst in self.local:
            e = self.local[dst]
            if e == ingress:
                print(f"dst {ip(dst)} on same ep{ingress}, dropped", flush=True); return
            print(f"bridge ep{ingress}->ep{e} dst{ip(dst)} type{typ}", flush=True)
            if typ == 10:
                self.eps[e].tx_rom(dst, src, s, payload)
            else:
                self.eps[e].tx(frame(dst, src, typ, s, payload))
            return
        ep = route_lookup(dst)
        if ep is None:
            print(f"no route to {ip(dst)}, dropped", flush=True); return
        if ep == "blackhole":
            print(f"route {ip(dst)} -> blackhole, dropped", flush=True); return
        if via == ep:
            print(f"route loop via {ep} for {ip(dst)}, dropped", flush=True); return
        self.tcp.send(ep, body)
    def service(self, dst, src, typ, s, payload, ingress):
        if typ == 4:  # PING
            time.sleep(0.2); self.send(src, 5, b"PONG", s, ep=ingress)
        elif typ == 6:  # CATREQ
            listing = (ip(GW) + " GATEWAY\r").encode() + b"".join(
                f"{n} {len(v)}\r".encode() for n, v in FILES.items())
            time.sleep(0.2); self.send(src, 7, listing[:64], s, ep=ingress)
        elif typ == 8:  # ERASEREQ
            name = payload.decode("ascii", "replace").strip("\r\n \x00")
            if name in FILES:
                del FILES[name]; status, text = 0, f"ERASE OK {name}"
            else:
                status, text = 1, f"ERASE FAIL {name}"
            print(text, flush=True)
            time.sleep(0.2)
            self.send(src, 9, bytes([status]) + text.encode(), s, ep=ingress)
        elif typ == 0:  # DATA
            time.sleep(0.2); self.send(src, 1, b"", s, ep=ingress)  # ACK
            text = payload.decode("ascii", "replace").strip("\r\n ")
            if text.startswith("GET:"):
                name = text[4:].strip(); data = FILES.get(name)
                if data:
                    time.sleep(1.0)
                    if FILE_ROM:
                        # R header (slow) announces total, then ROM
                        # cassette blocks <=2048B, slow ACK each;
                        # driver LOAD recvprog branches on 'R'.
                        hdr = b"R" + struct.pack("<H", len(data)) + name.encode()[:13]
                        self.send_reliable(src, hdr.ljust(16, b"\0"), ep=ingress)
                        for i in range(0, len(data), ROM_CHUNK):
                            time.sleep(0.3)
                            if not self.send_reliable(src, data[i:i + ROM_CHUNK], ep=ingress, fmt="rom"):
                                print("ROM serve failed at", i, flush=True); break
                    else:
                        hdr = b"F" + struct.pack("<H", len(data)) + name.encode()[:13]
                        self.send_reliable(src, hdr.ljust(16, b"\0"), ep=ingress)
                        for i in range(0, len(data), 16):
                            time.sleep(0.3)
                            self.send_reliable(src, data[i:i + 16], ep=ingress)
                    print("served", name, len(data), "rom" if FILE_ROM else "slow", flush=True)
                else:
                    print("GET unknown file", name, flush=True)
            elif len(payload) == 16 and payload[0:1] == b"F":
                total = struct.unpack("<H", payload[1:3])[0]
                name = payload[3:].split(b"\0")[0].decode("ascii", "replace")
                if 0 < total <= 16384 and name:
                    self.uploads[src] = [name, total, bytearray()]
                    print(f"upload start {name} {total} from {ip(src)}", flush=True)
            elif src in self.uploads:
                name, total, buf = self.uploads[src]
                buf.extend(payload)
                if len(buf) >= total:
                    FILES[name] = bytes(buf[:total]); del self.uploads[src]
                    print(f"upload stored {name} {total}", flush=True)
    def run(self):
        while True:
            if self.pending:
                body, ingress, via = self.pending.pop(0)
            else:
                body, ingress, via = self.q.get()
            self.handle(body, ingress, via)

if __name__ == "__main__":
    Gateway().run()
