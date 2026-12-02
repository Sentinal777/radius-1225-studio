# Radius 1225 Studio status

## M1225 LS alias bench

- The first physical LS write changed one existing conventional display alias. Original LS RSS accepted the target archive, and its write sequence was captured on an isolated simulated radio.
- The physical bench recorded 37 acknowledgements and an independent exact 640-byte readback. Factory bytes, channel frequencies and LTR programming matched the fresh backup. General LS programming through Studio remains open.

## 0.8.3

- Native Linux read verified on the conventional UHF M34DGC90E2AA. The four-channel radio has three programmed rows. Studio accepts the bench codeplug signature and preserves all 640 bytes on an untouched round trip. Physical writes remain untested on this model.

## 0.8.2

- Motorola 1225 LS RSS v1.2 (HVN9001) in XP opened a Studio-generated M44DGC95A2AA archive and re-saved all 640 bytes exactly. Studio also opens the original LS factory archive and preserves its encryption and metadata on re-save.
- Twenty-three controlled LS conventional edits match original RSS byte for byte. The editor covers frequency, spacing, PL and normal DPL, busy-channel lockout, X-Pand and scan reply in the verified single-conventional-channel layouts.
- Studio verified native Linux reads on the M1225 LS with the PL2303 cable. Compatibility with Motorola LS RSS over XP COM1 remains unverified. The standard and slow I/O attempts both reported “Radio is not active,” and the cause is undetermined. Physical LS programming remains untested. Multi-channel editing, LTR and site configuration remain open.

## 0.8.1

- Two independent Linux reads of the M44DGC95A2AA M1225 LS matched all 640 bytes. The downloaded identity matched the radio label. The LS layout has a separate conventional table, LTR data and alias bank.
- Studio recognizes the captured LS layout and shows one conventional channel and five LTR frequency pairs. Editing and programming remain disabled while the LS setting encodings and write behavior are being verified.
- The standard Radius 1225 RSS v4.0 in XP reported “Radio not supported” when reading the LS over the same cable. An LS-specific RSS comparison is pending.

## 0.8.0

- Original RSS v4.0 opened an encrypted VHF archive created from a native download and re-saved it with all 640 configuration bytes unchanged.
- Local/Distance, DTMF system assignment, DTMF timing and dial fields, and phone repertoire editing match controlled VHF RSS archives. Hardware validation of the new signalling fields is pending.
- Two 450–470 MHz UHF mobile profile layouts support offline channel edits. Five original RSS frequency trials and one alias/display trial match every byte. UHF radio programming awaits model and transport verification on the bench.
- Quik-Call II and Generic entries are detected and preserved. The original Quik-Call II editor faulted during an XP trial. RX/TX signalling, option-board settings and other incomplete features are tracked in [FEATURE_PARITY.md](FEATURE_PARITY.md).

## 0.7.0

- Read, edit, write and independently verify now runs from memory. Existing native backups can be programmed on the matching radio without an original archive. Both paths were physically verified. A saved file is checked against a fresh live download, and protected or unsupported differences stop the write.
- The VHF bench accepted a receive-only twentieth channel, then returned to the byte-identical 19-channel baseline. Live structural editing replays documented operations and remaps scan membership and priority within configured capacity.
- Added general settings, scan timing and tones, X-Pand, channel display type, and the six-pin accessory editor. The bench verified selected fields from each area and then restored the configuration from the previous native backup.
- The [RSS programming audit](FEATURE_PARITY.md) tracks discovered and remaining fields. Local/Distance mode, signalling and phone system tables, installed option-board behavior, other variant writers, and native Windows serial operation remain open. Two genuine UHF M1225 training layouts have a read-only frequency preview.
- Native-to-RSS export validates encrypted output in Studio. Original RSS acceptance of generated archives awaits the XP research session. The hardware bench still has no RF source or antenna. Codeplug storage of the experimental frequencies remains the verified result.

## 0.6.0 bench development

- The expanded VHF writer matched every byte after restart in six physical tests. The final test wrote channel spacing, power, busy channel lockout, scan membership and the A button, and removed the Talkaround table.
- Draft insertion, deletion, duplication and reordering rebuild affected sections and checksums. Scan membership and priority follow existing channels through layout changes. Same-count reordering is supported in bench mode for rows with unique assigned alias indexes. Live channel count changes remain unvalidated.
- Twenty-one original XP RSS 4.0 archive experiments cover channel options, scan, buttons, optional Talkaround, capacity, deletion, and Shift-key RX entry. The confirmed 140–184 MHz entry envelope comes from the original model range check and Shift modifier. Studio requires an existing receive-only row for experimental RX.
- The test radio retained 149.975 MHz and 174.025 MHz after restart, with both primary transmit words disabled and the Talkaround table absent. The available equipment established codeplug storage. Synthesizer lock, sensitivity and usable reception remain unmeasured.

## 0.5.0 development milestone

- The original v0.4 source is preserved in the workspace and tagged `v0.4` in Git. Development happens in the nested `studio` repository because the top-level Git directory is managed and read-only.
- The M43DGC90J2AA profile supports archive and raw backup editing. RX, TX, aliases, receive-only, standard PL, DPL and polarity, and the observed accessories are available with checksum repair and full-byte validation.
- The desktop app has editable copies, save and save as, radio read and write, port selection, channel CSV import and export, configuration comparison, progress, log export and raw diagnostics.
- Physical validation includes the v0.4 accessory write recorded in the assignment and a fresh 640-byte download from the same VHF radio on November 30, 2026. The expanded configuration writer has passed the simulated programming sequence.
- Ubuntu provides a Debian package with dependency metadata, launcher and icon. The Windows x64 portable ZIP includes the self-contained executable, third-party notices and corresponding Studio source. A Windows Python run under Wine passed the test suite and the packaged executable opened its Studio window.

## Remaining implementation and verification

- USB hardware access remains untested under native Windows 10 and Windows 11.
- Studio’s conventional four-channel UHF profile has a verified physical read. Physical write validation is pending.
- Other conventional UHF profiles need hardware verification. Separate profiles and hardware verification remain open for other M1225 capacities, P1225 and R1225. The classic workbench retains archive inspection and its experimental repeater RX export.
- Quik-Call II, Generic and installed option-board settings. Physical verification of 24-channel layouts and new VHF signalling features remains open.
- Empty factory templates need model-specific evidence. Creating new files uses a validated reference template and keeps its calibration.
- Default VHF entries use 150–174 MHz. Experimental RX follows the RSS 140–184 MHz envelope. Tests reject 96.9 MHz even with bench mode enabled.

## Research inventory

Located the v0.1 development source, v0.2, v0.4, the original GPL `codeplug_tool`, the v3 and v4 installers, the extracted v4 DLLs and executable, the Windows help file, the six training archives, the original VHF archive and nine experimental archives. The supplied v0.4 implementation contains the v0.3 reader. A separate v0.3 source tree, earlier packet capture files, earlier raw downloads and successful write logs were absent from the workspace. The newly acquired private backup and read log live outside the repository.
