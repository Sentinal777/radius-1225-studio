# SPDX-License-Identifier: GPL-3.0-only
"""Codec for the named-channel M43DGC90J2AA codeplug layout."""

from dataclasses import dataclass
from typing import Final

from radius_core import Archive, OFF, STEPS, channel_crc, header_crc
from tone import decode_tone, set_tone

MODEL = 'M43DGC90J2AA'
HEADER = bytes.fromhex('0c0231111502')
BAND = (150_000_000, 174_000_000)
INTERMEDIATE_HZ = 44_850_000
REFERENCES = (2_400_000, 2_225_000, 2_100_000)
REFERENCE_ORDER = (2, 0, 1)
FILTER_EDGES = (
    147_600_000, 151_200_000, 154_800_000, 158_400_000, 162_000_000,
    165_600_000, 169_200_000, 172_800_000, 176_410_000,
)
RECEIVE_ONLY = b'\xff' * 3
COPYRIGHT_OFFSET = 0x26b
UNSET: Final = object()


def check_band(hz):
    if type(hz) is not int or not BAND[0] <= hz <= BAND[1]:
        raise ValueError(f'{MODEL} supports 150–174 MHz. Enter a frequency within that range.')


def decode_frequency(word, *, receive=False):
    if word == RECEIVE_ONLY and not receive:
        return None
    first, second, third = word
    selector = first >> 6
    direction = bool(first & 0x08)
    if selector == 3 or direction == receive:
        raise ValueError('Unsupported synthesizer word.')
    reference = REFERENCES[selector]
    step = STEPS[(first >> 4) & 3]
    n = ((first & 7) << 7) | (second >> 1)
    b = ((second & 1) << 3) | (third >> 5)
    c = third & 31
    prescaler = 8 if receive else 4
    quotient = (33 - c) * prescaler + 16 - b - 6
    remainder = n * step
    if not 16 - prescaler <= b <= 15 or remainder >= reference:
        raise ValueError('Invalid synthesizer divider.')
    return quotient * reference + remainder - (INTERMEDIATE_HZ if receive else 0)


def select_reference(oscillator, step):
    selector = REFERENCE_ORDER[0]
    for lower, upper in ((5, 45), (2, 48)):
        matches = []
        for candidate in REFERENCE_ORDER:
            reference = REFERENCES[candidate]
            phase = 100 * (oscillator % reference)
            if (lower * reference < phase < upper * reference
                    or (100 - upper) * reference < phase < (100 - lower) * reference):
                matches.append(candidate)
        if matches:
            selector = matches[0]
            break
    if REFERENCES[selector] % step:
        selector = next(candidate for candidate in reversed(REFERENCE_ORDER)
                        if REFERENCES[candidate] % step == 0)
    return selector


def encode_frequency(hz, *, receive=False):
    if hz is None and not receive:
        return RECEIVE_ONLY
    check_band(hz)
    oscillator = hz + (INTERMEDIATE_HZ if receive else 0)
    spacing = next((index for index, step in enumerate(STEPS) if oscillator % step == 0), None)
    if spacing is None:
        raise ValueError('Frequency must lie on a 6.25, 5, 3.75 or 2.5 kHz grid.')
    step = STEPS[spacing]
    selector = select_reference(oscillator, step)
    quotient, remainder = divmod(oscillator, REFERENCES[selector])
    n = remainder // step
    prescaler = 8 if receive else 4
    c, b = divmod(quotient + 5, prescaler)
    c = 33 - c
    b = 15 - b
    word = bytes((
        (selector << 6) | (spacing << 4) | (0 if receive else 8) | (n >> 7),
        ((n & 127) << 1) | (b >> 3),
        ((b & 7) << 5) | c,
    ))
    if decode_frequency(word, receive=receive) != hz:
        raise ValueError('Frequency cannot be represented by the supported synthesizer.')
    return word


def tracking_filter(hz):
    return max(0, sum(hz >= edge for edge in FILTER_EDGES) - 1)


def receive_spur(hz):
    # RSS uses separately rounded adjacent 1.99 MHz reference harmonics.
    harmonic = hz // 1_987_200
    return (harmonic * 0x1e5347 >= hz - 15_000
            or (harmonic + 1) * 0x1e51b9 <= hz + 15_000)


@dataclass(frozen=True)
class Channel:
    number: int
    alias: str
    rx_hz: int
    tx_hz: int | None
    rx_tone: str
    tx_tone: str


class MobileCodeplug:
    def __init__(self, archive):
        self.archive = archive
        self.data = archive.data
        self.count = archive.count
        if not 1 <= self.count <= 19 or archive.stride != 15 or archive.ambiguous:
            raise ValueError('Unsupported named-channel record layout.')
        if ((not archive.native and (len(archive.raw) != 700 or archive.model != MODEL))
                or self.data[10:16] != HEADER or self.data[OFF] != 0x2f):
            raise ValueError('Unsupported M1225 codeplug identity.')
        self.alias_header = OFF + 3 + 15 * self.count
        self.alias_start = self.alias_header + 3
        self.talk_start = self.alias_start + 8 * self.count
        self.talk_checksum = self.talk_start + 3 * self.count
        self.validate()

    def validate(self):
        data = self.data
        alias = self.alias_header
        if (data[alias:alias + 2] != bytes((0x5e, self.count))
                or self.talk_checksum >= COPYRIGHT_OFFSET
                or any(value != 0xff for value in data[self.talk_checksum + 1:COPYRIGHT_OFFSET])):
            raise ValueError('Unrecognized alias or talkaround layout.')
        if not all(32 <= value <= 126 for value in data[self.alias_start:self.talk_start]):
            raise ValueError('Alias table contains unsupported characters.')
        if (data[18] != header_crc(data) or data[OFF + 2] != channel_crc(data, 15)
                or sum(data[0x13:0x3a]) & 255 or sum(data[0x3a:0x6c]) & 255
                or sum(data[alias:self.talk_start]) & 255
                or sum(data[self.talk_start:self.talk_checksum + 1]) & 255):
            raise ValueError('A codeplug checksum failed.')
        rows = self.rows()
        for row in rows:
            check_band(row.rx_hz)
            if row.tx_hz is not None:
                check_band(row.tx_hz)
            offset = self.talk_position(row.number)
            if decode_frequency(data[offset:offset + 3]) != row.rx_hz:
                raise ValueError(f'Talkaround frequency disagrees with channel {row.number} RX.')

    def alias_position(self, number):
        self.archive.position(number)
        return self.alias_start + 8 * (number - 1)

    def talk_position(self, number):
        self.archive.position(number)
        return self.talk_start + 3 * (number - 1)

    def channel(self, number):
        record = self.archive.raw_record(number)
        offset = self.alias_position(number)
        return Channel(number, bytes(self.data[offset:offset + 8]).decode('ascii').rstrip(),
                       decode_frequency(record[1:4], receive=True), decode_frequency(record[4:7]),
                       decode_tone(record, receive=True), decode_tone(record, receive=False))

    def rows(self):
        return [self.channel(number) for number in range(1, self.count + 1)]

    def set_channel(self, number, *, alias=UNSET, rx_hz=UNSET, tx_hz=UNSET,
                    rx_tone=UNSET, tx_tone=UNSET):
        original = self.channel(number)
        record = bytearray(self.archive.raw_record(number))
        offset = self.archive.position(number)
        if alias is not UNSET:
            if (not isinstance(alias, str) or len(alias) > 8
                    or any(not 32 <= ord(char) <= 126 for char in alias)):
                raise ValueError('Aliases accept up to eight printable ASCII characters.')
        talk = None
        if rx_hz is not UNSET and rx_hz != original.rx_hz:
            record[1:4] = encode_frequency(rx_hz, receive=True)
            talk = encode_frequency(rx_hz)
            record[12] = (record[12] & ~0x40) | (0x40 if receive_spur(rx_hz) else 0)
            record[13] = (record[13] & 0xf8) | tracking_filter(rx_hz)
        if tx_hz is not UNSET and tx_hz != original.tx_hz:
            record[4:7] = encode_frequency(tx_hz)
            filt = tracking_filter(tx_hz) if tx_hz is not None else 0
            record[11] = (record[11] & 0xf8) | filt
        if rx_tone is not UNSET and rx_tone != original.rx_tone:
            set_tone(record, rx_tone, receive=True)
        if tx_tone is not UNSET and tx_tone != original.tx_tone:
            set_tone(record, tx_tone, receive=False)
        self.data[offset:offset + 15] = record
        if alias is not UNSET and alias != original.alias:
            offset = self.alias_position(number)
            self.data[offset:offset + 8] = alias.ljust(8).encode('ascii')
        if talk is not None:
            offset = self.talk_position(number)
            self.data[offset:offset + 3] = talk
        self.rechecksum()

    def rechecksum(self):
        self.data[OFF + 2] = channel_crc(self.data, 15)
        alias = self.alias_header
        self.data[alias + 2] = (-sum(self.data[alias:alias + 2])
                                - sum(self.data[self.alias_start:self.talk_start])) & 255
        self.data[self.talk_checksum] = -sum(self.data[self.talk_start:self.talk_checksum]) & 255

    def export(self):
        self.validate()
        return self.archive.serialize()


def open_mobile(archive):
    """Dispatch the known profile; other layouts remain with the legacy viewer."""
    if archive.model == MODEL or (archive.native and archive.data[10:16] == HEADER):
        return MobileCodeplug(archive)
    return None
