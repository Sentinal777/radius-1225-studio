# SPDX-License-Identifier: GPL-3.0-only
"""RSS DTMF system and phone repertoire records for the named-channel M1225."""

from dataclasses import dataclass


SYSTEM_TAG = 0x5a
PHONE_TAG = 0x40
DTMF_HEADER = 0x29
QCII_HEADER = 0x2b
GENERIC_HEADER = 0x2d
SYSTEM_SIZE = 22
PHONE_SIZE = 10
DTMF_DEFAULT = bytes.fromhex('29 00 79 1e 00 00 00 00 bf ff ff ff cf ff ff ff 12 04 00 10 00 00')
PHONE_DEFAULT = bytes.fromhex('01 0a a1 23 45 67 89 ff ff ff')
PHONE_DISPLAYS = {0: 'Phone entry', 0x40: 'Alias', 0xc0: 'Phone number'}
DIAL_CODES = {**{digit: int(digit) for digit in '123456789'}, '0': 0xa, '*': 0xb, '#': 0xc}
DIAL_SYMBOLS = {code: digit for digit, code in DIAL_CODES.items()}


@dataclass(frozen=True)
class DtmfSystem:
    access: str
    deaccess: str
    side_tone: bool
    short_side_tone: bool
    auto_monitor: bool
    honor_lockout: bool
    duration: int
    interval: int
    pretime: int
    pause: int


@dataclass(frozen=True)
class PhoneEntry:
    digits: str
    display: str
    alias_slot: int | None = None


def bank_records(bank, size):
    if not bank:
        return ()
    if len(bank) != 3 + size * bank[1]:
        raise ValueError('This codeplug has an unsupported table record length.')
    return tuple(bank[start:start + size] for start in range(3, len(bank), size))


def encode_bank(tag, records):
    if not records:
        return b''
    payload = b''.join(records)
    header = bytes((tag, len(records)))
    return header + bytes((-(sum(header) + sum(payload)) & 255,)) + payload


def decode_digits(data):
    symbols = []
    ended = False
    for value in data:
        for code in (value >> 4, value & 15):
            if code == 15:
                ended = True
            elif ended or code not in DIAL_SYMBOLS:
                raise ValueError('Unsupported character in this dial string.')
            else:
                symbols.append(DIAL_SYMBOLS[code])
    return ''.join(symbols)


def encode_digits(digits, size):
    if len(digits) > size * 2 or any(digit not in DIAL_CODES for digit in digits):
        raise ValueError(f'Enter up to {size * 2} digits using 0–9, * and #.')
    values = [DIAL_CODES[digit] for digit in digits] + [15] * (2 * size - len(digits))
    return bytes(values[index] << 4 | values[index + 1] for index in range(0, len(values), 2))


def decode_dtmf(record):
    if record[0] != DTMF_HEADER:
        raise ValueError('This system is not DTMF/Phone.')
    return DtmfSystem(decode_digits(record[8:12]), decode_digits(record[12:16]),
                      bool(record[5] & 0x40), bool(record[5] & 0x20),
                      bool(record[19] & 0x80), bool(record[19] & 0x10),
                      record[16], record[17], record[3], record[2])


def encode_dtmf(settings, existing=DTMF_DEFAULT):
    prior = decode_dtmf(existing)
    for name in ('duration', 'interval', 'pretime', 'pause'):
        value = getattr(settings, name)
        if value != getattr(prior, name) and (type(value) is not int or not 0 <= value <= 254):
            raise ValueError('Select a DTMF timing value within 0–4.191 seconds.')
    record = bytearray(existing)
    record[8:12] = encode_digits(settings.access, 4)
    record[12:16] = encode_digits(settings.deaccess, 4)
    record[5] = (record[5] & ~0x60) | (0x40 * settings.side_tone) | (0x20 * settings.short_side_tone)
    record[19] = (record[19] & ~0x90) | (0x80 * settings.auto_monitor) | (0x10 * settings.honor_lockout)
    record[16], record[17], record[3], record[2] = settings.duration, settings.interval, settings.pretime, settings.pause
    return bytes(record)


def decode_phone(record, alias_count):
    digits = decode_digits(record[2:10])
    display = PHONE_DISPLAYS.get(record[0] & 0xc0)
    alias = record[0] & 0x3f if display == 'Alias' else None
    if display is None or len(digits) != record[1] or (alias is not None and alias >= alias_count):
        raise ValueError('The phone entry uses unrecognized display or dial data.')
    return PhoneEntry(digits, display, alias)


def encode_phone(entry, alias_count, existing=PHONE_DEFAULT):
    if not entry.digits:
        raise ValueError('Enter a phone number.')
    data = encode_digits(entry.digits, 8)
    code = next((code for code, name in PHONE_DISPLAYS.items() if name == entry.display), None)
    if code is None:
        raise ValueError('Select a supported phone display.')
    if entry.display == 'Alias':
        slot = entry.alias_slot
        if type(slot) is not int or not 0 <= slot < min(alias_count, 0x3f):
            raise ValueError('Select an existing alias for the phone display.')
    else:
        slot = existing[0] & 0x3f
    return bytes((slot | code, len(entry.digits))) + data
