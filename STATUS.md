# Radius 1225 Studio status

## 0.5.0 development milestone

- The original v0.4 source is preserved in the workspace and tagged `v0.4` in Git. Development happens in the nested `studio` repository because the top-level Git directory is managed and read-only.
- The M43DGC90J2AA profile supports archive and raw backup editing. RX, TX, aliases, receive-only, standard PL, DPL and polarity, and the observed accessories are available with checksum repair and full-byte validation.
- The desktop app has editable copies, save and save as, radio read and write, port selection, channel CSV import and export, configuration comparison, progress, log export and raw diagnostics.
- Physical validation includes the v0.4 accessory write recorded in the assignment and a fresh 640-byte download from the same VHF radio on November 30, 2026. The expanded configuration writer has passed the simulated programming sequence.
- Ubuntu provides a Debian package with dependency metadata, launcher and icon. The Windows x64 portable ZIP includes the self-contained executable, third-party notices and corresponding Studio source. A Windows Python run under Wine passed the test suite and the packaged executable opened its Studio window.

## Remaining implementation and verification

- Independent physical tests of the 0.5 channel write workflow and USB access under native Windows 10 and Windows 11.
- Codeplug layouts and write verification for UHF, additional M1225 capacities, P1225 and R1225. The classic workbench retains archive inspection and its experimental repeater RX export.
- Scan list and priority encoding, channel count and ordering changes, bandwidth, power, busy channel lockout, timer, buttons and signalling. Controlled one-field RSS exports would resolve the remaining ambiguities. Structural edits also require tracing scan membership and references when a record moves.
- Empty factory templates need model-specific evidence. Creating new files uses a validated reference template and keeps its calibration.
- The VHF radio's supported span is 150–174 MHz. Tests reject 96.9 MHz and other out-of-band settings before changing either codeplug or radio.

## Research inventory

Located the v0.1 development source, v0.2, v0.4, the original GPL `codeplug_tool`, the v3 and v4 installers, the extracted v4 DLLs and executable, the Windows help file, the six training archives, the original VHF archive and nine experimental archives. The supplied v0.4 implementation contains the v0.3 reader. A separate v0.3 source tree, earlier packet capture files, earlier raw downloads and successful write logs were absent from the workspace. The newly acquired private backup and read log live outside the repository.
