# Codeplug format

## Archive and sections

RSS examples have a 640-byte encrypted block and 60-byte plaintext trailer. The trailer includes the model number. The first ten bytes hold radio identity. Archive byte 16 supplies the salt byte for the rolling cipher. The header checksum covers bytes 0–17 and is stored at 18. Studio normalizes the salt to zero when comparing decrypted bytes, and restores the original salt and computes the corresponding checksum when saving an encrypted archive. Every trailer byte is preserved.

For the named-channel M43DGC90J2AA layout, header bytes 10–15 are `0c 02 31 11 15 02`. The native download contains this prefix and its radio identity, while the original RSS trailer independently supplies the model for physical writes.

| Region | Structure and checksum |
| --- | --- |
| `0x13–0x39` | Protected factory region with zero modulo-256 sum |
| `0x3a–0x6b` | Configuration with checksum at `0x6b` |
| `0x6c` onward | `2f`, record count and checksum followed by 15 bytes per channel |
| After channel records | `5e`, alias count and checksum followed by eight ASCII bytes per stored row |
| After aliases | Three bytes per stored row for talkaround and a following checksum |
| `0x26b` onward | Copyright marker and, in an archive, plaintext trailer after `0x280` |

Channel, alias and talkaround sums each include their own checksum. The channel and alias sums also include their section tag and count. A 19-channel sample fits the observed named layout and padding. The available 4-channel and 20-channel variants require independent layout verification. The six training archives include different mobile, portable and repeater profiles. The R1225 training record is 16 bytes.

## VHF synthesizer

Mobile record offsets 1–3 contain the RX word and offsets 4–6 contain the TX word. The additional talkaround word is the RX frequency encoded as a TX word. Three `ff` bytes in the primary TX word indicate receive-only operation.

Let `x, y, z` be the three bytes of a word.

- The reference is 2,400,000, 2,225,000 or 2,100,000 Hz, selected by `x >> 6` respectively.
- The divider step is 6,250, 5,000, 3,750 or 2,500 Hz, selected by `(x >> 4) & 3`.
- `N = ((x & 7) << 7) | (y >> 1)`, `B = ((y & 1) << 3) | (z >> 5)`, `C = z & 31`.
- The oscillator is `reference * ((33 - C) * prescaler + 16 - B - 6) + N * step`.
- On this VHF profile, the RX oscillator uses prescaler 8 and high-side injection. Subtract 44,850,000 Hz from the oscillator to obtain RX frequency. TX and talkaround use prescaler 4 and no IF offset. Bit 3 of `x` distinguishes these paths.
- The inverse splits the oscillator into an integer reference quotient and a step-aligned remainder. It selects a reference using the fractional-phase limits and reference fallback in the RSS binary. Changing RX also updates the RX tracking-filter index, the spur flag and the talkaround checksum. Changing TX updates its tracking-filter index. Preserve upper bits of the filter bytes, including the PL flag.

The 150–174 MHz model limits are in the RSS model dispatch. The five supplied frequency experiments match the new encoder across each entire 640-byte payload. Evidence comes from the 16-bit `1225rss.dll` segment 2 frequency routines at `0x1878`, `0x2194`, `0x2868`, `0x2d86`, `0x2eda` and `0x3311`. These are segment offsets within the supplied v4.0 DLL.

## PL, DPL and accessories

The RX tone word at record offsets 7–8 and TX word at offsets 9–10 are big-endian. For CTCSS, round `7,948,800 / (frequency * multiplier)` to the nearest integer, using multiplier 16 for RX and 48 for TX. For DCS, the word is the three-digit code interpreted in octal. Studio uses the preset CTCSS and DCS values found in the RSS data tables.

Record offset 12 has independent tone selectors. For the RX mask `2c`, the choices are `00` for carrier, `04` for PL, `28` for normal DPL and `0c` for inverted DPL. For TX mask `13`, they are `00`, `01`, `02`, `13`. The selected RX PL preset controls bit 3 of record offset 11. Relevant RSS segment 2 offsets include DCS conversion `0x0826`, PL conversion `0x5824`, and mode selection `0x7890` and `0x78cc`. Decoding and reapplying every observed nonempty tone restored its original codeplug bytes. Opposite-polarity test points are covered by synthetic cases and the RSS tables.

| Absolute offset | Supported accessory settings |
| --- | --- |
| `0x046` | RX audio `08` muted and de-emphasized, `0a` unmuted and flat |
| `0x052`, `0x056` | `01 80` disabled, `81 82` PL/DPL-qualified detect, `81 83` carrier detect |
| `0x06b` | Configuration checksum |

The editor rejects unfamiliar accessory combinations and leaves unrelated bytes intact. The tracking-filter indices are internal synthesizer values. Bandwidth, power, busy channel lockout, scan references, button assignments, timer and signalling require separate field evidence.

## Evidence for later model work

Both UHF M1225 training examples decode their first RX and TX words to 450 MHz using prescaler 12 and low-side 44.85 MHz RX injection. Their trailer identifies the model independently. They have one channel each and differ from the named-channel VHF block structure. This verifies a useful UHF decoder test vector. Reference selection, per-model ranges, other settings and physical writes need further samples.

The two records that appear out of internal-ID order in the live VHF archive still match their talkaround words by stored row. Scan and other references must be traced before adding a record-move operation.
