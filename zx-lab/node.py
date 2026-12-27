#!/usr/bin/env python3
"""One zx-networking node: PulseAudio crossover + ZEsarUX + gateway.

Usage: node.py a|b <peer-tailnet-host> 
  a: Spectrum 10.0.0.2, gateway 10.0.0.1,  TCP listen 10101
  b: Spectrum 10.0.0.3, gateway 10.0.0.254, TCP remote peer:10101
Sequence: relay LOAD prog from peer, then SAVE prog to peer
(B first, then A; fixed offsets coordinate the two runners).
Exit 0 only if received program runs (HELLO FROM PROG / PROG RAN OK
or HELLO FROM PROG A / PROG A RAN OK) and SAVE DONE seen.
Portable: same script on GitHub runner or Oracle VM; only the
peer address and ZESARUX binary path change (env ZESARUX).
"""
import base64, glob, os, socket, subprocess, sys, time, signal
LAB = os.path.dirname(os.path.abspath(__file__))
for b64 in glob.glob(os.path.join(LAB, "**", "*.b64"), recursive=True):
    out = b64[:-4]
    if not os.path.exists(out):
        open(out, "wb").write(base64.b64decode(open(b64).read()))
ROLE, PEER = sys.argv[1], sys.argv[2]
ZESARUX = os.environ.get("ZESARUX", os.path.join(LAB, "zesarux"))
RUN = os.path.join(LAB, "run"); LOGS = os.path.join(LAB, "logs")
os.makedirs(RUN, exist_ok=True); os.makedirs(LOGS, exist_ok=True)
os.chmod(RUN, 0o700)
ENV = dict(os.environ, XDG_RUNTIME_DIR=RUN)
procs = []
def spawn(cmd, env, logname):
    log = open(os.path.join(LOGS, logname), "wb")
    p = subprocess.Popen(cmd, env=env, stdout=log, stderr=log)
    procs.append(p); return p
# PulseAudio private server, crossover sinks spec<->gw at 31200 Hz
pa_conf = os.path.join(LAB, "pulse.pa")
open(pa_conf, "w").write(
    "load-module module-native-protocol-unix\n"
    "load-module module-null-sink sink_name=spec_to_gw rate=31200 channels=1\n"
    "load-module module-null-sink sink_name=gw_to_spec rate=31200 channels=1\n")
spawn(["pulseaudio", "--exit-idle-time=-1", "-n", "-F", pa_conf], ENV, "pulse.log")
for _ in range(50):
    if subprocess.run(["pactl", "info"], env=ENV, capture_output=True).returncode == 0:
        break
    time.sleep(0.2)
# ZEsarUX: MIC out -> spec_to_gw, EAR in <- gw_to_spec.monitor
home = os.path.join(LAB, "home"); os.makedirs(home, exist_ok=True)
spawn([ZESARUX, "--noconfigfile", "--vo", "null", "--ao", "pulse",
       "--machine", "48k", "--beepermicmode", "3", "--enable-external-audio",
       "--enable-remoteprotocol", "--remoteprotocol-port", os.environ.get("ZXLAB_ZRCP","10001")],
      dict(ENV, HOME=home, PULSE_SINK="spec_to_gw",
           PULSE_SOURCE="gw_to_spec.monitor"), "zesarux.log")
# Gateway
gw_env = dict(ENV, ZXGW_CAP="spec_to_gw.monitor", ZXGW_PLAY="gw_to_spec")
if ROLE == "a":
    gw_env.update(ZXGW_ADDR="10.0.0.1", ZXGW_LOCAL="10.0.0.2=0", ZXGW_TCP_LISTEN=os.environ.get("ZXLAB_TCP","10101"), ZXGW_ROUTES="default=listen:"+os.environ.get("ZXLAB_TCP","10101"))
else:
    gw_env.update(ZXGW_ADDR="10.0.0.254", ZXGW_LOCAL="10.0.0.3=0",
                  ZXGW_TCP_REMOTE=PEER+":"+os.environ.get("ZXLAB_TCP","10101"))
spawn(["python3", os.path.join(LAB, "gateway.py")], gw_env, "gateway.log")
time.sleep(5)
sys.path.insert(0, LAB)
from harness import Spec
spec = Spec("A")
# Phase sync side-channel TCP 10102 (A listens, B connects, retries)
SYNC=int(os.environ.get("ZXLAB_SYNC","10102"))
if ROLE=="a":
    srv=socket.socket(); srv.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
    srv.bind(("0.0.0.0",SYNC)); srv.listen(1); srv.settimeout(600)
    conn,_=srv.accept(); conn.settimeout(600)
else:
    conn=None; t0=time.time()
    while time.time()-t0<600:
        try: conn=socket.create_connection((PEER,SYNC),timeout=5); break
        except OSError: time.sleep(2)
    if not conn: print("sync connect FAIL",flush=True); sys.exit(1)
    conn.settimeout(600)
buf=b""
def send_tok(t): conn.sendall((t+"\n").encode()); print(ROLE,"sync>",t,flush=True)
def wait_tok(t):
    global buf
    while (t+"\n").encode() not in buf:
        d=conn.recv(4096)
        if not d: raise RuntimeError("sync closed waiting "+t)
        buf+=d
    print(ROLE,"sync<",t,flush=True)
ok=True
def phase(tap,needle,timeout=300):
    global ok
    print(ROLE,"load",tap,flush=True)
    spec.load(os.path.join("basic",tap),run=True)
    scr=spec.wait_ocr(needle,timeout)
    print(ROLE,"screen:\n",scr,flush=True)
    if needle not in scr: ok=False; print(ROLE,"FAIL missing",needle,flush=True)
    return scr

def wait_installed(needle,timeout=300):
    # LOAD installs prog and returns to blank editor (no copyright OCR).
    # Detect installed program text in BASIC area, then settle.
    t0=time.time(); nb=list(needle.encode())
    while time.time()-t0<timeout:
        mem=spec.mem(23755,1200)
        if any(mem[i:i+len(nb)]==nb for i in range(len(mem)-len(nb))):
            time.sleep(3); return True
        time.sleep(3)
    return False
def load_and_run(tap,hello,ran,ready_tok=None):
    # LOAD installs program, returns to editor; must RUN it
    global ok
    print(ROLE,"load",tap,flush=True)
    spec.load(os.path.join("basic",tap),run=ready_tok is None)
    if ready_tok:
        send_tok(ready_tok); spec.keys_ascii([82,13])
    if not wait_installed(hello):
        ok=False; print(ROLE,"FAIL load never installed",flush=True); return
    spec.keys_ascii([82,49,48,48,13])  # RUN 100 (avoid re-SAVE at line30)
    scr=spec.wait_ocr(ran,60)
    print(ROLE,"run screen:\n",scr,flush=True)
    if hello not in scr or ran not in scr:
        ok=False; print(ROLE,"FAIL missing",hello,"/",ran,flush=True)
try:
    if ROLE=="b":
        wait_tok("A_LOAD_READY")
        phase("relay-save-b.tap","SAVE DONE")          # phase1 B SAVE
        wait_tok("A_PHASE1_DONE")
        load_and_run("relay-load-b.tap","HELLO FROM PROG A","PROG A RAN OK",ready_tok="B_LOAD_READY")  # phase2 B LOAD
        send_tok("B_PHASE2_DONE")
    else:
        # start LOAD in background? LOAD blocks in Spectrum, harness only loads tap;
        # signal ready just before running load tap via load_and_run sequence:
        # load tap without RUN, signal, then RUN
        print(ROLE,"load relay-load-a.tap",flush=True)
        spec.load(os.path.join("basic","relay-load-a.tap"),run=False)
        send_tok("A_LOAD_READY")
        spec.keys_ascii([82,13])
        if not wait_installed("HELLO FROM PROG"):
            ok=False; print(ROLE,"FAIL phase1 load timeout",flush=True)
        if ok:
            spec.keys_ascii([82,49,48,48,13])  # RUN 100
            scr=spec.wait_ocr("PROG RAN OK",60)
            print(ROLE,"run screen:\n",scr,flush=True)
            if "HELLO FROM PROG" not in scr or "PROG RAN OK" not in scr: ok=False
        send_tok("A_PHASE1_DONE")
        wait_tok("B_LOAD_READY")
        phase("relay-save-a.tap","SAVE DONE")          # phase2 A SAVE
        wait_tok("B_PHASE2_DONE")
except Exception as e:
    ok=False; print(ROLE,"EXCEPTION",repr(e),flush=True)
print(ROLE,"RESULT","OK" if ok else "FAIL",flush=True)
for p in procs: p.send_signal(signal.SIGTERM)
sys.exit(0 if ok else 1)
