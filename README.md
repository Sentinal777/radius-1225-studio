# Radius 1225 Studio

Radius 1225 Studio is a native codeplug editor for the VHF Motorola M1225 model **M43DGC90J2AA**. Version 0.6.0 edits existing named-channel codeplugs, manages channel CSV files and reads the radio through a Prolific USB programming cable. The channel writer was verified on the attached VHF development radio. See [STATUS.md](STATUS.md) for the validation status of each operation.

## Install on Ubuntu

From the repository directory, install the package with APT. APT resolves Python, Tk and serial dependencies.

```sh
sudo apt install ./dist/radius1225-studio_0.6.0_all.deb
```

Launch **Radius 1225 Studio** from the application menu or run `radius1225-studio`. Your account needs access to the USB serial port. On a standard Ubuntu installation you can check this with `id -nG` and `ls -l /dev/ttyUSB0`. If the device belongs to `dialout`, an administrator can add your account to that group. Sign out and back in before using the cable.

To build the package from source, install `python3-tk` on the build machine and run `./packaging/build-deb.sh`. For source-only use, install `python3-tk` and `python3-serial`, then run `./launch-linux.sh`.

## Windows

Extract `dist/Radius1225Studio-0.6.0-windows.zip` and run `Radius1225Studio.exe` on Windows x64. The executable bundles Python, Tk and pyserial. The system still needs a working driver for the USB programming cable.

To build from source, use the **Build Studio packages** GitHub Actions workflow or the local PowerShell recipe below on a Windows x64 machine with Python 3.12 and Tcl/Tk. [PyInstaller operating mode](https://www.pyinstaller.org/en/stable/operating-mode.html)

```powershell
python -m pip install pyserial==3.5 pyinstaller==6.22.3
./packaging/build-windows.ps1
```

## Edit and save

Open an RSS archive or native backup. Select a channel, edit its name, frequencies, tones, bandwidth, power or busy channel lockout, then apply the change. Double-click a cell to focus its editor. Use **Receive only** for a channel without a TX frequency. Aliases accept eight printable ASCII characters. Tone entries accept `None`, a preset CTCSS value in Hz, or a DCS code such as `D023N` or `D023I`.

**New from template** starts an editable copy with the template's identity and intact calibration. **Save As** creates a separate codeplug. An encrypted RSS source saves as an encrypted RSS archive. A raw download saves as a 640-byte backup. **Save** updates the working copy after the first save.

The **Scan & Buttons** tab edits list membership, priority mode and channel, the Scan button, and A, B and C assignments. The **Accessories** tab handles active-low pin 8 carrier detect and RX audio. CHIRP CSV import applies to existing one-based channel locations. It supports simplex, duplex offsets, split transmit, receive-only channels, tone combinations and FM/NFM bandwidth. The import preserves settings the CSV editor does not map. [CHIRP Generic CSV format](https://github.com/kk7ds/chirp/blob/master/chirp/drivers/generic_csv.py)

**Insert below**, **Duplicate**, **Delete**, and the move buttons edit the channel layout and its associated records. Scan membership and priority follow existing channels when their positions change. Count changes save as drafts. The Tools menu can enable a reviewed same-count reorder for the tested unique-alias layout. Large draft layouts have less space for aliases.

Enable **Experimental RX** to edit an already receive-only row in the 140–184 MHz range derived from RSS. Enter decimal MHz or use the US keyboard's shifted number-row characters, leaving the decimal point as usual. Studio keeps primary TX disabled and preserves the current receive tracking-filter preset. If a button still uses Talkaround, the original in-band Talkaround word is retained. To remove the alternate transmit path, assign a different button function in **Scan & Buttons**. The write preview identifies changes to experimental RX. Codeplug storage, synthesizer lock and receive sensitivity are separate results.

## Read and write

Use the supported VHF model and a PL2303 cable with USB ID `067b:2303`. Close other software using the cable. Select **Read radio**, power-cycle the radio when prompted and allow the session to finish. Studio saves a private raw backup in your home directory.

**Write radio** requires an original encrypted RSS reference for the same radio. Studio downloads and saves the complete current codeplug, validates the editing baseline, and lists the proposed changes. Review them, power-cycle the same radio, and explicitly authorize the operation in the dialog. After programming, wait for the radio to restart, then confirm the independent 640-byte readback. Power-cycle it if it does not restart automatically. Acknowledgments indicate block receipt. Studio reports verification only after every readback byte matches the target.

If an operation stops, keep the pre-write backup and diagnostic log. Inspect the reported stage before another session. See [TESTING.md](TESTING.md) for the bench procedure.

## Documentation and license

[PROTOCOL.md](PROTOCOL.md) records the verified serial sequence. [CODEPLUG.md](CODEPLUG.md) documents the archive and model fields. The Tools menu includes raw diagnostics and the earlier archive workbench for research and repeater inspection.

Studio derives from Kamil Palkowski's `codeplug_tool` 0.1 and uses GPL-3.0-only. The license and unchanged upstream source are included. Proprietary RSS, Motorola DLLs, private archives and captures stay outside the repository and distribution packages.
