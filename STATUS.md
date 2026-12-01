# Radius 1225 Studio status

## 0.6.0 bench development

- The expanded VHF writer stored all reviewed target bytes in five physical tests, including alias, frequency, tone, out-of-band RX, a same-count swap, and its alias correction.
- The alias-table index is now decoded from the low six channel-record bits. Reordering keeps aliases in their independent table. Draft insertion, deletion, duplication and reordering rebuild every affected section and checksum, preserve factory regions, and enforce the true shared channel and alias size budget.
- RSS Shift-key disassembly establishes the 140–184 MHz entry envelope for the VHF M1225. Optional bench mode enables only experimental RX on an existing receive-only row, with primary TX disabled and the talkaround word held in band.
- The radio retained 149.975 MHz and 174.025 MHz after automatic restart. Tuning, lock and receive sensitivity require RF instrumentation and remain unmeasured.
- Live count changes, scan membership and priority encoding, bandwidth, power, and button assignments remain under investigation. These features need controlled original-RSS fixtures or further disassembly before enablement.

## 0.5.0 development milestone

- The original v0.4 source is preserved in the workspace and tagged `v0.4` in Git. Development happens in the nested `studio` repository because the top-level Git directory is managed and read-only.
- The M43DGC90J2AA profile supports archive and raw backup editing. RX, TX, aliases, receive-only, standard PL, DPL and polarity, and the observed accessories are available with checksum repair and full-byte validation.
- The desktop app has editable copies, save and save as, radio read and write, port selection, channel CSV import and export, configuration comparison, progress, log export and raw diagnostics.
- Physical validation includes the v0.4 accessory write recorded in the assignment and a fresh 640-byte download from the same VHF radio on November 30, 2026. The expanded configuration writer has passed the simulated programming sequence.
- Ubuntu provides a Debian package with dependency metadata, launcher and icon. The Windows x64 portable ZIP includes the self-contained executable, third-party notices and corresponding Studio source. A Windows Python run under Wine passed the test suite and the packaged executable opened its Studio window.

## Remaining implementation and verification

- USB hardware access remains untested under native Windows 10 and Windows 11.
- Codeplug layouts and write verification for UHF, additional M1225 capacities, P1225 and R1225. The classic workbench retains archive inspection and its experimental repeater RX export.
- Scan list and priority encoding, live count changes, bandwidth, power, busy channel lockout, timer, buttons and signalling. Controlled one-field RSS exports would resolve the remaining ambiguities. Structural edits also require tracing scan membership and references when a record moves.
- Empty factory templates need model-specific evidence. Creating new files uses a validated reference template and keeps its calibration.
- Default VHF entries use 150–174 MHz. Experimental RX follows the RSS 140–184 MHz envelope. Tests reject 96.9 MHz even with bench mode enabled.

## Research inventory

Located the v0.1 development source, v0.2, v0.4, the original GPL `codeplug_tool`, the v3 and v4 installers, the extracted v4 DLLs and executable, the Windows help file, the six training archives, the original VHF archive and nine experimental archives. The supplied v0.4 implementation contains the v0.3 reader. A separate v0.3 source tree, earlier packet capture files, earlier raw downloads and successful write logs were absent from the workspace. The newly acquired private backup and read log live outside the repository.
