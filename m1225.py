# SPDX-License-Identifier: GPL-3.0-only
"""Codec for the named-channel M43DGC90J2AA codeplug layout."""

from dataclasses import dataclass
from typing import Final

from radius_core import Archive, OFF, STEPS, channel_crc, header_crc, mhz_to_hz
from tone import decode_tone, set_tone

MODEL = 'M43DGC90J2AA'
HEADER = bytes.fromhex('0c0231111502')
BAND = (150_000_000, 174_000_000)
EXPERIMENTAL_RX_BAND = (140_000_000, 184_000_000)
INTERMEDIATE_HZ = 44_850_000
REFERENCES = (2_400_000, 2_225_000, 2_100_000)
REFERENCE_ORDER = (2, 0, 1)
FILTER_EDGES = (
    147_600_000, 151_200_000, 154_800_000, 158_400_000, 162_000_000,
    165_600_000, 169_200_000, 172_800_000, 176_410_000,
)
RECEIVE_ONLY = b'\xff' * 3
COPYRIGHT_OFFSET = 0x26b
MAX_DRAFT_CHANNELS = 24
ALIAS_INDEX_MASK = 0x3f
NO_ALIAS = ALIAS_INDEX_MASK
UNSET: Final = object()


def in_band(hz):
    return type(hz) is int and BAND[0] <= hz <= BAND[1]


def check_band(hz):
    if not in_band(hz):
        raise ValueError(f'{MODEL} supports 150–174 MHz. Enter a frequency within that range.')


def check_experimental_rx(hz):
    if type(hz) is not int or not EXPERIMENTAL_RX_BAND[0] <= hz <= EXPERIMENTAL_RX_BAND[1]:
        raise ValueError('The RSS extended RX calculation accepts 140–184 MHz.')


def rss_frequency_entry(value):
    """Decode RSS Shift-number-row input and test its model range."""
    shifted = '!@#$%^&*()'
    experimental = any(character in shifted for character in value)
    frequency = mhz_to_hz(value.translate(str.maketrans(shifted, '1234567890')))
    (check_experimental_rx if experimental else check_band)(frequency)
    return frequency, experimental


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


def encode_frequency(hz, *, receive=False, experimental_rx=False):
    if hz is None and not receive:
        return RECEIVE_ONLY
    if receive and experimental_rx:
        check_experimental_rx(hz)
    else:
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
    if hz >= EXPERIMENTAL_RX_BAND[1]:
        return 0
    return min(7, max(0, sum(hz >= edge for edge in FILTER_EDGES) - 1))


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

    @property
    def experimental_rx(self):
        return not in_band(self.rx_hz)


class MobileCodeplug:
    def __init__(self, archive):
        self.archive = archive
        self.data = archive.data
        if not 1 <= self.count <= MAX_DRAFT_CHANNELS or archive.stride != 15 or archive.ambiguous:
            raise ValueError('Unsupported named-channel record layout.')
        if ((not archive.native and (len(archive.raw) != 700 or archive.model != MODEL))
                or self.data[10:16] != HEADER or self.data[OFF] != 0x2f):
            raise ValueError('Unsupported M1225 codeplug identity.')
        self.validate()

    @property
    def count(self):
        return self.archive.count

    @property
    def alias_header(self):
        return OFF + 3 + 15 * self.count

    @property
    def alias_start(self):
        return self.alias_header + 3

    @property
    def alias_count(self):
        return self.data[self.alias_header + 1]

    @property
    def talk_start(self):
        return self.alias_start + 8 * self.alias_count

    @property
    def talk_checksum(self):
        return self.talk_start + 3 * self.count

    def validate(self):
        data = self.data
        alias = self.alias_header
        if (data[alias] != 0x5e or self.alias_count >= NO_ALIAS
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
        for row in self.rows():
            talk = self.talk_frequency(row.number)
            if row.experimental_rx:
                check_experimental_rx(row.rx_hz)
                if row.tx_hz is not None or not in_band(talk):
                    raise ValueError(f'Experimental channel {row.number} requires disabled TX and an in-band talkaround word.')
            else:
                if row.tx_hz is not None:
                    check_band(row.tx_hz)
                if talk != row.rx_hz:
                    raise ValueError(f'Talkaround frequency disagrees with channel {row.number} RX.')

    def alias_position(self, number):
        index = self.archive.raw_record(number)[0] & ALIAS_INDEX_MASK
        if index == NO_ALIAS:
            return None
        if index >= self.alias_count:
            raise ValueError(f'Channel {number} references a missing alias.')
        return self.alias_start + 8 * index

    def talk_position(self, number):
        self.archive.position(number)
        return self.talk_start + 3 * (number - 1)

    def talk_frequency(self, number):
        offset = self.talk_position(number)
        return decode_frequency(self.data[offset:offset + 3])

    def channel(self, number):
        record = self.archive.raw_record(number)
        offset = self.alias_position(number)
        alias = bytes(self.data[offset:offset + 8]).decode('ascii').rstrip() if offset is not None else ''
        return Channel(number, alias,
                       decode_frequency(record[1:4], receive=True), decode_frequency(record[4:7]),
                       decode_tone(record, receive=True), decode_tone(record, receive=False))

    def rows(self):
        return [self.channel(number) for number in range(1, self.count + 1)]

    def set_channel(self, number, *, alias=UNSET, rx_hz=UNSET, tx_hz=UNSET,
                    rx_tone=UNSET, tx_tone=UNSET, experimental_rx=False):
        original = self.channel(number)
        record = bytearray(self.archive.raw_record(number))
        if alias is not UNSET:
            if (not isinstance(alias, str) or len(alias) > 8
                    or any(not 32 <= ord(char) <= 126 for char in alias)):
                raise ValueError('Aliases accept up to eight printable ASCII characters.')
        talk = None
        updated_rx = original.rx_hz if rx_hz is UNSET else rx_hz
        updated_tx = original.tx_hz if tx_hz is UNSET else tx_hz
        extended = not in_band(updated_rx)
        if extended:
            if original.tx_hz is not None or updated_tx is not None:
                raise ValueError('Use an existing receive-only channel for an experimental frequency.')
            if updated_rx != original.rx_hz and not experimental_rx:
                raise ValueError('Enable Experimental RX before entering an out-of-band frequency.')
        if updated_rx != original.rx_hz:
            record[1:4] = encode_frequency(updated_rx, receive=True, experimental_rx=extended)
            if not extended:
                talk = encode_frequency(updated_rx)
            record[12] = (record[12] & ~0x40) | (0x40 if receive_spur(updated_rx) else 0)
            record[13] = (record[13] & 0xf8) | tracking_filter(updated_rx)
        if tx_hz is not UNSET and tx_hz != original.tx_hz:
            record[4:7] = encode_frequency(tx_hz)
            filt = tracking_filter(tx_hz) if tx_hz is not None else 0
            record[11] = (record[11] & 0xf8) | filt
        if rx_tone is not UNSET and rx_tone != original.rx_tone:
            set_tone(record, rx_tone, receive=True)
        if tx_tone is not UNSET and tx_tone != original.tx_tone:
            set_tone(record, tx_tone, receive=False)
        alias_changed = alias is not UNSET and alias != original.alias
        if not alias_changed and record == self.archive.raw_record(number) and talk is None:
            return
        channels = self._stored_channels()
        aliases = self._aliases()
        if alias_changed:
            self._edit_alias(record, alias, aliases)
        channels[number - 1] = (bytes(record), talk if talk is not None else channels[number - 1][1])
        self.data[:] = self._stage_channels(channels, aliases).data

    def alias_indices(self):
        return tuple(self.archive.raw_record(number)[0] & ALIAS_INDEX_MASK
                     for number in range(1, self.count + 1))

    def _edit_alias(self, record, alias, aliases):
        value = alias.ljust(8).encode('ascii')
        index = record[0] & ALIAS_INDEX_MASK
        current = self.alias_indices()
        if index != NO_ALIAS and current.count(index) == 1:
            aliases[index] = value
            return
        if not alias.strip():
            index = NO_ALIAS
        elif value in aliases:
            index = aliases.index(value)
        else:
            index = next((slot for slot in range(len(aliases)) if slot not in current), len(aliases))
            if index == len(aliases):
                aliases.append(value)
            else:
                aliases[index] = value
        record[0] = (record[0] & ~ALIAS_INDEX_MASK) | index

    def _stored_channels(self):
        records = []
        for number in range(1, self.count + 1):
            talk = self.talk_position(number)
            records.append((self.archive.raw_record(number), bytes(self.data[talk:talk + 3])))
        return records

    def _aliases(self):
        return [bytes(self.data[offset:offset + 8])
                for offset in range(self.alias_start, self.talk_start, 8)]

    @staticmethod
    def _compact_aliases(channels, aliases):
        used = {record[0] & ALIAS_INDEX_MASK for record, _ in channels}
        kept = [index for index, alias in enumerate(aliases) if index in used and alias.strip()]
        mapping = {old: new for new, old in enumerate(kept)}
        remapped = []
        for record, talk in channels:
            old = record[0] & ALIAS_INDEX_MASK
            new = (record[0] & ~ALIAS_INDEX_MASK) | mapping.get(old, NO_ALIAS)
            remapped.append((bytes((new,)) + record[1:], talk))
        return remapped, [aliases[index] for index in kept]

    def _stage_channels(self, channels, aliases):
        count = len(channels)
        if not 1 <= count <= MAX_DRAFT_CHANNELS:
            raise ValueError(f'This archive draft supports 1–{MAX_DRAFT_CHANNELS} records.')
        storage = COPYRIGHT_OFFSET - OFF
        alias_budget = (storage - 7 - count * 18) // 8
        if len(aliases) > alias_budget:
            channels, aliases = self._compact_aliases(channels, aliases)
        if len(aliases) > alias_budget:
            raise ValueError('Channel and alias tables exceed the available codeplug space.')
        records, talk = (b''.join(values) for values in zip(*channels))
        header = bytes((0x2f, count))
        alias_header = bytes((0x5e, len(aliases)))
        alias_bytes = b''.join(aliases)
        sections = b''.join((
            header, bytes((-(sum(header) + sum(records)) & 255,)), records,
            alias_header, bytes((-(sum(alias_header) + sum(alias_bytes)) & 255,)), alias_bytes,
            talk, bytes((-sum(talk) & 255,)),
        ))
        raw = bytearray(self.data)
        raw[OFF:COPYRIGHT_OFFSET] = sections.ljust(storage, b'\xff')
        return MobileCodeplug(Archive.load(raw))

    def _insert(self, position, source, *, duplicate):
        self.archive.position(source)
        if type(position) is not int or not 1 <= position <= self.count + 1:
            raise ValueError('Invalid insertion position.')
        channels = self._stored_channels()
        record, talk = channels[source - 1]
        if not duplicate:
            record = bytes(((record[0] & ~ALIAS_INDEX_MASK) | NO_ALIAS,)) + record[1:]
        channels.insert(position - 1, (record, talk))
        candidate = self._stage_channels(channels, self._aliases())
        if not duplicate:
            rx = self.channel(source).rx_hz
            if not in_band(rx):
                rx = self.talk_frequency(source)
            candidate.set_channel(position, rx_hz=rx, tx_hz=None, rx_tone='None', tx_tone='None')
        self.data[:] = candidate.data
        return position

    def insert_channel(self, position, source):
        """Insert a receive-only row using the selected channel's in-band RX."""
        return self._insert(position, source, duplicate=False)

    def duplicate_channel(self, number):
        return self._insert(number + 1, number, duplicate=True)

    def delete_channel(self, number):
        self.archive.position(number)
        channels = self._stored_channels()
        channels.pop(number - 1)
        self.data[:] = self._stage_channels(channels, self._aliases()).data
        return min(number, self.count)

    def move_channel(self, number, destination):
        self.archive.position(number)
        self.archive.position(destination)
        channels = self._stored_channels()
        channels.insert(destination - 1, channels.pop(number - 1))
        self.data[:] = self._stage_channels(channels, self._aliases()).data
        return destination

    def export(self):
        self.validate()
        return self.archive.serialize()


def open_mobile(archive):
    """Dispatch the known profile; other layouts remain with the legacy viewer."""
    if archive.model == MODEL or (archive.native and archive.data[10:16] == HEADER):
        return MobileCodeplug(archive)
    return None
