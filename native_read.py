#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Read the known M1225 codeplug area using the observed RSS sequence.

Physically verified on a VHF M1225 and a UHF M1225 LS.
"""
import argparse
import datetime
import os
from pathlib import Path
import sys
import time

from diagnostics import report
from radius_core import MAX_MOBILE_CHANNELS, OFF, SIZE, channel_crc, has_ls_header, header_crc, validate_ls_backup


def encode(data):
    return bytes(n for x in data for n in (48+(x>>4), 48+(x&15)))


def decode(data):
    if len(data)%2 or any(not 48<=x<=63 for x in data):
        raise ValueError('Invalid wire encoding')
    return bytes(((a-48)<<4)|(b-48) for a,b in zip(data[::2],data[1::2]))


def packet(body):
    return b'\x04'+encode(body+bytes([(-sum(body))&255]))


# These fixed session commands were observed in RSS during a successful read.
# 0x2e is associated with the observed speed switch; semantics not independently verified.
START=bytes.fromhex('00 21 00 00 00')
SPEED=bytes.fromhex('00 2e 02 00 00 00 19')
END=bytes.fromhex('00 23 00 00 00')
ACK=bytes.fromhex('00 24 00 00 00')


def read_request(addr,n):
    return bytes([0,0x79,n+1,addr>>8,addr&255])


def read_exact(port,n):
    out=bytearray()
    deadline=time.monotonic()+3.0
    while len(out)<n and time.monotonic()<deadline:
        out.extend(port.read(n-len(out)))
    if len(out)!=n:
        raise TimeoutError(f'Expected {n} bytes, received {len(out)}: {out.hex(" ")}')
    return bytes(out)


def transact(port,body,expected_len):
    wire=packet(body)
    delay=0.045 if port.baudrate==1200 else 0.012
    report(f'TX {wire.hex(" ")}', wire=True)
    for v in wire:
        start=time.monotonic()
        port.write(bytes([v])); port.flush()
        echo=read_exact(port,1)
        if echo!=bytes([v]):
            raise ValueError(f'Unexpected cable echo: sent {v:02x}, received {echo.hex()}')
        time.sleep(max(0,delay-(time.monotonic()-start)))
    if read_exact(port,1)!=b'\x1c':
        raise ValueError('Unexpected radio response marker')
    reply=decode(read_exact(port,2*expected_len))
    if sum(reply)&255:
        raise ValueError('Radio response checksum failed')
    report(f'RX verified ({len(reply)} decoded bytes)', wire=True)
    return reply[:-1]


def expect_ack(port,body):
    if transact(port,body,6)!=ACK:
        raise ValueError('Unexpected acknowledgement')


def read_block(port,addr,n):
    req=read_request(addr,n)
    result=transact(port,req,n+7)
    expected=bytes([0,0x38,n+1,addr>>8,addr&255,0])
    if result[:6]!=expected or len(result[6:])!=n:
        raise ValueError(f'Unexpected reply header for address {addr:04x}')
    return result[6:]


def lines_off(port):
    port.dtr=False
    port.rts=False


def lines_on(port):
    port.dtr=True
    port.rts=True


def next_session(port):
    lines_off(port)
    time.sleep(0.09)
    port.reset_input_buffer()
    lines_on(port)


def download_codeplug(port, probe=False):
    # Match observed port setup and control-line sequence.
    lines_off(port)
    time.sleep(0.02)
    port.reset_input_buffer()
    lines_on(port)
    port.baudrate=1200
    report('Stage 1: initial session handshake')
    expect_ack(port,START)
    time.sleep(0.18)
    next_session(port)
    report('Stage 2: short diagnostic reads')
    read_block(port,0x2d8c,1)
    time.sleep(0.19)
    read_block(port,0x103f,1)
    time.sleep(0.19)
    if probe:
        print('Probe passed. No codeplug downloaded. Power-cycle radio after closing cable.',flush=True)
        return None
    next_session(port)
    report('Stage 3: captured session speed setup')
    expect_ack(port,SPEED)
    time.sleep(0.16)
    next_session(port)
    port.baudrate=9600
    report('Stage 4: download the fixed 640-byte codeplug area')
    result=bytearray()
    for offset in range(0, SIZE, 48):
        n=min(48, SIZE-offset)
        result.extend(read_block(port,0x2d80+offset,n))
        time.sleep(0.025)
    # Repeat the closing sequence observed in the RSS trace.
    next_session(port)
    lines_off(port)
    time.sleep(0.02)
    lines_on(port)
    report('Stage 5: finish captured programming session')
    expect_ack(port,END)
    return bytes(result)


def read_radio(port, probe=False):
    data = download_codeplug(port, probe=probe)
    if data is None:
        return None
    if len(data) != SIZE or data[18] != header_crc(data):
        raise ValueError('Downloaded data failed length or archive header checksum')
    if has_ls_header(data):
        validate_ls_backup(data)
    elif not 1 <= data[OFF + 1] <= MAX_MOBILE_CHANNELS or data[OFF + 2] != channel_crc(data, 15):
        raise ValueError('Downloaded data failed M1225 channel checksum')
    return data


def save_data(data, output=None):
    stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    path=Path(output) if output is not None else Path.home()/f'M1225-native-read-{stamp}.bin'
    with path.open('xb') as f:
        f.write(data)
    print(f'Saved {len(data)} bytes to {path}',flush=True)
    print('This is a raw decrypted codeplug block, not a complete RSS archive.',flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',help='Serial port override; default detects the Prolific cable')
    parser.add_argument('--probe',action='store_true',help='Only test the initial handshake and short reads')
    parser.add_argument('--output',help='New raw codeplug backup path; existing files are never overwritten')
    args=parser.parse_args()
    if args.output and Path(args.output).exists():
        print('Output path already exists; no radio communication attempted.',file=sys.stderr)
        return 1
    try:
        import serial
        from serial.tools import list_ports
    except ImportError:
        print('Missing pyserial. Ubuntu: sudo apt install python3-serial',file=sys.stderr)
        return 1
    device=args.port
    if device is None:
        matches=[p.device for p in list_ports.comports() if (p.vid,p.pid)==(0x067b,0x2303)]
        if len(matches)!=1:
            print(f'Expected exactly one Prolific 067b:2303 cable, found {matches}. Use --port to select one explicitly.',file=sys.stderr)
            return 1
        device=matches[0]
    print(f'Experimental native reader, cable: {device}',flush=True)
    print('Close RSS and power off its VM. Use only your backed-up M1225 for this test.',flush=True)
    port=None
    try:
        port=serial.Serial(port=None,baudrate=9600,bytesize=serial.SEVENBITS,parity=serial.PARITY_EVEN,
                           stopbits=serial.STOPBITS_TWO,timeout=0.25,write_timeout=1.0,
                           xonxoff=False,rtscts=False,dsrdtr=False)
        if os.name=='posix': port.exclusive=True
        port.port=device
        port.dtr=False; port.rts=False
        port.open()
        data=read_radio(port,probe=args.probe)
        if data is not None: save_data(data,args.output)
    except (Exception,KeyboardInterrupt) as e:
        print(f'STOP: {type(e).__name__}: {e}',file=sys.stderr,flush=True)
        print('No codeplug programming commands are implemented. Power-cycle the radio before another attempt.',file=sys.stderr)
        return 1
    finally:
        if port is not None and port.is_open:
            try: lines_off(port)
            finally: port.close()
    print('Finished. Power-cycle the radio before returning it to normal use.',flush=True)
    return 0

if __name__=='__main__':
    sys.exit(main())
