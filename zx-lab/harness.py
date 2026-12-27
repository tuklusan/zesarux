#!/usr/bin/env python3
"""zx-networking lab harness: ZRCP control of instances A=10001 B=10002 C=10003.
Usage as library from test scripts, or CLI:
  harness.py A ocr | A load basic/if1-a.tap [run] | A keys 82 13 | A mem 34512 16
Load = reset-cpu, smartload tap (no autostart), rewrite driver, optional RUN."""
import socket, sys, time, os
LAB = os.path.dirname(os.path.abspath(__file__))
PORTS = {"A": 10001, "B": 10002, "C": 10003}
CAPS, SYM = 135, 136  # UTIL_KEY_CAPS_SHIFT, UTIL_KEY_ALT_L (=symbol shift)

class Spec:
    def __init__(self, name):
        self.name = name; self.port = int(os.environ.get("ZXLAB_ZRCP", PORTS[name]))
        self.s = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        self.s.settimeout(0.5); self.drain()
    def drain(self):
        data = b""
        try:
            while True:
                c = self.s.recv(65536)
                if not c: break
                data += c
        except socket.timeout: pass
        return data.decode(errors="replace")
    def cmd(self, c, wait=0.5):
        self.s.sendall((c + "\n").encode()); time.sleep(wait)
        return self.drain().replace("command> ", "").strip()
    def ocr(self): return self.cmd("get-ocr", 0.8)
    def mem(self, addr, n):
        r = "".join(self.cmd(f"read-memory {addr} {n}", 0.8).split())
        return [int(r[i:i+2], 16) for i in range(0, len(r) - 1, 2)]
    def keys_ascii(self, codes, ms=120):
        self.cmd(f"send-keys-ascii {ms} " + " ".join(str(c) for c in codes),
                 wait=0.3 + len(codes) * ms * 2 / 1000 + 0.5)
    def key_event(self, key, press):
        self.cmd(f"send-keys-event {key} {1 if press else 0}", wait=0.06)
    def tap_key(self, code, hold=0.25):
        """Press+release a raw key (ascii code or UTIL_KEY) via events."""
        self.key_event(code, True); time.sleep(hold); self.key_event(code, False); time.sleep(0.2)
    def extend(self):
        """CAPS+SYMBOL together = EXTEND mode."""
        self.key_event(CAPS, True); self.key_event(SYM, True); time.sleep(0.5)
        self.key_event(SYM, False); self.key_event(CAPS, False); time.sleep(0.2)
    def sym_key(self, code):
        """SYMBOL SHIFT + key (red keyword in E mode, symbol in L mode)."""
        self.key_event(SYM, True); time.sleep(0.08)
        self.key_event(code, True); time.sleep(0.05)
        self.key_event(code, False); self.key_event(SYM, False); time.sleep(0.2)
    def load(self, tap, run=True):
        self.cmd("reset-cpu", 1.0)
        print(self.name, "smartload", self.cmd(f"smartload {os.path.join(LAB, tap)}", 2.0))
        drv = open(os.path.join(LAB, "asm/zxnet.bin"), "rb").read()
        self.cmd(f"write-memory-raw 32768 {drv.hex()}", 1.0)
        if run: self.keys_ascii([82, 13])  # R = RUN keyword, ENTER
    def load_driver_only(self):
        self.cmd("reset-cpu", 1.0)
        drv = open(os.path.join(LAB, "asm/zxnet.bin"), "rb").read()
        self.cmd(f"write-memory-raw 32768 {drv.hex()}", 1.0)
    def wait_ocr(self, needle, timeout=90):
        t0 = time.time(); last = ""
        while time.time() - t0 < timeout:
            last = self.ocr()
            if needle in last: return last
            time.sleep(2)
        return last

if __name__ == "__main__":
    sp = Spec(sys.argv[1].upper()); a = sys.argv[2]
    if a == "ocr": print(sp.ocr())
    elif a == "load": sp.load(sys.argv[3], run=len(sys.argv) > 4)
    elif a == "keys": sp.keys_ascii([int(x) for x in sys.argv[3:]])
    elif a == "mem": print(sp.mem(int(sys.argv[3]), int(sys.argv[4])))
    elif a == "cmd": print(sp.cmd(" ".join(sys.argv[3:])))
