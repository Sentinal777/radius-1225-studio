# Radius 1225 Studio

Radius 1225 Studio is an open-source desktop app for backing up, editing, and programming Motorola Radius 1225 radios on Linux and Windows. It opens original Motorola Radio Service Software (RSS) archives and native codeplug backups. The editor covers channels, tones, scan lists, button assignments, accessories, and selected signalling settings on supported models.

## Goal

Build a practical replacement for Motorola RSS. The project aims to preserve existing codeplugs, cover the everyday programming features of the 1225 family, and verify each model on real hardware. Studio makes a fresh backup before programming a supported radio and reads it back independently after restart. It preserves factory calibration and unknown fields.

## Current status

The latest tagged build is **v0.8.3**. Hardware support varies by model.

| Radio | Verified support |
| --- | --- |
| **VHF M1225 M43DGC90J2AA** | Native reads, editing, and writes with exact readback. Bench-tested changes include channel settings, insertion and deletion, scan lists, buttons, and accessories. |
| **UHF M1225 M34DGC90E2AA** | Native read and backup verified on the four-channel radio. Offline channel editing is available. Physical writes are pending. |
| **UHF M1225 M44DGC90J2AA** | Offline channel editing verified against original RSS archives. Hardware programming is pending. |
| **UHF M1225 LS M44DGC95A2AA** | Native read and backup, offline conventional channel editing, and LS archive export verified. A separate bench procedure changed one display alias and verified exact readback. General LS writes through Studio and LTR editing remain open. |

The v0.8.3 release includes Ubuntu and Windows x64 packages. Native Windows USB programming still needs bench validation. CM300 is early research. Motorola CPS opened a modified factory sample for the bench model, and the first hardware read is pending. [Download v0.8.3](https://github.com/Sentinal777/radius-1225-studio/releases/tag/v0.8.3)

See the [RSS feature inventory](FEATURE_PARITY.md) and [verification status](STATUS.md) for the full model and feature breakdown.

## Install on Ubuntu

Download the Ubuntu package from the release and run this command in the download directory. APT resolves the Python, Tk and serial dependencies.

```sh
sudo apt install ./radius1225-studio_0.8.3_all.deb
```

Launch **Radius 1225 Studio** from the application menu or run `radius1225-studio`. Your account needs access to the USB serial port. On a standard Ubuntu installation you can check this with `id -nG` and `ls -l /dev/ttyUSB0`. If the device belongs to `dialout`, an administrator can add your account to that group. Sign out and back in before using the cable.

To build the package from source, install `python3-tk` on the build machine and run `./packaging/build-deb.sh`. For source-only use, install `python3-tk` and `python3-serial`, then run `./launch-linux.sh`.

## Windows

Download and extract `Radius1225Studio-0.8.3-windows.zip` from the release, then run `Radius1225Studio.exe` on Windows x64. The executable bundles Python, Tk and pyserial. The system still needs a working driver for the USB programming cable.

To build from source, use the **Build Studio packages** GitHub Actions workflow or the local PowerShell recipe below on a Windows x64 machine with Python 3.12 and Tcl/Tk. [PyInstaller operating mode](https://www.pyinstaller.org/en/stable/operating-mode.html)

```powershell
python -m pip install pyserial==3.5 pyinstaller==6.22.3
./packaging/build-windows.ps1
```

## Edit and save

Open an RSS archive or native backup. Double-click a spreadsheet cell to edit it. Double-click the channel number or use **Edit channel** for the full set of supported settings, including X-Pand and display type. Select multiple rows for **Bulk edit**, or use Ctrl+C and Ctrl+V to copy rows and paste settings starting at the selected channel. Use **Receive only** or leave TX frequency blank. Tone dropdowns accept manual entries such as `100.0`, `D023N` or `D023I`.

**New from template** starts an editable copy with the template's identity and intact calibration. **Save As** creates a separate codeplug. An encrypted RSS source saves as an encrypted RSS archive. A raw download saves as a 640-byte `.bin` backup. **Export Motorola RSS archive** builds a 700-byte encrypted `.450` export for the verified VHF profile. Original RSS v4.0 opened such an export and saved it with the same 640-byte payload. **Save** updates the working copy after the first save. Saving is independent of radio programming.

On the M1225 LS, **Edit channel** opens the conventional channel's offline frequency, spacing, tone, busy-channel lockout, X-Pand and scan reply settings. LTR frequency pairs are read-only. **Export Motorola RSS archive** generates an LS `.arc` file from the native backup or the edited configuration. Motorola Radius 1225 LS RSS v1.2 opened a Studio export and re-saved the same 640-byte payload.

**General** contains radio identity, the time-out timer, mute behavior and display options. **Scan** has explicit membership checkboxes, priorities, timing, talkback and tones. **Buttons** assigns A, B and C. **Accessories** includes package modes, audio settings and a six-pin table. CHIRP CSV import applies to existing one-based locations and preserves settings outside the CSV format. [CHIRP Generic CSV format](https://github.com/kk7ds/chirp/blob/master/chirp/drivers/generic_csv.py)

In **Edit channel**, set the per-channel Local/Distance choice and choose a configured DTMF/Phone system for a channel with TX enabled. A Local/Distance option button overrides the channel choice. Use **Signalling & Phone** to add, edit or delete DTMF systems and repertoire entries. To use the repertoire on the radio, assign an option button to **Phone Repertoire**. Mixed signalling banks and option-board systems are preserved as read-only.

**Insert below**, **Duplicate**, **Delete**, and the move buttons edit the layout. Scan membership and priority follow existing channels. For live layout changes, start from the connected radio's current codeplug. Studio replays the requested operations against the fresh baseline and checks that the target fits the configured capacity and storage budget. On this bench the 20-channel configuration accepted an insertion and deletion with exact readback.

Enable **Experimental RX** to edit an already receive-only row in the 140–184 MHz range derived from RSS. Enter decimal MHz or use the US keyboard's shifted number-row characters, leaving the decimal point as usual. Studio keeps primary TX disabled and preserves the current receive tracking-filter preset. If a button still uses Talkaround, the original in-band Talkaround word is retained. To remove the alternate transmit path, assign a different button function in **Scan & Buttons**. The write preview identifies changes to experimental RX. Codeplug storage, synthesizer lock and receive sensitivity are separate results.

## Read and write

Use a PL2303 cable with USB ID `067b:2303`. Close other software using the cable. Select **Read radio** and allow the session to finish. Studio saves a private raw backup in your home directory before decoding the layout. Physical reads are verified for the VHF model, the four-channel UHF M34DGC90E2AA, and the M1225 LS. The VHF model opens for programming.

Select **Write radio** to program the loaded edits directly. Studio makes a fresh complete backup, checks the radio's model and serial, and validates every proposed change. Review the list and select **Write to radio**. After restart, Studio independently reads the codeplug and writes a post-write backup. It reports success once all 640 bytes match. A previously saved `.bin` or original RSS archive can also be programmed onto the matching radio when Studio can reconstruct the differences from the fresh configuration.

If an operation stops, keep the pre-write backup and diagnostic log. Inspect the reported stage before another session. See [TESTING.md](TESTING.md) for the bench procedure.

## Documentation and license

[PROTOCOL.md](PROTOCOL.md) records the verified serial sequence. [CODEPLUG.md](CODEPLUG.md) documents the archive and model fields. The Tools menu includes raw diagnostics and the earlier archive workbench for research and repeater inspection.

Studio derives from Kamil Palkowski's `codeplug_tool` 0.1 and uses GPL-3.0-only. The license and unchanged upstream source are included. Proprietary RSS, Motorola DLLs, private archives and captures stay outside the repository and distribution packages.
