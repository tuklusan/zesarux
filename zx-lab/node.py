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
import base64, glob, os, subprocess, sys, time, signal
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
       "--enable-remoteprotocol", "--remoteprotocol-port", "10001"],
      dict(ENV, HOME=home, PULSE_SINK="spec_to_gw",
           PULSE_SOURCE="gw_to_spec.monitor"), "zesarux.log")
# Gateway
gw_env = dict(ENV, ZXGW_CAP="spec_to_gw.monitor", ZXGW_PLAY="gw_to_spec")
if ROLE == "a":
    gw_env.update(ZXGW_ADDR="10.0.0.1", ZXGW_TCP_LISTEN="10101")
else:
    gw_env.update(ZXGW_ADDR="10.0.0.254",
                  ZXGW_TCP_REMOTE=f"{PEER}:10101")
spawn(["python3", os.path.join(LAB, "gateway.py")], gw_env, "gateway.log")
time.sleep(5)
sys.path.insert(0, LAB)
from harness import Spec
spec = Spec("A")  # ZRCP 10001 on both nodes
ok = True
def phase(tap, needle, timeout=240):
    global ok
    print(ROLE, "load", tap, flush=True)
    spec.load(os.path.join("basic", tap), run=True)
    scr = spec.wait_ocr(needle, timeout)
    print(ROLE, "screen:\n", scr, flush=True)
    if needle not in scr:
        ok = False; print(ROLE, "FAIL missing", needle, flush=True)
    return scr
if ROLE == "b":
    time.sleep(15)          # let A reach LOAD wait
    phase("relay-save-b.tap", "SAVE DONE")
    phase("relay-load-b.tap", "HELLO FROM PROG A")
else:
    phase("relay-load-a.tap", "HELLO FROM PROG")
    spec.keys_ascii([82, 13])   # RUN installed program
    scr = spec.wait_ocr("PROG RAN OK", 30)
    print(ROLE, "run screen:\n", scr, flush=True)
    if "PROG RAN OK" not in scr: ok = False
    phase("relay-save-a.tap", "SAVE DONE")
print(ROLE, "RESULT", "OK" if ok else "FAIL", flush=True)
for p in procs:
    p.send_signal(signal.SIGTERM)
sys.exit(0 if ok else 1)
