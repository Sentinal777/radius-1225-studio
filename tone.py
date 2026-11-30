# SPDX-License-Identifier: GPL-3.0-only
"""Squelch words and mode flags for the supported M1225 layout."""

from decimal import Decimal, InvalidOperation

CLOCK_HZ = 7_948_800
CTCSS = (
    670, 693, 719, 744, 770, 797, 825, 854, 885, 915, 948, 974, 1000, 1035,
    1072, 1109, 1148, 1188, 1230, 1273, 1318, 1365, 1413, 1462, 1514, 1567,
    1622, 1679, 1738, 1799, 1862, 1928, 2035, 2065, 2107, 2181, 2257, 2291,
    2336, 2418, 2503, 2541,
)
RX_FILTER_TONES = frozenset((*CTCSS[:17], 1799, 2035, 2065, 2257, 2291, 2503, 2541))
DCS_WORDS = frozenset((
    19, 21, 22, 25, 26, 35, 39, 41, 44, 53, 57, 58, 59, 60, 76, 77, 78, 85,
    89, 90, 92, 99, 106, 109, 110, 114, 117, 122, 124, 133, 147, 150, 163,
    164, 165, 169, 177, 179, 181, 185, 198, 201, 205, 217, 227, 230, 233, 244,
    245, 249, 265, 266, 267, 275, 281, 282, 293, 308, 309, 310, 323, 326,
    334, 346, 358, 373, 390, 394, 404, 407, 409, 410, 421, 428, 434, 436,
    451, 458, 467, 473, 474, 476, 483, 492,
))
RX_FLAGS = (0x00, 0x04, 0x28, 0x0c)
TX_FLAGS = (0x00, 0x01, 0x02, 0x13)


def clock_divisor(tenths, receive):
    numerator = CLOCK_HZ * 10
    denominator = tenths * (16 if receive else 48)
    return (2 * numerator + denominator) // (2 * denominator)


def decode_tone(record, *, receive):
    flags = RX_FLAGS if receive else TX_FLAGS
    mask = flags[1] | flags[2] | flags[3]
    mode = record[12] & mask
    offset = 7 if receive else 9
    raw = int.from_bytes(record[offset:offset + 2], 'big')
    if mode == flags[0]:
        return 'None'
    if mode == flags[1]:
        for tenths in CTCSS:
            if clock_divisor(tenths, receive) == raw:
                return f'{tenths / 10:.1f}'
    if mode in flags[2:] and raw in DCS_WORDS:
        return f'D{raw:03o}{"N" if mode == flags[2] else "I"}'
    return 'Unsupported'


def set_tone(record, value, *, receive):
    flags = RX_FLAGS if receive else TX_FLAGS
    mask = flags[1] | flags[2] | flags[3]
    offset = 7 if receive else 9
    value = value.strip().upper()
    tenths = None
    if value in ('', 'NONE'):
        mode, word = 0, 0
    elif len(value) == 5 and value.startswith('D') and value[-1] in 'NI':
        try:
            word = int(value[1:4], 8)
        except ValueError:
            word = -1
        if word not in DCS_WORDS:
            raise ValueError('Choose a DCS code supported by Motorola RSS.')
        mode = 2 if value[-1] == 'N' else 3
    else:
        try:
            tenths = Decimal(value) * 10
        except InvalidOperation:
            tenths = None
        if tenths not in CTCSS:
            raise ValueError('Enter a standard CTCSS tone, None, or a DCS code such as D023N.')
        word = clock_divisor(int(tenths), receive)
        mode = 1
    record[offset:offset + 2] = word.to_bytes(2, 'big')
    record[12] = (record[12] & ~mask) | flags[mode]
    if receive:
        record[11] = (record[11] & ~0x08) | (0x08 if tenths in RX_FILTER_TONES else 0)
