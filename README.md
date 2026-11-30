# Radius 1225 Studio 0.4 (experimental)

Native Linux/Windows Python/Tk archive workbench, M1225 reader and restricted experimental accessory writer. Based on Kamil Palkowski's GPL-3.0 codeplug_tool 0.1. Upstream source and license are included unchanged in original/. No proprietary Motorola binaries, user radio archives, or USB captures are bundled.

## Launch

Ubuntu/Debian: `sudo apt install python3 python3-tk python3-serial`, then `./launch-linux.sh` in the extracted directory. Windows: install Python 3.10+ with Tcl/Tk and run `py -3 -m pip install pyserial`, then double-click launch-windows.cmd. Windows is not hardware-tested. The standalone CLI is `python3 native_read.py` (use `py -3 native_read.py` on Windows). `--probe` tests the handshake only. `--output` optionally specifies a new raw backup path. Existing backups are never overwritten.

## Read radio (v0.3 reader retained)

Use only the backed-up VHF M1225 and Prolific 067b:2303 programming cable that were tested with the standalone reader. Shut down the XP VM, close other serial applications, power-cycle the radio, and keep the cable connected. Click **Read radio**. The GUI identifies exactly one matching USB cable and asks for confirmation. It runs the previously tested native reader in a subprocess, displays its log, and saves a unique 640-byte backup in your home directory. The UI then opens the backup and displays its validated raw channel records. Do not interrupt a session; power-cycle the radio after the reader exits, including after any failure. The Read radio button does not send codeplug-writing commands. Other models, including UHF M1225 hardware, remain unverified; don't use this reader on them yet.

Raw native backups lack the RSS metadata trailer, so model and band are not inferred from the raw file. Native backup editing and archive export are disabled. To compare, open the original RSS file (choose All files if needed), then select Compare archive and select the raw `.bin`. The app checks the serial bytes and record layout, and compares the normalized 640-byte payload. Raw files can also be opened directly.

## Previous archive features retained

- All six RSS v4 training archives parse with header and channel checksums verified. Mobile/portable records are 15 bytes, and the recognized repeater layout is 16 bytes. A matching checksum alone is not proof of a layout.
- RSS archive metadata provides model and band hints. Mobile/portable frequency fields are still unverified; raw records and CSV export are available but editing is disabled.
- The old experimental repeater RX editor is retained for supported layouts, subject to manual verification and new-file-only export. Do not write those experimental exports to hardware. The VHF formula is not verified.
- Compare archive ignores RSS encryption/trailer differences and is suitable for controlled one-field offline experiments. Originals are never overwritten.

## Previous v0.3 validation

`python3 -m unittest -v`: nine tests passed, including native block parsing and comparison, non-overwriting backup behavior, and packet encoding. `python3 verify_rss_samples.py /path/to/M1225-RSS-v4-extracted.zip`: all six training archive checks passed. The supplied real 640-byte VHF M1225 download matched its decrypted original RSS archive exactly (640/640 bytes). Linux GUI success path was tested under Xvfb using a simulated reader subprocess returning the genuine backup, including backup loading, 19 records, and edit protection. The hardware-tested standalone read transaction sequence is unchanged; the integrated button has not yet been tested on a physical radio. Windows and UHF hardware are not yet tested. No native write protocol or alignment functionality is implemented.

## Previous v0.3 research workflow

In the original RSS, open a copy of the original archive without writing to the radio. Note channel 1's displayed settings. Change exactly one field (for example, receive frequency only), save as a separate archive, and record the before/after values. Reopen the original before changing any other field, and save separate copies for TX frequency, name, RX/TX tone, bandwidth, and accessory RX audio mode. This provides a controlled comparison to identify fields and checksum scope. Keep factory alignment untouched. Use only authorized bench hardware and non-operational configurations. Writing requires separately validated commands and integrity checks; no guessed radio commands.

## v0.4: experimental accessory-only native writer

This release adds a **Write accessories** dialog and `native_write.py`. Native writing has NOT yet been tested on physical hardware. The RSS write trace and native readback were verified offline; the generated complete 47-transaction exchange was replayed against the capture, including all 37 write commands and acknowledgments. The generated original-to-GATEWAY target was identical to the observed 640-byte post-write backup. This does not validate actual serial timing or write behavior on hardware.

The first write is deliberately restricted to the tested M43DGC90J2AA VHF layout (19 records, observed header). The program requires the original encrypted RSS archive of the same radio and checks every byte of a fresh native read against it except the mapped accessory fields/checksum. It supports the three observed active-low pin 8 modes (Null, PL/DPL-CSQ Detect, CSQ Detect) and the two observed RX audio modes (muted/de-emphasized and unmuted/flat). Only offsets 0x46, 0x52, 0x56, and the accessory checksum at 0x6B can change. The original RSS writes all 582 bytes from offset 58 through 639; the native writer reproduces that block sequence with the rest of the fresh codeplug preserved. It does not write the first 58 bytes. No arbitrary address, frequency, tone, or alignment writes are exposed. All unknown fields are preserved. The writer rechecks serial and known diagnostic values immediately before writing. It aborts on an unexpected response without retrying. Keep the original RSS archive and VM available for recovery.

### First hardware write test

1. Shut down the XP VM, close all other serial apps, attach the tested Prolific cable to the same VHF M1225, use stable power and a proper antenna or dummy load, and power-cycle the radio. Do not transmit.
2. Launch Studio and click **Write accessories**. Select the original RSS archive (`M869FZQ2.450`), not FREQTEST, TXTEST, or another experimental archive. The archive may have no `.arc` extension.
3. Choose **CSQ Detect (active low)** and leave RX audio **Keep unchanged**. The current GATEWAY radio should change only offsets 0x56 and 0x6B. Click **Read, then write & verify**. The fresh pre-write backup and target are saved as unique `.bin` files in your home directory. Review the log and confirm only when ready.
4. At the first prompt, power-cycle the same radio and confirm. Do not interrupt programming. At the second prompt, power-cycle the radio again and confirm to read back independently.
5. Success requires `VERIFIED: all 640 readback bytes match the intended configuration.` The post-write backup is saved in the home directory. Power-cycle again before normal use. Copy the log and keep the pre-write, write-target, and post-write files. If the write or verification fails, stop; do not retry blindly or power-cycle mid-write. Use the original RSS if recovery is needed.

The preview button only reads and builds a plan. Equivalent CLI: `python3 native_write.py --reference /path/to/original_archive --cos csq --audio keep` (add `--apply` to enable the explicit WRITE and VERIFY prompts). The CLI and GUI share the same implementation. The entire read, write, and readback sequence requires user presence. UHF, other M1225 variants, Windows hardware access, active-high polarity, and the complete channel editor remain unverified. The GUI also shows eight-character names for the observed 19-record layout; the frequency/tone fields remain read-only.

v0.4 validation: 15 automated tests, exact offline replay of the 47 captured write transactions, comparison of the generated accessory configuration against the hardware readback, and parsing of all six RSS training archives. No real radio files, captures, or Motorola binaries are bundled.
