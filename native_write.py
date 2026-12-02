#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Native M1225 accessory programmer for the observed VHF layout.
Derived from an observed successful RSS v4.0 write and independent native readback.
Requires the original RSS archive for the tested VHF model; no arbitrary writes.
"""
import argparse
from contextlib import contextmanager, suppress
import datetime
import os
from pathlib import Path
import sys
import tempfile
import time
from radius_core import Archive
import native_read as nr
from diagnostics import report

MODEL = 'M43DGC90J2AA'
ALLOWED = frozenset((0x46, 0x52, 0x56, 0x6b))
COS = {'null': (0x01, 0x80), 'pl': (0x81, 0x82), 'csq': (0x81, 0x83)}
AUDIO = {'muted': 0x08, 'flat': 0x0a}
BASE = 0x2d80
PROMPT = 'USER ACTION: '


def validate(data):
    data = bytes(data)
    if len(data) != 640 or not Archive.load(data).native:
        raise ValueError('Expected a valid 640-byte raw M1225 backup.')
    if sum(data[0x3a:0x6c]) & 255:
        raise ValueError('Accessory checksum failed.')
    if (data[0x52], data[0x56]) not in COS.values() or data[0x46] not in AUDIO.values():
        raise ValueError('Accessory layout or settings are outside the three tested pin-8 and two audio configurations.')
    # Guard against using the observed accessory offsets in an unrelated layout.
    if data[0x0a:0x10] != bytes.fromhex('0c0231111502') or data[0x6d] != 19:
        raise ValueError('Unsupported radio configuration/header; first write limited to the observed 19-record VHF radio layout.')
    return data


def reference_bytes(path):
    a = Archive.load(Path(path).read_bytes())
    if a.model != MODEL or a.family != 'M1225' or a.band_hint != 'VHF' or not a.encrypted:
        raise ValueError(f'Choose the original encrypted RSS archive for {MODEL}; not a raw backup or another radio.')
    return validate(a.data[:640])


def check_reference(before, reference):
    before, reference = validate(before), validate(reference)
    if any(x != y for i, (x, y) in enumerate(zip(before, reference)) if i not in ALLOWED):
        raise ValueError('Radio does not match the reference archive outside verified accessory fields. No write allowed.')


def make_target(before, reference, cos, audio):
    check_reference(before, reference)
    b = bytearray(before)
    if cos != 'keep': b[0x52], b[0x56] = COS[cos]
    if audio != 'keep': b[0x46] = AUDIO[audio]
    b[0x6b] = (-sum(b[0x3a:0x6b])) & 255
    check_reference(b, before)
    return bytes(b)


def write_requests(before, target):
    check_reference(before, target)
    if before == target: raise ValueError('No changes; no programming needed.')
    yield from block_requests(target)


def block_requests(target):
    for off in range(58,640,16):
        payload = target[off:min(off+16,640)]
        addr = BASE+off
        yield bytes((0,0x59,len(payload)+1,addr>>8,addr&255,0))+payload


@contextmanager
def open_port(device):
    import serial
    port=serial.Serial(port=None,baudrate=9600,bytesize=serial.SEVENBITS,parity=serial.PARITY_EVEN,
                       stopbits=serial.STOPBITS_TWO,timeout=0.25,write_timeout=1.0,
                       xonxoff=False,rtscts=False,dsrdtr=False)
    if os.name=='posix': port.exclusive=True
    port.port=device
    port.dtr=False; port.rts=False
    try:
        port.open()
        yield port
    finally:
        if port.is_open:
            try: nr.lines_off(port)
            finally: port.close()


def write_radio(port, before, target):
    send_write_session(port, before, list(write_requests(before, target)))


def send_write_session(port, before, requests):
    # RSS write trace: five preliminary reads, start, two diagnostics,
    # speed change, 37 contiguous block writes, close. No retries.
    nr.lines_off(port); time.sleep(0.02); port.reset_input_buffer(); nr.lines_on(port)
    port.baudrate=1200
    def read_check(addr,n,expected):
        actual=nr.read_block(port,addr,n)
        if actual != expected:
            raise ValueError(f'Radio identity/diagnostic mismatch at {addr:04x}; stopping.')
    preliminary=[(BASE,10,before[:10]),(BASE+11,1,before[11:12]),
                 (BASE+12,1,before[12:13]),(BASE+13,1,before[13:14]),(0x103f,1,b'\xcb')]
    report('Write preflight: verify radio serial and observed diagnostics.')
    for i,(addr,n,expected) in enumerate(preliminary):
        if i: nr.next_session(port)
        read_check(addr,n,expected)
        time.sleep(0.18)
    nr.next_session(port); nr.expect_ack(port,nr.START); time.sleep(0.18)
    nr.next_session(port); read_check(BASE+12,1,before[12:13]); time.sleep(0.19)
    read_check(0x103f,1,b'\xcb'); time.sleep(0.19)
    nr.next_session(port); nr.expect_ack(port,nr.SPEED); time.sleep(0.18)
    nr.next_session(port); port.baudrate=9600
    for i,body in enumerate(requests,1):
        report(f'Programming observed RSS block {i}/{len(requests)}')
        nr.expect_ack(port,body)
        time.sleep(0.035)
    nr.next_session(port); nr.lines_off(port); time.sleep(0.02); nr.lines_on(port)
    nr.expect_ack(port,nr.END)
    report('All write acknowledgments received; readback still required.')


def save_unique(directory, label, data):
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    fd, name = tempfile.mkstemp(prefix=f'M1225-{label}-{stamp}-', suffix='.bin', dir=directory)
    path = Path(name)
    try:
        with os.fdopen(fd, 'wb') as backup:
            backup.write(data)
            backup.flush()
            os.fsync(backup.fileno())
    except BaseException:
        with suppress(OSError):
            path.unlink()
        raise
    report(f'Saved {label}: {path}')
    return path


def choose_port(device=None):
    from serial.tools import list_ports
    matches=[p.device for p in list_ports.comports() if (p.vid,p.pid)==(0x067b,0x2303)]
    if device is not None:
        if device not in matches: raise ValueError('Selected device is not the tested Prolific USB cable.')
        return device
    if len(matches)!=1: raise ValueError(f'Expected exactly one Prolific cable; found {matches}.')
    return matches[0]


def prompt(message, word):
    print(PROMPT+message+f' Type {word} to continue.',flush=True)
    if input().strip()!=word: raise RuntimeError('Cancelled by user.')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference',required=True,help='Original encrypted RSS archive for the tested VHF M1225')
    parser.add_argument('--port')
    parser.add_argument('--cos',choices=('keep',*COS),default='keep')
    parser.add_argument('--audio',choices=('keep',*AUDIO),default='keep')
    parser.add_argument('--apply',action='store_true',help='Allow programming after backup and explicit confirmation; otherwise read and preview only')
    args=parser.parse_args(argv)
    write_started=False; before_path=None
    try:
        reference=reference_bytes(args.reference)
        device=choose_port(args.port)
        print(f'Experimental accessory-only writer — {MODEL}, {device}.',flush=True)
        print('VM must be shut down. Use stable power, a proper antenna/dummy load, and no PTT. Power-cycle before starting.',flush=True)
        with open_port(device) as port: before=validate(nr.read_radio(port))
        before_path=save_unique(Path.home(),'pre-write',before)
        target=make_target(before,reference,args.cos,args.audio)
        changes=[(i,x,y) for i,(x,y) in enumerate(zip(before,target)) if x!=y]
        print('Planned changes:',flush=True)
        for i,x,y in changes: print(f'  0x{i:04X}: {x:02X} -> {y:02X}',flush=True)
        if not changes:
            print('Already configured as requested. No write sent.',flush=True); return 0
        if not args.apply:
            print('Preview only. No write sent. Power-cycle before normal use.',flush=True); return 0
        save_unique(Path.home(),'write-target',target)
        prompt('Backup complete. Power-cycle the SAME radio now; keep the cable attached. Confirm you want the experimental RSS-style write of the 582-byte configuration region.', 'WRITE')
        if choose_port(args.port)!=device: raise ValueError('Cable changed after preflight; refusing write.')
        write_started=True
        with open_port(device) as port: write_radio(port,before,target)
        prompt('All blocks acknowledged. Power-cycle the SAME radio to independently read back the configuration.', 'VERIFY')
        if choose_port(args.port)!=device: raise ValueError('Cable changed before verification.')
        with open_port(device) as port: actual=nr.read_radio(port)
        save_unique(Path.home(),'post-write',actual)
        if actual != target:
            raise ValueError('Readback differs from intended 640-byte target. No automatic retry or rollback.')
        print('VERIFIED: all 640 readback bytes match the intended configuration.',flush=True)
        print('Power-cycle radio before normal use.',flush=True)
        return 0
    except (Exception,KeyboardInterrupt) as exc:
        print(f'STOP: {type(exc).__name__}: {exc}',file=sys.stderr,flush=True)
        if before_path: print(f'Pre-write backup: {before_path}',file=sys.stderr,flush=True)
        print('Write/verification may be incomplete. Do not retry blindly. Preserve log and backup; use original RSS for recovery if required.' if write_started else 'No write phase started.',file=sys.stderr,flush=True)
        print('Power-cycle radio before any further communication.',file=sys.stderr,flush=True)
        return 1

if __name__=='__main__': sys.exit(main())
