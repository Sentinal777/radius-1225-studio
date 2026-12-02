# Testing Radius 1225 Studio

## M1225 LS physical alias write

On December 1, 2026, a native bench procedure changed the conventional channel 1 alias to `LSTEST` on an M44DGC95A2AA. The original LS RSS re-saved the target unchanged and wrote it successfully to an isolated serial simulator. The native procedure checked a fresh backup and then replayed that sequence on the physical radio. All 37 blocks and the closing command were acknowledged. A separate read verified all 640 target bytes. The six changed bytes were five alias characters and the alias bank checksum. This tested the alias-only procedure. General LS programming through Studio remains unverified.

## 0.8.3 four-channel UHF bench

Studio read and backed up a physical M34DGC90E2AA through the PL2303. The downloaded identity matched the radio label, and Studio decoded three programmed rows in the four-channel profile. The untouched backup round-tripped byte for byte. This was a read-only bench test.

## 0.8.2 LS archive comparison

Motorola Radius 1225 LS RSS v1.2 in XP accepted an encrypted archive from Studio's native download and re-saved its exact 640-byte payload. The original factory LS archive passes an exact encrypted round trip. The archive suite covers 23 conventional edits. Add `--rss-ls-samples /path/to/private-xp-exports` to reproduce those comparisons. LS live programming remains unverified.

## 0.8.1 UHF M1225 LS bench

The PL2303 cable delivered two complete 640-byte downloads from the M44DGC95A2AA. The backups match byte for byte. Studio matched the layout to the physical model and displayed six frequency rows from the backup. Automated cases cover the LS section checksums and pointers, raw round trip, and read-only dispatch. The bench used read commands only.

Motorola LS RSS compatibility with this cable over XP COM1 remains unverified. Both standard and slow I/O returned “Radio is not active.” The cause of the connection failure is undetermined.

## 0.8.0 archive comparison

Original RSS v4.0 in Windows XP loaded Studio's encrypted VHF export and re-saved the same 640-byte programming payload. Ten controlled VHF edits cover Local/Distance, DTMF, a mode's phone assignment, and repertoire editing. Five UHF frequency trials and one UHF alias/display trial also match all 640 bytes. Both UHF training archives and the VHF archive containing a Generic system pass exact encrypted round trips.

Pass the same private XP sample directory to `--rss-v08-samples` to reproduce these comparisons. This is offline validation. UHF physical programming and VHF signalling behavior remain bench tests.

## 0.7.0 VHF bench

On December 1, 2026, five programming sessions used the VHF M1225 and the PL2303 cable. Each used a fresh backup, received all 37 block acknowledgments, and independently matched all 640 bytes after restart. Factory calibration and the protected footer matched the live baseline in each trial.

| Session | Physical result |
| --- | --- |
| Native memory workflow | Read a raw codeplug, changed channel 1 alias in memory, wrote and verified it with no Motorola archive or manual save. |
| Insert | Added an in-band receive-only twentieth channel. |
| Delete | Removed the inserted channel and verified an exact return to the 19-channel baseline. |
| Channel, timing and accessory options | Stored X-Pand, default display, 90-second time-out, display color, scan hang time, priority sampling, scan tones, accessory delay, external mic and limiter settings, Phone Patch package, and pin 4, 8 and 14 settings. |
| Native restore | Reopened the earlier native backup, wrote it without an RSS archive, and independently verified the restored baseline. |

The Tk smoke test also exercised direct in-memory programming with simulated serial I/O, multi-row copy/paste, native save and reopen, encrypted export, General, Scan and the pin table. The physical tests did not key the transmitter or measure RF performance.

## Automated and archive tests

Run the suite from the repository directory.

```sh
python3 -m unittest -v
python3 verify_rss_samples.py /path/to/RSS/Group3
python3 verify_research.py --original /path/to/original --samples /path/to/experiments
```

The suite covers lossless archive decryption and encryption, checksum rejection, integer synthesizer grids, captured divider vectors, tones, channel structure, scan remapping, optional Talkaround, CSV round trips and rollback, byte echo and baud changes, 37-block simulated writes, missing acknowledgments, identity mismatch, pre-write backup and authorization, and failed independent readback. The archive commands validate six training archives and nine controlled codeplug changes. Use the extracted Group3 directory when the installer archive does not contain the training files. Add `--rss4-samples /path/to/private-xp-exports` to check the 21 original XP RSS comparisons.

On November 30, 2026, the v0.4 reader physically downloaded 640 bytes from the attached VHF test radio. The new profile decoded all 19 channels. The changes relative to the original matched the expected v0.4 accessory settings. The 0.5.0 expanded writer was initially checked in simulation. The 0.6.0 bench sessions are recorded below.

The extracted Ubuntu package passed a desktop smoke test with a synthetic 19-channel archive. It opened, edited and saved frequencies, aliases, receive-only and tones, and reloaded the result while preserving the source.

The v0.5.0 suite also passed under Windows x64 Python in an isolated Wine build environment. The resulting Windows GUI executable opened successfully there. Serial operation on native Windows remains a bench test.

## VHF bench results

Six programming sessions on November 30, 2026 received 37 block acknowledgments and then matched all 640 bytes in independent reads after an automatic restart.

| Session | Result |
| --- | --- |
| Alias only | Channel 7 alias persisted |
| In-band RX and tone | 150.025 MHz and 100.0 Hz PL persisted with primary TX disabled |
| Experimental RX | 149.975 MHz and 174.025 MHz persisted on already receive-only rows. Both talkaround words remained in band |
| Two-row reorder | The radio stored the exact reordered blocks. Further analysis of RSS showed the draft had incorrectly reordered the independent alias table |
| Alias correction | The corrected target restored both alias slots while preserving reordered channel records and both experimental RX values |
| Scan, channel options and buttons | Channel 1 narrow spacing, low power and busy channel lockout persisted. Scan membership followed the reordered channels. Button A became Local/Distance and the Talkaround table was removed |

The final radio has 174.025 MHz on channel 7 and 149.975 MHz on channel 10. Both primary TX words are disabled and the Talkaround pointer is zero. The factory region and all bytes from the copyright marker onward match the starting backup. Test backups and logs are private and live outside Git.

The bench had a programming cable and no antenna or RF test equipment. The tests establish codeplug storage after restart. Receiver VCO lock, sensitivity and usable reception have no measurements at either test frequency. A controlled RF signal and an independent local oscillator or lock measurement are needed to find the actual tuning limits.

Original RSS 4.0 running on Windows XP accepted both test frequencies as shifted number-row input on a receive-only row. Both exports match Studio's full configuration payload when Talkaround is disabled. The earlier Linux physical frequency writes preceded this comparison and recalculated the tracking-filter preset. Studio now keeps the source preset for experimental RX as observed in both original exports.

## Consolidated hardware tests

Use stable bench power, the tested cable, and the radio's original archive. Keep the original unedited backups available. Power-cycle at the prompts. For each write, review exactly which fields will change, keep the displayed pre-write backup, and verify all 640 bytes independently. Keep PTT and alignment idle during these tests.

1. Read and archive the original radio and confirm that Studio identifies the supported profile.
2. Change the alias on a receive-only channel while leaving frequencies and tones intact. Check the display after the full readback.
3. Once the alias test passes, change only the RX frequency of a receive-only channel to a valid in-band bench value. Compare RX behavior and readback against the expected codeplug.
4. Independently check a PL change and a DPL polarity change using a receive-only channel and suitable test equipment. Preserve TX and unrelated settings.
5. Restore any temporary changes by editing the same fields back to the original values and performing a reviewed, verified write.
6. Repeat cable enumeration and read-only testing with the Windows build. Compare the backup to the Linux read for the same radio.
7. Gather original RSS archives, read captures and controlled field edits for other variants before approving programming on those radios.

If a write is interrupted or verification fails, keep the backup and log together. Use the failed stage and last acknowledged block to guide recovery.
