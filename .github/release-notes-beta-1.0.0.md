# ZEsarUX beta-1.0.0 — tuklusan fork

Our goal is a worldwide ZX Spectrum network: real Spectrums and emulated Spectrums talking to each other over the original EAR/MIC sockets, using extended Interface 1 BASIC keywords and the ROM cassette format on the wire. For real Spectrum users, a small gateway (Raspberry Pi with an audio/comparator interface to EAR/MIC) bridges the machine to the internet and routes frames by address. For virtual Spectrum users, ZEsarUX is the machine itself: its EAR input and MIC output are the network sockets, crossover-connected to a gateway or another emulator. This release makes those sockets behave like the real hardware, so both kinds of user share one network.

This is a beta of the tuklusan fork, based on upstream ZEsarUX. For general ZEsarUX documentation, features and installation, see upstream: https://github.com/chernandezba/zesarux — not duplicated here. These changes are proposed upstream in https://github.com/chernandezba/zesarux/pull/23

## Changes in this fork
- `--enable-external-audio` CLI flag: enable External Audio Source (EAR input) at start, without the GUI menu.
- ULA pin-28 shared-node model: EAR, MIC and speaker are one analogue node, half-duplex, with Issue 2/3 bias tables, discharge tau 100T and input hysteresis 750/650 mV. A machine listening with OUT $FE bit 4 = 1 is deaf, as on real hardware.
- Only MIC mixer mode no longer mixes EAR loading sound into the output (that echo cancelled the MIC level).
- Host-audio timing: absolute-deadline timer, flush-when-full audio buffer, explicit PulseAudio buffering, Pulse FIFO fragmentation fixes, and input FIFO-empty waits for real samples instead of inventing a held level — receiver time locks to sender audio clock, as crystal + cable.

## Verification
Two emulated 48K Spectrums crossover-connected MIC→EAR: ping, chat, DATA/ACK reliable delivery, extended Interface 1 BASIC (FORMAT/OPEN/PRINT/INPUT/CLOSE/SAVE/LOAD/VERIFY/MERGE/CAT/ERASE/MOVE), gateway routing and TCP relay, and whole 16K games transferred both ways in single ROM cassette blocks, byte-identical and running at the receiver (e.g. Tardigrade 15,688 B in 92.2 s, data-dependent; arbitrary pattern 1219 payload bit/s).

## Downloads
- Linux amd64
- macOS Apple silicon
- Windows Intel (if the build succeeds; see assets)

## Risks / beta status
Pin-28 model impact on other machines and real-tape loading is not fully tested; audio-timing changes are broad; fitted tau/hysteresis; no real-hardware validation yet. Report issues on this fork.
