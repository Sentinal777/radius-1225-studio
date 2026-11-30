# Testing Radius 1225 Studio

## Automated and archive tests

Run the suite from the repository directory.

```sh
python3 -m unittest -v
python3 verify_rss_samples.py /path/to/RSS/Group3
python3 verify_research.py --original /path/to/original --samples /path/to/experiments
```

The suite covers lossless archive decryption and encryption, checksum rejection, integer synthesizer grids, captured divider vectors, tone setting and polarity, CSV round trips and rollback, byte echo and baud changes, 37-block simulated writes, missing acknowledgments, identity mismatch, pre-write backup and authorization, and failed independent readback. The archive commands validate six genuine training archives and nine controlled codeplug changes. Use the extracted Group3 directory when the installer archive does not contain the training files. Add `--native /path/to/private-backup.bin` to check a live read against the original archive.

On November 30, 2026, the v0.4 reader physically downloaded 640 bytes from the attached VHF test radio. The new profile decoded all 19 channels. The changes relative to the original matched the expected v0.4 accessory settings. The 0.5 configuration writer's expanded set of transformations was tested in simulation.

The extracted Ubuntu package passed a desktop smoke test with a synthetic 19-channel archive. It opened, edited and saved frequencies, aliases, receive-only and tones, and reloaded the result while preserving the source.

All 28 tests also passed under Windows x64 Python in an isolated Wine build environment. The resulting Windows GUI executable opened successfully there. Serial operation on native Windows remains a bench test.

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
