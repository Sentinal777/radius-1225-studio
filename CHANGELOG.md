# Changelog

## 0.8.4

- Give programming backups unique filenames even when multiple operations share the same system clock timestamp.

## 0.8.3

- Recognize the native codeplug header from a physical four-channel UHF M34DGC90E2AA for backup inspection and offline editing.

## 0.8.2

- Open encrypted archives from Motorola 1225 LS RSS v1.2 and export encrypted LS archives from native reads.
- Edit conventional RX, TX, receive-only, PL and normal DPL, channel spacing, busy-channel lockout, X-Pand and scan reply in the verified single-conventional-channel M1225 LS layouts.
- Verify the supported edits against 23 original LS RSS archives and preserve the LTR, alias, factory and other configuration sections.

## 0.8.1

- Verified native reads on a UHF M1225 LS (M44DGC95A2AA) and added read-only inspection of the captured conventional and LTR frequency tables.
- Save completed raw radio downloads before interpreting their layout, so unsupported codeplugs can be retained for analysis.

## 0.8.0

- Added VHF per-channel Local/Distance and DTMF/Phone assignment, plus editors for DTMF settings and phone repertoire entries.
- Displayed existing Generic and Quik-Call II system types, and preserved their original records.
- Added offline channel editing for two confirmed UHF model layouts, including anonymous channel tables and a four-channel capacity limit.
- Verified VHF encrypted export in original RSS v4.0 and matched six controlled UHF offline edits byte for byte.

## 0.7.0

- Program in-memory edits and restore supported native BIN files with fresh backups, model and identity checks, and independent readback.
- Write live channel layout edits by replaying them against the current baseline. Verified receive-only insertion and deletion on the 20-channel VHF bench radio.
- Added a direct channel grid editor, channel detail dialog, editable tone lists, bulk editing and row clipboard operations.
- Added scan timing, tones, explicit membership checkboxes, general settings and a six-pin accessory editor. Corrected the independence of the Talkaround table and the Talkaround carrier-squelch option.
- Added encrypted RSS export creation, UHF training archive frequency preview and the RSS feature inventory.

## 0.6.0

- Verified the expanded writer on a physical VHF M1225 through independent 640-byte readback.
- Added a guarded experimental RX mode based on the RSS Shift-key entry range.
- Corrected alias index decoding and added channel insert, delete, duplicate and ordering operations. Count changes are archive drafts.
- Added physical same-count reorder verification and preserved scan membership and priority through layout edits.
- Added bandwidth, high/low power, busy channel lockout, scan membership, priority modes and programmable buttons using controlled XP RSS 4.0 archives.
- Verified removal of the optional Talkaround table with two receive-only experimental channels on the development radio.

## 0.5.0

- Added the named-channel VHF M1225 codec, including RX and TX dividers, talkaround, aliases, PL and DPL.
- Added lossless archive re-encryption, the native channel editor and CHIRP CSV exchange.
- Reused the v0.4 transport in a reviewed configuration writer with fresh backup, byte-preservation checks and independent readback.
- Added Debian and Windows packaging recipes, private-archive validation and byte-level simulated serial tests.

## 0.4

- Added the restricted VHF accessory programmer with a backup and exact readback.
- A physical write changed active-low pin 8 from PL/DPL-qualified carrier detect to raw carrier detect and verified all 640 target bytes.

## 0.3

- Added the native M1225 reader and raw backup inspection.

## 0.1–0.2

- Added archive decryption and checksum validation, training archive inspection, and experimental repeater RX editing.
