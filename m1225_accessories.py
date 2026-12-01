# SPDX-License-Identifier: GPL-3.0-only
"""Expanded accessory connector fields for the named-channel VHF M1225."""

from dataclasses import dataclass


INPUTS = ('Unassigned', 'External PTT', 'I/O hook', 'RX audio mute', 'Public address')
OUTPUTS = ('Unassigned', 'External alarm', 'PL/DPL-qualified carrier detect', 'Raw carrier detect')
PINS = {4: 0x59, 6: 0x54, 8: 0x56, 9: 0x55, 12: 0x57, 14: 0x58}
BIDIRECTIONAL = frozenset((8, 12, 14))
PIN_MASKS = {4: 0x4f, 6: 0x6f, 8: 0xef, 9: 0x6f, 12: 0xef, 14: 0xef}
PACKAGE_CODES = {'General I/O': 1, 'Remote': 2, 'Phone Patch': 3, 'Public Address': 8}
PACKAGE_WORDS = {
    'General I/O': (0xc0, 0x00, 0x80, 0x00, 0x00, 0x00),
    'Remote': (0xc0, 0x00, 0x80, 0x00, 0x00, 0x22),
    'Phone Patch': (0xc0, 0x00, 0x82, 0x00, 0x00, 0x83),
    'Public Address': (0xc0, 0x00, 0x00, 0x00, 0x00, 0x24),
}


@dataclass(frozen=True)
class PinSetting:
    direction: str
    function: str
    debounce: bool
    high: bool


def directions(number):
    if number in BIDIRECTIONAL:
        return ('Input', 'Output')
    return ('Output',) if number == 4 else ('Input',)


def functions(direction):
    return OUTPUTS if direction == 'Output' else INPUTS


def decode_pin(number, raw):
    direction = directions(number)[0]
    if number in BIDIRECTIONAL and raw & 0x80:
        direction = 'Output'
    names = functions(direction)
    index = raw & 0x0f
    return PinSetting(direction, names[index] if index < len(names) else 'Unknown',
                      direction == 'Input' and bool(raw & 0x20), bool(raw & 0x40))


def read_pins(data):
    return {number: decode_pin(number, data[offset]) for number, offset in PINS.items()}


def accessory_mode(data):
    return next((name for name, code in PACKAGE_CODES.items() if data[0x52] & 0x0f == code), None)


def package_pins(mode):
    return {number: decode_pin(number, raw) for number, raw in zip(PINS, PACKAGE_WORDS[mode])}


def set_rx_audio(data, flat):
    data[0x46] = (data[0x46] & ~2) | (2 if flat else 0)
    data[0x6b] = -sum(data[0x3a:0x6b]) & 255


def store_pins(data, mode, pins):
    if mode not in PACKAGE_CODES or tuple(pins) != tuple(PINS):
        raise ValueError('Select a supported accessory package and all six pin assignments.')
    original = read_pins(data)
    raw = bytearray(data)
    assigned_inputs = set()
    for number, settings in pins.items():
        if settings.direction == 'Input' and settings.function not in ('Unassigned', 'Unknown'):
            if settings.function in assigned_inputs:
                raise ValueError('Use each accessory input function at most once.')
            assigned_inputs.add(settings.function)
        if settings == original[number]:
            continue
        names = functions(settings.direction)
        if (settings.direction not in directions(number) or settings.function not in names
                or (settings.debounce and settings.direction != 'Input')):
            raise ValueError(f'Choose a supported function and direction for pin {number}.')
        value = names.index(settings.function)
        value |= 0x80 if settings.direction == 'Output' else 0
        value |= 0x20 if settings.debounce else 0
        value |= 0x40 if settings.high else 0
        mask, offset = PIN_MASKS[number], PINS[number]
        raw[offset] = (raw[offset] & ~mask) | (value & mask)
    custom = 0x80 if pins != package_pins(mode) else 0
    raw[0x52] = (raw[0x52] & ~0x8f) | PACKAGE_CODES[mode] | custom
    raw[0x6b] = -sum(raw[0x3a:0x6b]) & 255
    data[:] = raw
