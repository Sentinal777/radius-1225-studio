# Codeplug format

## Archive and sections

RSS examples have a 640-byte encrypted block and 60-byte plaintext trailer. The trailer starts with `JKAS01`, a 12-byte model, an 11-byte English date, and a NUL-terminated description. The first ten bytes hold radio identity. Archive byte 16 supplies the salt byte for the rolling cipher. Studio normalizes the salt and header checksum on load. An RSS save restores the original salt and preserves the trailer. A native export writes encrypted data with a nonzero salt and generates the model trailer. Original RSS v4.0 opened a Studio-generated VHF archive and re-saved its identical 640-byte payload.

For the named-channel M43DGC90J2AA layout, header bytes 10–15 are `0c 02 31 11 15 02`. The native download contains this prefix and its radio identity, while the original RSS trailer independently supplies the model for physical writes.

| Region | Structure and checksum |
| --- | --- |
| `0x13–0x39` | Protected factory region with zero modulo-256 sum |
| `0x3a–0x6b` | Configuration with checksum at `0x6b` |
| `0x6c` onward | `2f`, record count and checksum followed by 15 bytes per channel |
| After channel records | Optional signalling and phone repertoire banks, as described below |
| After signalling and phone banks | Optional `5e` alias bank with independent count and checksum followed by eight ASCII bytes per alias slot |
| After aliases, when enabled | Three bytes per stored row for Talkaround and a following checksum |
| `0x26b` onward | Copyright marker and, in an archive, plaintext trailer after `0x280` |

Channel, alias and talkaround sums each include their own checksum. The channel and alias sums also include their section tag and count. The low six bits of record byte 0 reference an alias slot. RSS segment 3 routine `0x0d82` reassociates aliases by calling the segment 2 writer at `0x797e`, which stores the one-based slot minus one through mask `0x3f`. The no-alias value is `0x3f`. The alias table stays in place on a same-count reorder. The three-byte talkaround table is ordered by row.

Studio can stage as many as 24 records on the applicable mobile layouts when all tables fit the 640-byte block. The tables must end before `0x26b`. With an alias bank present, headers and checksums use 7 bytes with Talkaround or 6 bytes without. Channel storage is 18 bytes per channel with Talkaround or 15 bytes without, with 8 per alias. If present, the signalling and phone banks consume additional space. The big-endian used length starts at `0x5c`, the absolute alias pointer at `0x67`, and the absolute Talkaround pointer at `0x69`. An absent table has a zero pointer. Byte `0x42` bit `0x04` controls Talkaround carrier squelch and is separate from table presence. Bit `0x01` sets the 24-channel capacity. Physical insertion and deletion verified counts 19 and 20. The planner limits live edits to the active capacity and reconstructs the layout from the current baseline.

## VHF synthesizer

Mobile record offsets 1–3 contain the RX word and offsets 4–6 contain the TX word. The additional talkaround word is the RX frequency encoded as a TX word. Three `ff` bytes in the primary TX word indicate receive-only operation.

Let `x, y, z` be the three bytes of a word.

- The reference is 2,400,000, 2,225,000 or 2,100,000 Hz, selected by `x >> 6` respectively.
- The divider step is 6,250, 5,000, 3,750 or 2,500 Hz, selected by `(x >> 4) & 3`.
- `N = ((x & 7) << 7) | (y >> 1)`, `B = ((y & 1) << 3) | (z >> 5)`, `C = z & 31`.
- The oscillator is `reference * ((33 - C) * prescaler + 16 - B - 6) + N * step`.
- On this VHF profile, the RX oscillator uses prescaler 8 and high-side injection. Subtract 44,850,000 Hz from the oscillator to obtain RX frequency. TX and talkaround use prescaler 4 and no IF offset. Bit 3 of `x` distinguishes these paths.
- The inverse splits the oscillator into an integer reference quotient and a step-aligned remainder. It selects a reference using the fractional-phase limits and reference fallback in the RSS binary. An in-band RX edit updates the tracking-filter index and any Talkaround word. RX edits also update the spur flag. A TX edit updates its tracking-filter index. The codec preserves unrelated flags.

The 150–174 MHz model limits are in the RSS model dispatch. The five supplied frequency experiments match the new encoder across each entire 640-byte payload. Evidence comes from the 16-bit `1225rss.dll` segment 2 frequency routines at `0x1878`, `0x2194`, `0x2868`, `0x2d86`, `0x2eda` and `0x3311`. These are segment offsets within the supplied v4.0 DLL.

## PL, DPL and accessories

The RX tone word at record offsets 7–8 and TX word at offsets 9–10 are big-endian. For CTCSS, round `7,948,800 / (frequency * multiplier)` to the nearest integer, using multiplier 16 for RX and 48 for TX. For DCS, the word is the three-digit code interpreted in octal. Studio uses the preset CTCSS and DCS values found in the RSS data tables.

Record offset 12 has independent tone selectors. For the RX mask `2c`, the choices are `00` for carrier, `04` for PL, `28` for normal DPL and `0c` for inverted DPL. For TX mask `13`, they are `00`, `01`, `02`, `13`. The selected RX PL preset controls bit 3 of record offset 11. Relevant RSS segment 2 offsets include DCS conversion `0x0826`, PL conversion `0x5824`, and mode selection `0x7890` and `0x78cc`. Decoding and reapplying every observed nonempty tone restored its original codeplug bytes. Opposite-polarity test points are covered by synthetic cases and the RSS tables.

| Absolute offset | Supported accessory settings |
| --- | --- |
| `0x046` | RX audio `08` muted and de-emphasized, `0a` unmuted and flat |
| `0x052`, `0x056` | `01 80` disabled, `81 82` PL/DPL-qualified detect, `81 83` carrier detect |
| `0x06b` | Configuration checksum |

## Channel options, scan and buttons

Controlled RSS 4.0 exports on Windows XP established the following fields. Record offsets are zero-based.

| Offset | Meaning |
| --- | --- |
| Record `11`, mask `0x80` | High power when set, low power when clear |
| Record `12`, mask `0x80` | Busy channel lockout |
| Record `13`, mask `0x08` | Narrow channel spacing when set |
| Record `11`, mask `0x40` | X-Pand |
| Record `0`, mask `0xc0` | `0x00` Default display, `0x40` Alias display |
| `0x3e` | Scan button `0x85` assigned, `0x00` unassigned |
| `0x3f–0x41` | Buttons A, B and C |
| `0x49`, mask `0xc0` | No priority `0x00`, single priority `0x40`, dual priority `0x80` |
| `0x49`, mask `0x10` | Programmable Scan/Nuisance Delete |
| `0x4d`, `0x4c`, `0x4b` | Scan membership for channels 1–8, 9–16 and 17–24, lowest channel in each group in bit 0 |
| `0x4f` | One-based fixed priority channel, `0xff` when unset |

Button codes are `0x00` Unassigned, `0x04` Volume Set, `0x08` LCD Backlight, `0x09` Talkaround, `0x0a` Local/Distance, `0x0c` Phone Repertoire, `0x12` High/Low Power and `0x83` Monitor/Volume Set. Removing the last Talkaround assignment clears the carrier-squelch flag and pointer and removes the words. Setting no priority disables the sample timer at `0x47` with `0xff`. Turning priority on from no priority uses the observed stock `0x37` sample value. RSS preserves the position bitmap after deleting a row and asks the operator to review Scan. Studio moves the position references with the remaining channels.

RSS DLL segment 2 around `0x9f4c–0xa05f` and segment 10 choice records at `0x0e20–0x0e56` establish scan flag masks in `0x49`. `0x20` enables talkback, `0x08` enables the priority tone, and `0x02` enables the active channel tone. Scan hang time at `0x48` and priority sampling at `0x47` use 16.5 ms per tick. The same tick applies to accessory power-up delay at `0x53`.

## General and expanded accessories

The radio-wide descriptor initializer in RSS DLL segment 2 at `0x9821–0xac9b` supplies byte offsets and masks. Segment 10 tables name settings and their values. Time-out seconds occupy `0x43` and zero disables the timer. Byte `0x42` carries rekey delay at `0x40`, AND/STD muting at `0x20`, amber display at `0x08` and Talkaround carrier squelch at `0x04`. In `0x46`, bit `0x20` enables the handset, bit `0x08` enables external mic audio, bit `0x02` selects unmuted/flat RX, and bit `0x01` routes flat TX audio after the limiter.

| Pin | Function byte | Direction |
| --- | --- | --- |
| 4 | `0x59` | Fixed output |
| 6 | `0x54` | Fixed input |
| 8 | `0x56` | Input or output |
| 9 | `0x55` | Fixed input |
| 12 | `0x57` | Input or output |
| 14 | `0x58` | Input or output |

Function codes use the low nibble. Outputs encode 0 Unassigned, 1 External Alarm, 2 PL/DPL-qualified carrier detect, and 3 raw carrier detect. Inputs encode 0 Unassigned, 1 External PTT, 2 I/O Hook, 3 RX Audio Mute, and 4 Public Address on this mobile. The active-high mask is `0x40`, input debounce is `0x20`, and bidirectional pins use `0x80` for output. Byte `0x52` low nibble selects General I/O `1`, Remote `2`, Phone Patch `3`, and Public Address `8`. `0x80` indicates custom pin assignments. The package and pin constants also appear in the segment 2 routines rooted at `0xae04`, `0xb080`, `0xb7f4`, and `0xba70`.

## Signalling and phone repertoire

RSS segment 2 initializer `0x70a0–0x72a8` reads RX signalling, TX signalling and phone assignments from channel record byte 14, with masks `0x07`, `0x38` and `0xc0`. In a DTMF-only bank, the high two bits are the one-based phone system number. Zero leaves the channel unassigned. A transmit frequency is required. Channel record byte 11 mask `0x10` sets Local when set and Distance when clear. A mobile option button assigned to Local/Distance overrides the channel setting.

The absolute big-endian pointer at `0x61` locates a signalling bank. The bank contains tag `0x5a`, record count, checksum and 22 bytes per system. The byte sum including the header and checksum is zero modulo 256. Record type is byte 0. DTMF/Phone is `0x29`, Quik-Call II is `0x2b` and Generic is `0x2d`. RSS offers the latter two in the M1225 Type menu. Mixed banks and non-DTMF records have preservation coverage.

DTMF record bytes 2, 3, 16 and 17 hold pause, pretime, tone duration and interval in 16.5 ms steps. Tone duration zero means continuous. Byte 5 masks `0x40` and `0x20` hold sidetone and short sidetone. Byte 19 masks `0x80` and `0x10` hold auto monitor and the busy-channel lockout setting. Bytes 8–11 and 12–15 hold the access and deaccess strings. Dial nibbles 1–9 store those digits, `a` stores 0, `b` stores *, `c` stores # and `f` pads the string.

The pointer at `0x63` locates a phone repertoire bank with tag `0x40` and 10-byte records. Byte 0 high bits select entry number `0x00`, alias `0x40` or phone number `0xc0`. Low bits select an alias when Alias is enabled. Byte 1 records the digit count, and bytes 2–9 hold up to 16 packed dial characters. Channel edits preserve repertoire alias indexes. RSS requires a Phone Repertoire button and a DTMF-assigned channel to use the list on the radio.

## UHF mobile layouts

The M44DGC90J2AA and M34DGC90E2AA training files identify their layouts by archive trailer and six-byte payload signature. Both can omit the alias bank entirely. The four-channel model demonstrates the optional Talkaround words following channel records directly when the alias bank is absent.

The physical four-channel M34DGC90E2AA has signature `11 09 31 11 16 01`. The original training file uses `11 09 31 11 16 00`. The physical backup contains three programmed rows and omits both alias and Talkaround tables.

Both editors use low-side 44.85 MHz RX injection and prescaler 12 for RX and TX. The six controlled M44DGC90J2AA exports confirm the 2.1 MHz reference, including frequencies for which the VHF algorithm chooses a different selector. The UHF TX filter table has 3.6 MHz steps centered on the model's filter bins. The encoder keeps the original RX tracking-filter bits and applies the 12.5 kHz RX spur threshold. Frequency editing is bounded to 450–470 MHz for these profiles.

## UHF M1225 LS layout

The physical M44DGC95A2AA has native signature `0c 01 35 14 16 02` and a 1998 copyright footer. The original factory archive uses `0c 01 35 13 16 01`. Both have a checksum per section. Big-endian pointers at `0x58`, `0x5a`, `0x62` and `0x5e` match the extension, conventional, LTR and optional alias sections respectively, relative to the `0x2d80` codeplug base. The used length is stored at `0x55`.

The conventional, LTR and alias headers place a checksum before the count. The conventional tag `0x2f` precedes a 14-byte row. An optional three-byte Talkaround word follows the row. RX and TX words start one and four bytes into the row. The eight-byte LTR frequency entries in the verified one-system layouts begin seven bytes into the LTR bank. Each holds RX and TX words at offsets 2 and 5. The optional alias bank holds seven bytes per name.

Controlled LS v1.2 comparisons show dynamic reference selection on 6.25, 3.75 and 2.5 kHz grids and the 2.1 MHz reference on the sampled 5 kHz grid. An RX edit also updates the RX tracking filter, spur bit and an existing Talkaround word. A blank TX word is all `ff`, with filter preset 4 and the TX tone cleared. The LS uses `0x08` for the RX normal DPL selector and the shared `0x02` TX selector. Its RX tone changes preserve the existing filter flag in record byte 11. Busy-channel lockout is record byte 12 mask `0x80` and scan reply is record byte 13 mask `0x20`. Narrow channel spacing sets byte 13 mask `0x08` and byte 11 mask `0x40`. In wide spacing, the latter is the X-Pand setting.

An original two-channel archive shows the Talkaround word following only the first conventional row in that sample. Per-row Talkaround gating and multi-channel layouts still need additional comparisons.

## Experimental RX and the RSS Shift key

RSS segment 2 routine `0x2c94` translates the US shifted number-row characters to digits. At `0x2d35`, any substitution sets an extension flag. At `0x21c5` through `0x2274`, the range check uses the hardware model's limits plus or minus a 10 MHz extension. The 150–174 MHz model therefore has a 140–184 MHz RSS entry envelope. Both 149.975 MHz and 174.025 MHz were entered and saved in original RSS. With Talkaround disabled, both payloads match Studio byte for byte, including retention of the prior RX tracking-filter preset. Store frequencies on a valid synthesizer grid.

Studio's bench mode changes RX-side fields on an already receive-only row. The primary TX bytes remain `ff ff ff`. If a button uses Talkaround, the secondary word stays at its original in-band setting. Removing Talkaround disables that alternate path. The decoder rejects an out-of-band RX row with an active primary TX or an out-of-band Talkaround word. The bench measured codeplug storage. Actual VCO lock and RF performance remain unknown. The frequency `96.9 MHz` is outside the RSS entry envelope.
