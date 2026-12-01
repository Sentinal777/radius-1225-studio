# Motorola Radius 1225 RSS v4.0 feature parity

This inventory uses the installed RSS v4.0 menus and `1225.HLP` topics, the supplied training archives, and controlled RSS exports. It tracks the VHF 20-channel M1225 (`M43DGC90J2AA`) unless a row names another model. Options depend on the control head, radio type and installed boards. Validation applies to the recorded programming results and coverage, including stored values versus behavior on air.

| Mark | Status |
| --- | --- |
| P | Implemented and physically verified |
| O | Implemented and validated offline |
| V | Implemented but awaiting verification |
| R | Reverse-engineering incomplete |
| U | Unsupported by the connected model |
| X | Out of scope |

## File, View, Radio and utility commands

| RSS item | Status | Studio coverage |
| --- | --- | --- |
| Read Archive File, Save Archive File, archive directory selection | O | Original encrypted archives reopen and save with their original metadata. |
| Write a new RSS archive from a native read | V | Encrypted 700-byte export rebuilt from the native payload with the documented archive trailer. |
| Read Radio, select COM port, program radio | P | Native handshake, baud change, exact readback and reviewed in-memory write. |
| Computer Configuration, RIB/COM selection | O | Tested PL2303 detection and manual port selection. Other RIB configurations await protocol evidence. |
| Clone Codeplug across radio identities | R | Native restoration is supported for the original serial number. Clone behavior requires separate mapping and protected-region analysis. |
| View radio information, radio type and band | O | Profile, band and channel count. Firmware/revision and remaining Radio Information fields are being mapped. |
| Print mode, scan, external accessories, radio wide, signalling and phone lists | R | Comparison and diagnostics are exportable. RSS printouts are not implemented. |
| Toolbars, View list/status, Window cascade/tile, buttons for opening programming sections | O | Studio uses a single-window notebook and OS-native dialogs. |
| Help topics, context help, About | R | Studio documents supported fields and limitations. Context help remains incomplete. |
| Calibration, tuning, alignment, service reads, service cloning, blank-board provisioning, remote service features | X | These workflows are separate from normal programming. Firmware and bootloader changes are excluded. |

## Mode

| RSS item | Status | Studio coverage |
| --- | --- | --- |
| RX/TX frequency, TX Blank/receive-only, RX and TX squelch type/code | P | VHF divider words, independent PL/DPL tone fields, carrier squelch and blank TX. Some polarity cases have offline coverage. |
| Alias and mode name | P | Aliases use a separate indexed table. |
| Channel spacing: 12.5 or 20/25/30 kHz, high/low power, TX Inhibit On Busy | P | Both RSS bandwidth groups, both power settings and the inhibit bit. |
| Add, Copy, Delete and reorder | P | Live insertion and deletion verified at counts 19 and 20. Same-count reorder has physical readback. Duplication and scan remapping have offline regression coverage. |
| Configured capacity (20/24) | O | Decoder reads the original setting and live layout writing respects it. Counts 21–24 remain unverified on hardware. |
| RSS Shift-key extension | P | 149.975 and 174.025 MHz survived write and restart. Actual RF lock and sensitivity require measurement. |
| Display Type Alias/Default, X-Pand | P | Codeplug storage verified for both fields. |
| Local/Distance | R | Original choice table located. The per-mode raw location awaits a controlled comparison. |
| RX and TX Signalling System, Phone System, SelCall Option Board | R | Three assignment masks identified. Applicability depends on the system table, installed board and TX availability. |
| Automatic Power Adjust, Battery Saver, portable Channel Type and VOX | U | Portable features. |
| Mode time-out timer, repeater/base alias and call modes | U | Per-mode timer applies to repeater/base. The M1225 has a radio-wide timer. |

## Scan and programmable buttons

| RSS item | Status | Studio coverage |
| --- | --- | --- |
| Lists 1–16 and 17–24, nuisance delete, programmable scan | P | Three bitmap bytes and explicit membership. A physical write corrected membership after a reorder. Values for Scan/Nuisance Delete, programmable and unassigned are verified offline. |
| Non-priority, Single Priority, Dual Priority, Priority One channel | O | Second priority in dual mode is the channel selected when scan begins, per Motorola Help. |
| Scan Hang Time, Priority Sampling Rate, Priority Tone and Active Channel Tone | P | Timing and tone changes stored and verified. |
| Scan Talk Back | O | Talkback selects the active channel during activity. Otherwise TX returns to the selected home channel. |
| Home Channel selector and Scan Activate Tone in RSS | U | Motorola Help limits these two editable controls to 16-channel portables. |
| Option Buttons A, B and C | P | Eight choices confirmed as a set in RSS and Motorola’s operator guide. Local/Distance and removal of Talkaround physically verified. Other assignments validated offline. |
| Press-and-hold behavior, separate short/long press mapping | O | The mobile RSS shows one assignment per button. The operator guide describes function-specific hold actions, including programmable scan. No independent hold assignment is shown. |
| Portable MEM/MON/OPT, repeater RPT EN and base functions | U | Separate controls for those variants. |

## Radio Wide

| RSS item | Status | Studio coverage |
| --- | --- | --- |
| Transmitter time-out and display color | P | Codeplug settings physically verified. |
| Unmute/Mute Type (AND/STD, AND/OR), rekey delay, Talkaround CSQ and Handset Enable | O | Independently mapped from radio-wide field descriptors. Service squelch and alignment remain out of scope. |
| Start-up power | R | RSS shows Low and High, disabled in the reviewed M1225 configuration. Its change conditions need confirmation. |
| LCD backlight button, High/Low Power button, Talkaround button | O | Verified assignments. Changing the last Talkaround assignment rebuilds the optional table. |
| Option Board Type, Protocol, Advanced Options | R | None, Simple SelCall, Simple Decoder and Full Serial are described in Help. Correct option gating and MOOIS variants need verification. |
| Portable accessories, battery and Auto Power Adjust thresholds/timers | U | Portable-only tabs and battery controls. |
| Power-up mode, permanent on-hook, relay delay, repeater/base audio, internal speaker mute, courtesy over beep, CWID controls | U | Repeater/base capability varies by configuration. CWID topics include operation, interval, PTT interrupt, ID, pitch and PL strip. |

## External Accessories

| RSS item | Status | Studio coverage |
| --- | --- | --- |
| Acc. External (General I/O, Remote, Phone Patch, Public Address) and derived Acc Custom | P | General I/O and a customized Phone Patch setup stored and verified. Remote and Public Address have static mapping and offline tests. |
| Power-Up Delay, External Mic, Tx Flat Audio Input | P | Individual codeplug fields stored and verified. Connector electrical behavior has not been measured. |
| Rx Audio Output | P | Muted/de-emphasized and unmuted/flat covered. |
| Pins 4, 6, 8, 9, 12, 14, Function, Direction, Debounce, Active Level | O | Six-pin editor follows mobile masks and choices. Storage changes verified for pins 4, 8 and 14. |
| Remote steering, Page PTT Tx Audio, repeater/base RX Audio Muting | U | Applicable to separate repeater/base profiles per Help. |

## Signalling systems and phone lists

| RSS item | Status | Studio coverage |
| --- | --- | --- |
| Signalling list, add/delete/copy, RX/TX assignment and references | R | System records and channel indexes require controlled samples with nonempty system tables. |
| Quik-Call II | R | Help lists call format, call type, ID tones, signalling squelch, PL/DPL required, PTT disables signalling squelch, alert/conversation reset, alarm, horn/lights and their timers. Some repeater functions are model-specific. |
| DTMF / Phone system | R | Help lists access/deaccess codes, pretime, pause, tone duration/interval, TX/phone hang, auto monitor, sidetones, type and BCL/PL override. |
| Generic signalling, number of bytes, radio ID, MDC-1200 | R | The DLL contains a shared signalling name table that includes MDC-1200. An editable MDC system on this model still needs an option-matched sample. |
| Simple SelCall option board and per-mode enable | R | Requires correct board type and compatible systems. |
| Phone List and LCD Phone Display | R | Phone repertoire button is mapped. List contents, editing and channel assignment need nonempty samples. |

Model-specific follow-up covers UHF M1225 first, followed by four-channel M1225, P1225 and R1225. Six original training files are recognized for inspection. Two UHF M1225 layouts have read-only RX and TX preview. Applying the VHF writer to other models requires independent proof of the layout, identity, admissible fields and transport.

Motorola operator documentation corroborates mobile buttons and scan behavior. [Motorola M1225 Operator Guide](https://www.ccnvares.org/.mres/Motorola_m1225_operator_guide.pdf)
