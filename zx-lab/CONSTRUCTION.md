# zx-networking lab construction set

Portable two-node lab: each node = one patched ZEsarUX 48K
(virtual Spectrum user) + one gateway, EAR/MIC crossover in
PulseAudio, gateways linked by TCP over Tailscale. Same
construction runs on (1) two GitHub `ubuntu-latest` runners
(14 min timeout = 15-min proof budget; ubuntu-slim failed:
unprivileged container, no sudo/TUN for Tailscale), (2) two Oracle Cloud VMs (permanent),
(3) any two Linux hosts. Only provisioning and peer address
change between them; node software is identical.

## Topology and addressing

```
Node A                                Node B
Spectrum 10.0.0.2                     Spectrum 10.0.0.3
  MIC out -> sink spec_to_gw            MIC out -> sink spec_to_gw
  EAR in  <- sink gw_to_spec.monitor    EAR in  <- sink gw_to_spec.monitor
Gateway 10.0.0.1                      Gateway 10.0.0.254
  cap spec_to_gw.monitor                cap spec_to_gw.monitor
  play gw_to_spec                       play gw_to_spec
  TCP listen 10101  <--- Tailscale ---> TCP remote zx-a:10101
```
Half-duplex pin-28 node inside each Spectrum; gateway speaks
slow frames + ROM cassette blocks to its Spectrum, length-
prefixed frames over TCP to peer gateway. Routing: non-local
destination -> TCP peer (legacy default route), local -> endpoint.

## Node software (zx-lab/, committed in tuklusan/zesarux)

- `node.py a|b <peer-host>` — whole node: private PulseAudio,
  ZEsarUX, gateway, test sequence, exit code. Env `ZESARUX`
  overrides binary path.
- `gateway.py` — gateway (env ZXGW_ADDR/CAP/PLAY/TCP_LISTEN/
  TCP_REMOTE/ROUTES/FILES_DIR/FILE_ROM).
- `harness.py` — ZRCP control (port 10001 both nodes).
- `asm/zxnet.bin` — resident driver, loaded at 32768 after
  every smartload (TAPs must not autostart).
- `basic/relay-{load,save}-{a,b}.tap` — cross-node SAVE/LOAD.
- `games/FalldownForever.tap` — game payload for later phases.
- Patched ZEsarUX binary + ROMs beside it: prebuilt
  beta-1.0.0 linux-amd64 asset (has --enable-external-audio,
  pin-28 model), or build from tuklusan/zesarux main:
  `cd src && ./configure --disable-caca --disable-aa
  --disable-cursesw && make -j4` (needs libpulse-dev,
  libsndfile1-dev). Prebuilt saves ~2 min of the 15.

ZEsarUX flags (both nodes): `--noconfigfile --vo null
--ao pulse --machine 48k --beepermicmode 3
--enable-external-audio --enable-remoteprotocol
--remoteprotocol-port 10001`, env PULSE_SINK=spec_to_gw,
PULSE_SOURCE=gw_to_spec.monitor, private HOME and
XDG_RUNTIME_DIR. Pulse sinks mono 31200 Hz, no
module-stream-restore (it reroutes by app name).

Packages: `pulseaudio libpulse0 libsndfile1` (+ build deps
only if compiling). Python 3 stdlib only for gateway/node.

## Rendezvous: Tailscale

Runners/VMs have no inbound ports (runners) or should not
expose them (VMs); both join tailnet outbound, gateway TCP
then flows direct (WireGuard) or via DERP relay. Hostnames
zx-a / zx-b (MagicDNS) are the peer addresses; no IP
hardcoding, identical on runners and VMs.

GitHub: `tailscale/github-action@v3`, ephemeral node,
hostname zx-a/zx-b, tag tag:ci, OAuth client secrets
TS_OAUTH_CLIENT_ID / TS_OAUTH_SECRET (scope auth_keys).
VMs: install tailscale, `tailscale up --hostname=zx-a`
(authkey or interactive), enable tailscaled systemd unit.
ACL: allow tag:ci -> tag:ci tcp:10101 (and VM tags likewise);
nothing else needs opening. Oracle security lists: no
inbound rules required at all with Tailscale.

## Proof run: two ubuntu-latest runners, 14-min timeout — DONE 2026-12-27

Workflow `runner-lab.yml` -> `.github/workflows/runner-lab.yml`
in tuklusan/zesarux, workflow_dispatch only. Matrix a/b,
timeout-minutes 14. Budget: checkout+Tailscale ~1 min,
apt ~1 min, download ZEsarUX ~15 s, peer wait <=5 min
(usually <1), node sequence <=10 min (timeout 600 s):
B SAVE -> A LOAD+RUN 100, A SAVE -> B LOAD+RUN 100,
then game phases: Falldown Forever 1026B single ROM block
B->A, then A->B. Gateway decodes ROM cassette block from its
Spectrum (type10 relay body), TCP relays, far gateway
re-emits ROM block to its Spectrum; slow ACK returns.
Receiver staging byte-identical (sha256 bdbd99d20d53a045...)
and game running (PC in 34048..35044) required. Phase sync
TCP 10102. Exit 0 both jobs = relay + game LOAD proven both
directions. Local two-node loopback game-only RESULT OK both
2026-12-28; cross-runner run #4 SUCCESS (below).

Terms: bounded CI test of repo software, exits when done;
not a long-running service (6 h hosted cap).

## Permanent: two Oracle Cloud VMs

1. Provision: 2x VM.Standard.A1.Flex (ARM, Always Free) or
   E2.1.Micro (x86) — note beta asset is amd64; on ARM build
   ZEsarUX from source (same configure/make) or use x86 shape
   with prebuilt asset. Ubuntu 24.04, 1 OCPU/2-4 GB enough.
   VCN: no inbound ports needed (Tailscale outbound); SSH
   from your IP only.
2. Packages: `apt install pulseaudio libpulse0 libsndfile1
   python3 tailscale` (+ build deps on ARM).
3. `tailscale up --hostname=zx-a` / `zx-b`, tag as desired.
4. Copy zx-lab/ + zesarux binary/ROMs to /opt/zx-lab,
   user zxnet, XDG_RUNTIME_DIR=/run/zxnet.
5. systemd unit per node (Restart=on-failure):
   `ExecStart=/usr/bin/python3 /opt/zx-lab/node.py a zx-b`
   for a long-running node replace test sequence with serve
   loop (gateway already long-running; Spectrum program =
   chat/serve BASIC). node.py test sequence is the proof;
   permanent node keeps Pulse+ZEsarUX+gateway parts identical.
6. Verify: `tailscale ping zx-b`, gateway log shows TCP
   connect, BASIC `LOAD *"n";"10.0.0.3";"prog"` across nodes,
   byte-identity + RUN at receiver.
7. Teardown: stop units, `tailscale logout`, delete VMs;
   ephemeral runner nodes remove themselves from tailnet.


## Achieved (verified)

- Run #1 52157553022 ubuntu-slim: FAIL Tailscale join (no sudo/TUN).
- Run #2 52158464713 ubuntu-latest: rendezvous+peer proven,
  node FAIL both sides: sequence deadlock (both LOAD first),
  LOAD returns blank editor (must RUN 100), gateway missing
  ZXGW_LOCAL, TCP listen 127.0.0.1 + accepted peer unregistered.
- Fixes: phase sync TCP 10102 tokens A_LOAD_READY/A_PHASE1_DONE/
  B_LOAD_READY/B_PHASE2_DONE; phase1 B SAVE -> A LOAD+RUN 100
  (HELLO FROM PROG/PROG RAN OK), phase2 A SAVE -> B LOAD+RUN 100
  (HELLO FROM PROG A/PROG A RAN OK); installed prog detected in
  BASIC memory; ZXGW_LOCAL set; gateway bind 0.0.0.0, accepted
  peer registered listen:port default route, listen: not dialled.
  Local two-node loopback RESULT OK both, 260 s. Commit 3f2c4ab5.
- Run #3 52163720167 SUCCESS 2026-12-27 20:01:34-20:06:19Z
  (~4.5 min): both jobs node (a,zx-b)/(b,zx-a) success, all steps
  (secrets check, Tailscale ephemeral join, packages, patched
  ZEsarUX, peer wait, Run node, Logs). Artifacts zx-node-a-logs
  2173B, zx-node-b-logs 2174B. Cross-runner relay LOAD both
  directions proven. Evidence: runner-lab/evidence/
  run-52163720167-evidence.png (rendered from GitHub API data;
  browser screenshot not captured) + run URL above.
  Game phase added after run #3, locally proven.
- Run #4 52178196342 SUCCESS 2026-12-27 22:03:06-22:11:13Z
  (~8 min, inside 14-min budget), both jobs success, artifacts
  zx-node-a-logs 2237B / zx-node-b-logs 2229B. Node exit 0 both
  sides = prog phases plus Falldown Forever 1026B single ROM
  block B->A and A->B through gateways over Tailscale, receiver
  staging byte-identical (sha256 bdbd99d20d53a045...) and game
  running (PC in 34048..35044). Cross-runner game LOAD proven.
  https://github.com/tuklusan/zesarux/actions/runs/52178196342

Tailscale setup actually used: free account, policy tagOwners
tag:ci=[autogroup:admin], default grant *->* (covers
tag:ci->tag:ci tcp:10101+10102; tighten later if desired),
OAuth client under Settings > Trust credentials, scope
auth_keys Write, tag tag:ci -> repo secrets
TS_OAUTH_CLIENT_ID/TS_OAUTH_SECRET. Workflow pushed via
browser (connector lacks workflow permission), dispatch once,
queue size 1.

## Recreate on fresh pair of actual machines (checklist)

Generic Linux pair or Oracle pair — identical after provisioning.
Oracle: 2x Ubuntu 24.04, E2.1.Micro x86 (prebuilt asset) or
A1.Flex ARM (build ZEsarUX: apt libpulse-dev libsndfile1-dev
build-essential; clone tuklusan/zesarux; cd src; ./configure
--disable-caca --disable-aa --disable-curses --disable-cursesw
--disable-sdl && make -j4; copy src/zesarux + ROMs to zx-lab/).
VCN/security list: SSH from your IP only, NO inbound 10101/10102
(Tailscale outbound only).

Both machines:
1. `runner-lab/scripts/install-node.sh a` on machine A,
   `install-node.sh b` on B (apt pulseaudio libpulse0
   libsndfile1 python3, Tailscale, clone repo to /opt/zesarux,
   beta ZEsarUX binary+ROMs, verify --enable-external-audio).
2. `sudo tailscale up --hostname=zx-a --advertise-tags=tag:ci`
   (B: zx-b). Verify `tailscale ping zx-b` from A and reverse.
3. Proof, start both within ~1 min:
   A: `cd /opt/zesarux/zx-lab && timeout 600 python3 node.py a zx-b`
   B: `cd /opt/zesarux/zx-lab && timeout 600 python3 node.py b zx-a`
   Expect both `RESULT OK`, screens HELLO FROM PROG/PROG RAN OK
   and HELLO FROM PROG A/PROG A RAN OK, exit 0, ~4-5 min.
   Logs in zx-lab/logs/ (pulse/zesarux/gateway).
4. Permanent: install scripts/zx-node.service (edit ROLE/PEER),
   replace node.py test sequence with serve/chat BASIC for
   long-running node; Pulse+ZEsarUX+gateway parts unchanged.
5. Teardown: stop service, `tailscale logout`, delete VMs /
   remove /opt/zesarux. Ephemeral runner nodes self-remove.

Exact scripts: runner-lab/scripts/install-node.sh,
zx-node.service; node software zx-lab/{node.py,gateway.py,
harness.py,asm/zxnet.bin,basic/relay-*.tap,games/} in repo
main; workflow .github/workflows/runner-lab.yml (copy in
runner-lab/runner-lab.yml). Bundle: runner-lab-bundle.tar.gz
in Drive muse.ai/zx-networking.
