# Native M1225 programming protocol

The Prolific PL2303 RIB-less USB cable, VID/PID `067b:2303`, has physically verified reads on VHF M43DGC90J2AA and UHF M34DGC90E2AA and M44DGC95A2AA. Physical writes are verified for the supported VHF fields and one M1225 LS alias-only bench test. The reader uses 7 data bits, even parity and 2 stop bits. It starts at 1,200 baud and switches to 9,600 baud after the speed command is acknowledged. DTR and RTS transitions delimit stages of the tested exchange.

## Packets

- Outbound start marker `04`. Inbound start marker `1c`.
- Each binary byte is encoded as two octets, high nibble first. Add `0x30` to each nibble. Valid encoded octets run from `0x30` through `0x3f`.
- Append a one-byte two's-complement checksum to the body before encoding. The modulo-256 sum of the decoded body and checksum is zero.
- The cable echoes each outgoing byte. Bad echo, marker, checksum, header, length or acknowledgment ends the operation.
- Session start is `00 21 00 00 00`, speed setup is `00 2e 02 00 00 00 19`, and session close is `00 23 00 00 00`. Expected acknowledgment body is `00 24 00 00 00`.

## Read and write

The read engine performs initial acknowledgment, reads short diagnostics, and downloads the 640-byte range beginning at `0x2d80` in chunks of up to 48 bytes. Request bodies are `00 79 LEN ADDR_H ADDR_L`. Response bodies start with `00 38 LEN ADDR_H ADDR_L 00`. In both, `LEN` is payload length plus one. The downloaded block is validated before it becomes an editing baseline.

The write engine uses the same preflight and timing as the v0.4 accessory write. It reads identity and diagnostic bytes at 1,200 baud, negotiates 9,600 baud, and sends the programmable range. RSS preserves codeplug bytes 0–57. The 582 bytes from offset 58 through 639 form 37 contiguous requests, with 16 bytes in each full block and 6 bytes in the last. Write bodies start with `00 59 LEN ADDR_H ADDR_L 00`. Each block and the closing command must be acknowledged.

The preflight makes a separate native download and persists it before the decoder reconstructs and checks the intended bytes. The connected radio must match the session model and serial. For a live editing session it must match the loaded baseline byte for byte. For a saved file, the planner reconstructs the supported differences from the fresh live image and compares the complete result to the proposed data. After authorization, the transport rechecks identity and diagnostics. An independent session after restart must match all 640 bytes. Studio allows a seven-second settling interval in the GUI. A failed command stops the sequence without attempting rollback.

## M1225 LS alias bench

Motorola 1225 LS RSS v1.2 sent Start, Speed, a 14-byte identity read at `0x2d80`, 37 codeplug writes and End when connected to an isolated simulated radio. The simulated result matched the original RSS archive byte for byte. The 37 write addresses and lengths match the VHF programmable region from `0x2dba` through `0x2fff`. The LS session performs its identity read after the baud switch.

A native physical replay on the M44DGC95A2AA acknowledged all 37 writes. After the close acknowledgement and a settling interval, a separate read matched all 640 target bytes. The target changed five bytes in the existing conventional alias and its bank checksum. It preserved the configuration outside the alias bank and the protected factory region. This was an alias-only bench procedure. Studio's general LS Write Radio workflow remains unavailable.

## Evidence

The assignment records a successful physical v0.4 accessory write and exact readback. A new physical read on November 30, 2026 completed with the same reader transport and validated the full codeplug. The underlying capture files were absent from the supplied workspace. Current automated replay uses a byte-level simulated radio and checks control-flow boundaries, echo, responses and the baud switch.
