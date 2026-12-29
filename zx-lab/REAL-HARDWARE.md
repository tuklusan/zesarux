# Real-hardware prototype: buy / build list

Goal: first real Spectrum 48K on the network through a Pi gateway.
Stage 1 zero-solder USB-audio (prove levels/polarity/protocol on real
pin 28), stage 2 GPIO + LM393 comparator (timing-exact, the keeper).
Software already exists: `pi-router/` (gateway.py, cassette_codec.py,
gpio_if.py, install.sh, CIRCUIT.md). Nothing here is bought yet;
prices approx. US list / generic retail, Dec 2026, check stock —
Pi Zero 2 W lists $15 but is widely sold out; Pi 4 1GB lists $35.

Assumed already owned: ZX Spectrum 48K (Issue 2 or 3 — note which,
bias differs), its PSU, TV/display, a way to load the driver TAP
(see "Getting the driver in"), home network with Ethernet or Wi-Fi.

## Stage 1 — zero-solder USB-audio gateway

### Buy list (one endpoint)

| # | Part | Spec that matters | Qty | Approx |
|---|------|-------------------|-----|--------|
| 1 | Raspberry Pi 4 Model B 1GB (preferred: Ethernet, 4x USB-A, pigpio works) or Pi 3B+/Zero 2 W if in stock. Avoid Pi 5 for stage 2: pigpio does not support its RP1 GPIO | 64-bit Pi OS Lite | 1 | $35 (Zero 2 W $15) |
| 2 | Pi PSU | 5V/3A USB-C (Pi 4) official or equivalent; undervoltage = audio/GPIO glitches | 1 | $8-13 |
| 3 | microSD | 16-32GB, A1/A2, reputable brand | 1 | $6-10 |
| 4 | USB audio dongle | **Must have separate line-in and line-out 3.5mm**, class-compliant USB Audio, native 44100/48000 (31200 unlikely). CM108/CM119-based or UGREEN/Sabrent-style with mic+headphone jacks only if mic-in can be used with series cap (below) — line-in strongly preferred, mic jacks carry 2-3V electret bias | 1 | $8-15 |
| 5 | 3.5mm mono plugs / leads | Spectrum EAR/MIC are mono sockets. Buy 2x mono plug-to-bare-wire or cut a mono lead; stereo plugs can short/misalign — if used, wire tip+ring together and verify | 2 | $3-6 |
| 6 | Screened 2-core audio cable | ~1m, screen = ground | 1 | $3-5 |
| 7 | Inline resistor leads / small parts | 10k, 1k resistors (1/4W) — for zero-solder, use pre-wired resistor leads or screw-terminal breakout; a breadboard + jumper wires is easier and still solderless | 2+2 | $2-5 |
| 8 | Breadboard + jumper wires (M-M, M-F) | Half-size; also reused stage 2 | 1 set | $6-10 |
| 9 | Ethernet cable | Pi to router; Wi-Fi acceptable, Ethernet preferred for relay | 1 | $3-5 |
| 10 | Optional: 600 ohm 1:1 audio isolation transformers | Only if hum/ground loop heard/seen; audio path only | 2 | $4-8 ea |
| 11 | Optional: 10uF non-polar capacitor | Only if dongle has mic-in only (blocks electret bias). Not 100nF-1uF: tau too short, distorts slow frames | 1 | $1 |

Stage 1 total: roughly **$75-110** with Pi 4, less if Pi/PSU/SD owned.

### Wiring (text diagram)

```
 Spectrum MIC o--[10k]------------------> dongle LINE-IN tip
 Spectrum EAR o--+--[1k]-- GND
                 +--[10k]-- dongle LINE-OUT tip   (~-20 dB divider)
 Spectrum GND o----------- dongle GND sleeve / Pi GND (common)
```
All joints breadboard/screw terminals, no solder. Screen of cable =
ground, connected at both ends, kept short.

### Levels and safety (pin 28)

- EAR, MIC, speaker share ULA pin 28: half-duplex, gateway hears its
  own TX on MIC. `ZXGW_ECHO_MUTE=1` on real hardware.
- Never drive EAR from a low-impedance source without divider/series
  R. Drive at EAR socket **<= 2 Vpp, target ~1 Vpp** (tape level).
  Set with `alsamixer` + `ZXGW_AMPLITUDE`, measure if a scope/meter
  is available; otherwise start low, raise until LD-BYTES locks.
- MIC out is attenuated beeper-derived, order 100s of mV into high-Z.
  Line-in threshold in software: `ZXGW_THRESHOLD`.
- Wire with everything powered off, common ground first. One gateway
  endpoint per Spectrum.

### Build steps

1. Image Raspberry Pi OS Lite 64-bit (Pi Imager: hostname, SSH,
   Wi-Fi/Ethernet set in OS customisation).
2. Copy `pi-router/` to Pi, `sudo ./install.sh` (installs python3,
   alsa-utils, pigpio attempt, zxgw user, /opt/zxgw,
   /etc/zxgw/zxgw.conf, codec tests, systemd unit).
3. `arecord -l` / `aplay -l` find dongle; edit `/etc/zxgw/zxgw.conf`:
   `ZXGW_BACKEND=alsa`, `ZXGW_CAP=plughw:1,0`, `ZXGW_PLAY=plughw:1,0`
   (actual card number), `ZXGW_RATE=` dongle native rate (44100 or
   48000; resampling smears 244us cassette half-pulses, last resort),
   `ZXGW_ECHO_MUTE=1`, `ZXGW_ADDR=10.0.0.1`, `ZXGW_TCP_LISTEN=10101`.
4. Wire per diagram, power Pi, `sudo systemctl start zxgw`,
   `journalctl -u zxgw -f`.
5. Load driver on Spectrum (below), run test sequence.

## Stage 2 — GPIO + LM393 comparator (keeper)

### Buy list (adds to stage 1; Pi/breadboard/cable reused)

| # | Part | Spec | Qty | Approx |
|---|------|------|-----|--------|
| 1 | LM393 dual comparator | DIP-8 for breadboard (LM393N/P). Second half spare/second endpoint | 2 (one spare) | $0.50-1 ea |
| 2 | Resistors 1/4W assortment | Values used: 10k, 100k, 1M, 82k, 22k, 4.7k x2, 2.2k (alt 4.7k shunt) | 1 kit | $5-10 |
| 3 | 10k trimpot | Threshold trim if fixed 82k/22k (0.70V) does not straddle measured MIC swing | 1 | $1-2 |
| 4 | BAT54S clamp diode (or 2x 1N4148) | Clamp comparator input to 3V3/GND | 1-2 | $1 |
| 5 | 100nF ceramic capacitor | LM393 supply decoupling at chip | 2 | $1 |
| 6 | Female-female Dupont jumpers | Pi GPIO header to breadboard | 1 set | $4-6 |
| 7 | Optional: DIP-8 socket, small perfboard/stripboard + header | Make it permanent after breadboard proof | 1 | $3-6 |
| 8 | Optional but valuable: cheap USB oscilloscope / logic analyser | Measure MIC swing, EAR Vpp, edge chatter. Multimeter minimum (continuity, DC levels, PSU rails) | 1 | $15-60 / $10-20 |

Stage 2 adds roughly **$15-30** (without scope).

### Wiring (text diagram, from pi-router/CIRCUIT.md)

```
 Spectrum                                  Raspberry Pi
 --------                                  ------------
 MIC o----[10k]----+-----------> LM393 IN+ (pin 3)
                   +--[100k]-- GND
                   +--[BAT54S clamp to 3V3/GND]
                   ^   hysteresis: LM393 OUT --[1M]-- back to IN+
 LM393 IN- (pin 2) <-- 3V3 --[82k]--+--[22k]-- GND   (0.70 V;
                                        or 10k trimpot wiper)
 LM393 OUT (pin 1, open collector) ----+----> GPIO17 (RX, BCM)
                                       +--[4.7k]-- 3V3 (pull-up, NOT 5V)
 LM393 V+ (pin 8) = Pi 5V, 100nF to GND at chip; GND pin 4 = GND
 Unused comparator: IN+ to GND, IN- to 3V3.

 EAR o----+--[2.2k]-- GND
          +--[4.7k]-- GPIO27 (TX, BCM, 3.3V logic)  (~1.05 Vpp unloaded)
 GND o---------------- Pi GND (common, screened cable, screen=GND)
```

- RX: MIC high -> GPIO high as drawn; if inverted,
  `ZXGW_GPIO_RX_INVERT=1`. Threshold 0.70V referred to pin 28;
  measure MIC low/high, trim midway if needed. 1M feedback = tens of
  mV hysteresis against edge chatter.
- TX: 4.7k/2.2k from 3.3V = ~1.05 Vpp at EAR unloaded, source ~1.5k,
  contention <1mA. If lock marginal and EAR well under 1 Vpp, shunt
  2.2k -> 4.7k (~1.65 Vpp). Never above 2 Vpp at socket.
- GPIO never sees 5V: LM393 powered 5V, output pulled up to 3V3 only.
- Timing: pigpio edge timestamps resolve 855T (244us) half-pulse
  easily; no audio stack, no sample-rate quantisation. Echo mute
  default on for GPIO. Optional `isolcpus=3` + `CPUAffinity=3`.

### Build steps

1. Breadboard exactly as diagram; continuity-check ground, 3V3, 5V
   before powering. Double-check LM393 pinout (notch/dot = pin 1).
2. Config: `ZXGW_BACKEND=gpio`, `ZXGW_GPIO_RX=17`,
   `ZXGW_GPIO_TX=27`; confirm `pigpiod` running.
3. Measure: MIC idle/TX swing, threshold straddle, EAR Vpp during
   gateway TX. Trim trimpot / shunt as above.
4. Test sequence. Only then solder to perfboard if wanted.

## Getting the driver into the real Spectrum

Driver is RAM-resident (zxnet.bin at 32768, extended Interface 1
BASIC syntax handled by resident driver; no Interface 1 hardware).
Options, in order: (a) play a driver TAP as audio (WAV from TAP)
from phone/laptop/Pi into EAR at tape level, `LOAD ""` — classic
tape route, also first real EAR level test; (b) DivMMC/SD interface
if already owned (not a required buy); (c) once gateway link works,
network LOAD for everything after. Keep a known-good TAP/WAV of
driver + test programs (gw-ping, chat, game) with the prototype.

## Test sequence (each stage, in order; stop at first failure)

0. Bench, Spectrum off: continuity, no shorts 5V/3V3/GND, EAR divider
   resistance sane. Pi boots, `python3 -m unittest test_codec` pass,
   `gateway.py --check-config` clean.
1. Levels: Spectrum idle vs TX (BASIC `OUT 254` toggling / BEEP):
   MIC swing measured, gateway log shows RX edges/frames or raw
   activity; EAR drive <=2 Vpp.
2. Ping: driver in, `FORMAT "n";"10.0.0.2"`, ping gateway 10.0.0.1.
   Pass: STATUS 0, tries recorded (target 1, accept <=3 stage 1).
3. CAT/file: `CAT *"n";"10.0.0.1"` lists files; small
   `LOAD *"n";"10.0.0.1";"prog"` installs, RUN prints expected text.
4. Chat: OPEN/PRINT/INPUT exchange with gateway echo or second node
   (emulator node via TCP relay is fine): short and 40+ char messages
   complete both ways.
5. Game LOAD (crux): Falldown Forever 1026B single ROM block from
   gateway file service / relayed peer, byte-identical check where
   possible, game running on real screen. Then SAVE back / reverse
   direction if second node present. Record elapsed, tries.
6. Soak: repeat ping + game LOAD 5x; note failures, retries, level
   or threshold drift with warm-up. Note Issue 2 vs 3 behaviour.

Pass criteria for "real hardware proven": steps 2-5 pass in one
session, game running, no level above 2 Vpp at EAR, results repeat
5x soak with at most occasional retry (stage 1) / first-try norm
(stage 2). Anything less is reported as the level actually reached.

## Risks / unknowns

- MIC swing/threshold: starting values are Workbook-derived, never
  measured on a physical machine. Issue 2/3 bias differs; trimpot
  provision is deliberate.
- USB dongle variance: mic-in bias, AGC/noise suppression in dongle
  or ALSA, native rate, latency. Disable AGC if mixer exposes it.
  Stage 1 may pass slow frames and fail ROM blocks — that still
  proves pin-28 levels/protocol; stage 2 is the ROM-reliable path.
- Ground loops/hum between Spectrum PSU, Pi PSU, TV: screened short
  cable, common ground, isolation transformers (audio only) if seen.
- Pi 5 pigpio incompatibility (stage 2) — buy Pi 4/3/Zero 2 W.
- Spectrum age: EAR/MIC sockets, ULA, PSU ripple, dried capacitors
  can mimic protocol faults. Test with known tape load first.
- Driver loading chicken-and-egg: TAP-as-audio level/polarity must
  work before network tests; keep phone volume/divider discipline.
- Contention: both ends driving is normal and current-limited by
  series resistors; removing them for "more level" is the one
  change not to make.
