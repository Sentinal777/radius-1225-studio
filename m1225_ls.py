# SPDX-License-Identifier: GPL-3.0-only
"""Conventional channel settings verified against the M1225 LS archive editor."""

from dataclasses import dataclass

from m1225 import (INTERMEDIATE_HZ, MobileProfile, decode_frequency, encode_frequency,
                   receive_spur, select_reference, tracking_filter)
from radius_core import LS_CONVENTIONAL, LS_MODEL, LS_STRIDE, STEPS, ls_layout
from tone import DCS_WORDS, decode_tone, set_tone


LS_BAND = (450_000_000, 474_000_000)
LS_PROFILE = MobileProfile(LS_MODEL, b'', LS_BAND, uhf=True)


@dataclass(frozen=True)
class LsChannel:
    alias: str
    rx_hz: int
    tx_hz: int | None
    rx_tone: str
    tx_tone: str
    bandwidth: str
    busy_lockout: bool
    xpand: bool
    scan_reply: bool


def conventional_channel(archive, number):
    if not archive.ls:
        raise ValueError('Open an M1225 LS codeplug.')
    record = archive.raw_record(number)
    alias_start = ls_layout(archive.data).pairs_end
    slot = record[0] & 0x3f
    alias = ''
    if (record[0] & 0xc0 == 0x40 and archive.data[0x5e:0x60] != b'\x00\x00'
            and slot < archive.data[alias_start + 2]):
        start = alias_start + 3 + slot * 7
        alias = archive.data[start:start + 7].decode('ascii', 'replace').rstrip()
    narrow = bool(record[13] & 8)
    return LsChannel(alias, decode_frequency(record[1:4], receive=True, uhf=True),
                     decode_frequency(record[4:7], uhf=True),
                     receive_tone(record), decode_tone(record, receive=False),
                     'Narrow' if narrow else 'Wide', bool(record[12] & 0x80),
                     not narrow and bool(record[11] & 0x40), bool(record[13] & 0x20))


def encode_ls_frequency(hz, *, receive):
    if type(hz) is not int or not LS_BAND[0] <= hz <= LS_BAND[1]:
        raise ValueError('The M1225 LS supports 450–474 MHz.')
    oscillator = hz - INTERMEDIATE_HZ if receive else hz
    step = next((step for step in STEPS if oscillator % step == 0), None)
    if step is None:
        raise ValueError('Frequency must lie on a 6.25, 5, 3.75 or 2.5 kHz grid.')
    reference = 2 if step == 5_000 else select_reference(oscillator, step)
    return encode_frequency(hz, receive=receive, profile=LS_PROFILE, reference=reference)


def receive_tone(record):
    if record[12] & 0x2c == 0x08:
        word = int.from_bytes(record[7:9], 'big')
        return f'D{word:03o}N' if word in DCS_WORDS else 'Unsupported'
    return decode_tone(record, receive=True)


def set_ls_tone(record, tone, *, receive):
    tone = tone.strip().upper()
    if tone.startswith('D') and tone.endswith('I'):
        raise ValueError('M1225 LS tone editing supports normal-polarity DPL.')
    filter_flag = record[11] & 8
    set_tone(record, tone, receive=receive)
    if receive:
        record[12] &= ~0x20
        record[11] = (record[11] & ~8) | filter_flag


def set_conventional_channel(archive, number, *, rx_hz, tx_hz, bandwidth,
                             busy_lockout, xpand, scan_reply, rx_tone, tx_tone):
    original = conventional_channel(archive, number)
    if bandwidth not in ('Narrow', 'Wide'):
        raise ValueError('Select wide or narrow channel spacing.')
    if any(type(flag) is not bool for flag in (busy_lockout, xpand, scan_reply)):
        raise ValueError('Use on or off for conventional channel options.')
    data = bytearray(archive.data)
    layout = ls_layout(data)
    ltr_start = layout.pairs_start - 7
    start = archive.position(number)
    record = bytearray(archive.raw_record(number))
    if rx_hz != original.rx_hz:
        record[1:4] = encode_ls_frequency(rx_hz, receive=True)
        record[12] = (record[12] & ~0x40) | (0x40 if receive_spur(rx_hz, uhf=True) else 0)
        record[13] = (record[13] & ~7) | tracking_filter(rx_hz, uhf=True)
        talk_start = LS_CONVENTIONAL + 3 + LS_STRIDE * archive.count
        if talk_start < ltr_start:
            offset = talk_start + (number - 1) * 3
            data[offset:offset + 3] = encode_ls_frequency(rx_hz, receive=False)
    if tx_hz != original.tx_hz:
        record[4:7] = b'\xff\xff\xff' if tx_hz is None else encode_ls_frequency(tx_hz, receive=False)
        index = 4 if tx_hz is None else tracking_filter(tx_hz, uhf=True)
        record[11] = (record[11] & ~7) | index
    if rx_tone != original.rx_tone:
        set_ls_tone(record, rx_tone, receive=True)
    if tx_hz is None and (original.tx_hz is not None or tx_tone != original.tx_tone):
        set_ls_tone(record, 'None', receive=False)
    elif tx_tone != original.tx_tone:
        set_ls_tone(record, tx_tone, receive=False)
    if bandwidth != original.bandwidth:
        record[13] = (record[13] & ~8) | (8 if bandwidth == 'Narrow' else 0)
    if bandwidth != original.bandwidth or xpand != original.xpand:
        record[11] = (record[11] & ~0x40) | (0x40 if bandwidth == 'Narrow' or xpand else 0)
    record[12] = (record[12] & ~0x80) | (0x80 if busy_lockout else 0)
    record[13] = (record[13] & ~0x20) | (0x20 if scan_reply else 0)
    data[start:start + LS_STRIDE] = record
    checksum = LS_CONVENTIONAL + 1
    data[checksum] = (data[checksum] - sum(data[LS_CONVENTIONAL:ltr_start])) & 255
    ls_layout(data)
    archive.data[:] = data
