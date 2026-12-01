# SPDX-License-Identifier: GPL-3.0-only
"""Codec for the named-channel M43DGC90J2AA codeplug layout."""

from dataclasses import dataclass
from datetime import date
from secrets import randbelow
from typing import Final

from radius_core import (Archive, MAX_MOBILE_CHANNELS, OFF, SIZE, STEPS, channel_crc, crypt_archive,
                         header_crc, ls_layout, mhz_to_hz)
from m1225_signalling import (DTMF_DEFAULT, DTMF_HEADER, PHONE_DEFAULT, PHONE_SIZE, PHONE_TAG, SYSTEM_SIZE,
                               SYSTEM_TAG, bank_records, decode_dtmf, decode_phone, encode_bank, encode_dtmf,
                               encode_phone)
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
CODEPLUG_BASE = 0x2d80
USED_LENGTH = 0x5c
SYSTEM_POINTER = 0x61
PHONE_POINTER = 0x63
ALIAS_POINTER = 0x67
TALK_POINTER = 0x69
TALK_FLAG_OFFSET = 0x42
TALK_CSQ = 0x04
CAPACITY_FLAG = 0x01
BUTTON_OFFSETS = (0x3f, 0x40, 0x41)
BUTTON_FUNCTIONS = {
    0: 'Unassigned', 4: 'Volume Set', 8: 'LCD Backlight', 9: 'Talkaround',
    10: 'Local/Distance', 12: 'Phone Repertoire', 18: 'High/Low Power', 0x83: 'Monitor/Volume Set',
}
SCAN_MASKS = (0x4d, 0x4c, 0x4b)
SCAN_FLAGS = 0x49
SCAN_BUTTON_CODE = 0x3e
SCAN_SAMPLE = 0x47
SCAN_HANG = 0x48
SCAN_PRIORITY = 0x4f
SCAN_SECONDARY = 0x4e
SCAN_BUTTONS = ('Scan / Nuisance Delete', 'Programmable Scan / Nuisance Delete', 'Unassigned')
MAX_DRAFT_CHANNELS = MAX_MOBILE_CHANNELS
ALIAS_INDEX_MASK = 0x3f
NO_ALIAS = ALIAS_INDEX_MASK
UNSET: Final = object()
RSS_ARCHIVE_MARKER = b'JKAS01'
RSS_MONTHS = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()
UHF_PROFILE_HEADERS = {
    'M44DGC90J2AA': (bytes.fromhex('0c03310e1600'),),
    'M34DGC90E2AA': (bytes.fromhex('110931111600'), bytes.fromhex('110931111601')),
}
UHF_BAND = (450_000_000, 470_000_000)
UHF_FILTER_EDGES = (447_600_000, 451_200_000, 454_800_000, 458_400_000, 462_000_000,
                    465_600_000, 469_200_000, 472_800_000, 476_410_000)


@dataclass(frozen=True)
class MobileProfile:
    model: str
    header: bytes
    band: tuple[int, int]
    uhf: bool = False
    standard_capacity: int = 20


VHF_PROFILE = MobileProfile(MODEL, HEADER, BAND)
MOBILE_PROFILES = (VHF_PROFILE, *(MobileProfile(model, header, UHF_BAND, True,
                                4 if model == 'M34DGC90E2AA' else 20)
                                for model, headers in UHF_PROFILE_HEADERS.items() for header in headers))


def mobile_profile(archive):
    return next((profile for profile in MOBILE_PROFILES if archive.data[10:16] == profile.header
                 and (archive.native or archive.model == profile.model)), None)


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


def decode_frequency(word, *, receive=False, uhf=False):
    if word == RECEIVE_ONLY and not receive:
        return None
    first, second, third = word
    selector = first >> 6
    direction = bool(first & 0x08)
    if selector == 3 or (not uhf and direction == receive):
        raise ValueError('Unsupported synthesizer word.')
    reference = REFERENCES[selector]
    step = STEPS[(first >> 4) & 3]
    n = ((first & 7) << 7) | (second >> 1)
    b = ((second & 1) << 3) | (third >> 5)
    c = third & 31
    prescaler = 12 if uhf else 8 if receive else 4
    quotient = (33 - c) * prescaler + 16 - b - 6
    remainder = n * step
    if not 16 - prescaler <= b <= 15 or remainder >= reference:
        raise ValueError('Invalid synthesizer divider.')
    intermediate = -INTERMEDIATE_HZ if uhf else INTERMEDIATE_HZ
    return quotient * reference + remainder - (intermediate if receive else 0)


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


def encode_frequency(hz, *, receive=False, experimental_rx=False, profile=VHF_PROFILE, reference=None):
    if hz is None and not receive:
        return RECEIVE_ONLY
    if receive and experimental_rx and not profile.uhf:
        check_experimental_rx(hz)
    elif profile.uhf:
        if type(hz) is not int or not profile.band[0] <= hz <= profile.band[1]:
            raise ValueError(f'{profile.model} editing is validated for 450–470 MHz.')
    else:
        check_band(hz)
    intermediate = -INTERMEDIATE_HZ if profile.uhf else INTERMEDIATE_HZ
    oscillator = hz + (intermediate if receive else 0)
    spacing = next((index for index, step in enumerate(STEPS) if oscillator % step == 0), None)
    if spacing is None:
        raise ValueError('Frequency must lie on a 6.25, 5, 3.75 or 2.5 kHz grid.')
    step = STEPS[spacing]
    selector = reference if reference is not None else 2 if profile.uhf else select_reference(oscillator, step)
    quotient, remainder = divmod(oscillator, REFERENCES[selector])
    n = remainder // step
    prescaler = 12 if profile.uhf else 8 if receive else 4
    c, b = divmod(quotient + 5, prescaler)
    c = 33 - c
    b = 15 - b
    word = bytes((
        (selector << 6) | (spacing << 4) | (0 if receive or profile.uhf else 8) | (n >> 7),
        ((n & 127) << 1) | (b >> 3),
        ((b & 7) << 5) | c,
    ))
    if decode_frequency(word, receive=receive, uhf=profile.uhf) != hz:
        raise ValueError('Frequency cannot be represented by the supported synthesizer.')
    return word


def tracking_filter(hz, *, uhf=False):
    if uhf:
        return min(7, max(0, sum(hz >= edge for edge in UHF_FILTER_EDGES) - 1))
    if hz >= EXPERIMENTAL_RX_BAND[1]:
        return 0
    return min(7, max(0, sum(hz >= edge for edge in FILTER_EDGES) - 1))


def receive_spur(hz, *, uhf=False):
    # RSS uses separately rounded adjacent 1.99 MHz reference harmonics.
    harmonic = hz // 1_987_200
    tolerance = 12_500 if uhf else 15_000
    return (harmonic * 0x1e5347 >= hz - tolerance
            or (harmonic + 1) * 0x1e51b9 <= hz + tolerance)


@dataclass(frozen=True)
class Channel:
    number: int
    alias: str
    rx_hz: int
    tx_hz: int | None
    rx_tone: str
    tx_tone: str
    bandwidth: str
    power: str
    busy_lockout: bool
    xpand: bool
    display: str
    receiver: str
    phone_system: int
    band: tuple[int, int]

    @property
    def experimental_rx(self):
        return not self.band[0] <= self.rx_hz <= self.band[1]


@dataclass(frozen=True)
class ScanSettings:
    members: tuple[int, ...]
    priority: int | None
    button: str
    dual: bool = False


@dataclass(frozen=True)
class ScanTiming:
    hang: int
    sample: int | None
    talkback: bool
    active_tone: bool
    priority_tone: bool


@dataclass(frozen=True)
class GeneralSettings:
    timeout: int
    rekey_delay: bool
    standard_mute: bool
    talkaround_csq: bool
    amber_display: bool
    handset: bool


@dataclass(frozen=True)
class AccessoryAudio:
    delay: int
    external_mic: bool
    post_limiter: bool


class MobileCodeplug:
    def __init__(self, archive):
        self.archive = archive
        self.data = archive.data
        self.profile = mobile_profile(archive)
        if not 1 <= self.count <= MAX_DRAFT_CHANNELS or archive.stride != 15 or archive.ambiguous:
            raise ValueError('Unsupported named-channel record layout.')
        if ((not archive.native and len(archive.raw) != 700) or self.profile is None or self.data[OFF] != 0x2f):
            raise ValueError('Unsupported M1225 codeplug identity.')
        self.validate()

    @property
    def count(self):
        return self.archive.count

    @property
    def channel_end(self):
        return OFF + 3 + 15 * self.count

    @property
    def alias_header(self):
        return self._pointer(ALIAS_POINTER) or self._pointer(TALK_POINTER) or int.from_bytes(
            self.data[USED_LENGTH:USED_LENGTH + 2], 'big')

    def _pointer(self, offset):
        address = int.from_bytes(self.data[offset:offset + 2], 'big')
        return address - CODEPLUG_BASE if address else 0

    def section_bytes(self):
        pointers = tuple(self._pointer(offset) for offset in (SYSTEM_POINTER, PHONE_POINTER))
        starts = tuple(address for address in pointers if address) + (self.alias_header,)
        if starts[0] != self.channel_end or any(left >= right for left, right in zip(starts, starts[1:])):
            raise ValueError('Unrecognized signalling, phone or alias pointers.')
        ends = dict(zip(starts, starts[1:]))
        sections = []
        for address, tag in zip(pointers, (0x5a, 0x40)):
            block = bytes(self.data[address:ends[address]]) if address else b''
            if address and (len(block) < 4 or block[0] != tag or not block[1] or sum(block) & 255):
                raise ValueError('A signalling or phone table checksum failed.')
            sections.append(block)
        return tuple(sections)

    @property
    def alias_start(self):
        return self.alias_header + (3 if self._pointer(ALIAS_POINTER) else 0)

    @property
    def alias_count(self):
        return self.data[self.alias_header + 1] if self._pointer(ALIAS_POINTER) else 0

    @property
    def talk_start(self):
        return self.alias_start + 8 * self.alias_count

    @property
    def talk_checksum(self):
        return self.talk_start + 3 * self.count

    @property
    def talk_enabled(self):
        return self.data[TALK_POINTER:TALK_POINTER + 2] != b'\x00\x00'

    @property
    def draft_capacity(self):
        return 4 if self.profile.standard_capacity == 4 else MAX_DRAFT_CHANNELS

    @property
    def capacity(self):
        if self.profile.standard_capacity == 4:
            return 4
        return MAX_DRAFT_CHANNELS if self.data[TALK_FLAG_OFFSET] & CAPACITY_FLAG else self.profile.standard_capacity

    @property
    def used_length(self):
        return self.talk_checksum + 1 if self.talk_enabled else self.talk_start

    def validate(self):
        data = self.data
        alias = self.alias_header
        aliases_present = bool(self._pointer(ALIAS_POINTER))
        if (not self.channel_end <= alias <= COPYRIGHT_OFFSET - (3 if aliases_present else 0)
                or self._pointer(0x65) or (not aliases_present and not self.profile.uhf)):
            raise ValueError('Unrecognized supplemental codeplug layout.')
        self.section_bytes()
        expected_pointers = (
            (USED_LENGTH, self.used_length),
            (ALIAS_POINTER, CODEPLUG_BASE + alias if aliases_present else 0),
            (TALK_POINTER, CODEPLUG_BASE + self.talk_start if self.talk_enabled else 0),
        )
        if ((aliases_present and data[alias] != 0x5e) or self.alias_count >= NO_ALIAS
                or self.talk_enabled != (9 in self.button_codes())
                or self.used_length > COPYRIGHT_OFFSET
                or any(int.from_bytes(data[offset:offset + 2], 'big') != value
                       for offset, value in expected_pointers)
                or any(value != 0xff for value in data[self.used_length:COPYRIGHT_OFFSET])):
            raise ValueError('Unrecognized alias or talkaround layout.')
        if not all(32 <= value <= 126 for value in data[self.alias_start:self.talk_start]):
            raise ValueError('Alias table contains unsupported characters.')
        if (data[18] != header_crc(data) or data[OFF + 2] != channel_crc(data, 15)
                or sum(data[0x13:0x3a]) & 255 or sum(data[0x3a:0x6c]) & 255
                or sum(data[alias:self.talk_start]) & 255
                or sum(data[self.talk_start:self.used_length]) & 255):
            raise ValueError('A codeplug checksum failed.')
        for row in self.rows():
            talk = self.talk_frequency(row.number)
            if row.experimental_rx:
                if self.profile.uhf:
                    raise ValueError('This UHF archive exceeds the verified 450–470 MHz edit range.')
                check_experimental_rx(row.rx_hz)
                if row.tx_hz is not None or row.phone_system or (self.talk_enabled and not in_band(talk)):
                    raise ValueError(f'Experimental channel {row.number} requires disabled TX and safe talkaround.')
            else:
                if row.tx_hz is not None and not self.profile.band[0] <= row.tx_hz <= self.profile.band[1]:
                    raise ValueError('TX is outside the validated model band.')
                if self.talk_enabled and talk != row.rx_hz:
                    raise ValueError(f'Talkaround frequency disagrees with channel {row.number} RX.')

    def alias_position(self, number):
        index = self.archive.raw_record(number)[0] & ALIAS_INDEX_MASK
        if index == NO_ALIAS or not self._pointer(ALIAS_POINTER):
            return None
        if index >= self.alias_count:
            raise ValueError(f'Channel {number} references a missing alias.')
        return self.alias_start + 8 * index

    def talk_position(self, number):
        self.archive.position(number)
        return self.talk_start + 3 * (number - 1)

    def talk_frequency(self, number):
        offset = self.talk_position(number)
        return decode_frequency(self.data[offset:offset + 3], uhf=self.profile.uhf) if self.talk_enabled else None

    def channel(self, number):
        record = self.archive.raw_record(number)
        offset = self.alias_position(number)
        alias = bytes(self.data[offset:offset + 8]).decode('ascii').rstrip() if offset is not None else ''
        return Channel(number, alias,
                       decode_frequency(record[1:4], receive=True, uhf=self.profile.uhf),
                       decode_frequency(record[4:7], uhf=self.profile.uhf),
                       decode_tone(record, receive=True), decode_tone(record, receive=False),
                       'Narrow' if record[13] & 0x08 else 'Wide',
                       'High' if record[11] & 0x80 else 'Low', bool(record[12] & 0x80),
                       bool(record[11] & 0x40), {0: 'Default', 0x40: 'Alias'}.get(record[0] & 0xc0, 'Unsupported'),
                       'Local' if record[11] & 0x10 else 'Distance', record[14] >> 6, self.profile.band)

    def rows(self):
        return [self.channel(number) for number in range(1, self.count + 1)]

    def system_records(self):
        return bank_records(self.section_bytes()[0], SYSTEM_SIZE)

    def dtmf_systems(self):
        records = self.system_records()
        if any(record[0] != DTMF_HEADER for record in records):
            raise ValueError('DTMF editing currently requires a codeplug containing only DTMF/Phone systems.')
        return tuple(decode_dtmf(record) for record in records)

    def set_dtmf_systems(self, systems):
        self.dtmf_systems()
        if len(systems) > 3:
            raise ValueError('This profile supports up to three assignable DTMF/Phone systems.')
        records = self.system_records()
        signalling = encode_bank(SYSTEM_TAG, tuple(
            encode_dtmf(settings, records[index] if index < len(records) else DTMF_DEFAULT)
            for index, settings in enumerate(systems)))
        self.data[:] = self._stage_channels(self._stored_channels(), self._aliases(),
                                            auxiliary=(signalling, self.section_bytes()[1])).data

    def delete_dtmf_system(self, number):
        self.dtmf_systems()
        records = self.system_records()
        if not 1 <= number <= len(records):
            raise ValueError('Select a DTMF/Phone system.')
        candidate = MobileCodeplug(Archive.load(self.export()))
        for channel in candidate.rows():
            if channel.phone_system >= number:
                assignment = 0 if channel.phone_system == number else channel.phone_system - 1
                candidate.set_channel(channel.number, phone_system=assignment)
        signalling = encode_bank(SYSTEM_TAG, records[:number - 1] + records[number:])
        self.data[:] = candidate._stage_channels(candidate._stored_channels(), candidate._aliases(),
                                                auxiliary=(signalling, candidate.section_bytes()[1])).data

    def phone_entries(self):
        return tuple(decode_phone(record, self.alias_count)
                     for record in bank_records(self.section_bytes()[1], PHONE_SIZE))

    def set_phone_entries(self, entries):
        if len(entries) > 9:
            raise ValueError('The phone repertoire supports up to nine entries.')
        records = bank_records(self.section_bytes()[1], PHONE_SIZE)
        phones = encode_bank(PHONE_TAG, tuple(encode_phone(entry, self.alias_count,
                                    records[index] if index < len(records) else PHONE_DEFAULT)
                             for index, entry in enumerate(entries)))
        self.data[:] = self._stage_channels(self._stored_channels(), self._aliases(),
                                            auxiliary=(self.section_bytes()[0], phones)).data

    def scan_settings(self):
        data = self.data
        flags = data[SCAN_FLAGS]
        priority_mode = flags & 0xc0
        priority = data[SCAN_PRIORITY] if priority_mode else None
        if (priority_mode == 0xc0 or data[SCAN_SECONDARY] != 0xff
                or (priority is not None and not 1 <= priority <= self.count)):
            raise ValueError('This archive uses an unsupported scan priority configuration.')
        if data[SCAN_BUTTON_CODE] not in (0, 0x85):
            raise ValueError('This archive uses an unsupported Scan button assignment.')
        members = tuple(number for number in range(1, self.count + 1)
                        if data[SCAN_MASKS[(number - 1) // 8]] & (1 << ((number - 1) % 8)))
        button = SCAN_BUTTONS[bool(flags & 0x10)] if data[SCAN_BUTTON_CODE] else SCAN_BUTTONS[2]
        return ScanSettings(members, priority, button, priority_mode == 0x80)

    def _store_scan(self, data, settings, count):
        prior = self.scan_settings()
        if (settings.button not in SCAN_BUTTONS
                or any(type(number) is not int or not 1 <= number <= count for number in settings.members)
                or (settings.dual and settings.priority is None)
                or (settings.priority is not None and
                    (type(settings.priority) is not int or not 1 <= settings.priority <= count))):
            raise ValueError('Select programmed channels and a supported Scan button function.')
        for index in range(max(self.count, count)):
            offset = SCAN_MASKS[index // 8]
            mask = 1 << (index % 8)
            active = index + 1 in settings.members and index + 1 != settings.priority
            data[offset] = (data[offset] & ~mask) | (mask if active else 0)
        if settings.priority != prior.priority:
            data[SCAN_PRIORITY] = 0xff if settings.priority is None else settings.priority
            if settings.priority is None:
                data[SCAN_SAMPLE] = 0xff
            elif prior.priority is None:
                data[SCAN_SAMPLE] = 0x37
        priority_flag = 0x80 if settings.dual else (0x40 if settings.priority is not None else 0)
        button_flag = 0x10 if settings.button == SCAN_BUTTONS[1] else 0
        data[SCAN_FLAGS] = (data[SCAN_FLAGS] & ~0xd0) | priority_flag | button_flag
        data[SCAN_BUTTON_CODE] = 0 if settings.button == SCAN_BUTTONS[2] else 0x85

    def set_scan(self, settings):
        if settings != self.scan_settings():
            draft = bytearray(self.data)
            self._store_scan(draft, settings, self.count)
            draft[0x6b] = -sum(draft[0x3a:0x6b]) & 255
            self.data[:] = draft

    def scan_timing(self):
        data = self.data
        flags = data[SCAN_FLAGS]
        sample = data[SCAN_SAMPLE]
        return ScanTiming(data[SCAN_HANG], None if sample == 0xff else sample,
                          bool(flags & 0x20), bool(flags & 0x02), bool(flags & 0x08))

    def set_scan_timing(self, timing):
        prior = self.scan_timing()
        if timing == prior:
            return
        if timing.hang != prior.hang and not 6 <= timing.hang <= 254:
            raise ValueError('Scan hang time must be within 0.100–4.191 seconds.')
        if timing.sample != prior.sample:
            if not self.scan_settings().priority or timing.sample is None or not 36 <= timing.sample <= 254:
                raise ValueError('Priority sample time requires a priority channel and 0.600–4.191 seconds.')
        flags = (0x20 * timing.talkback) | (0x02 * timing.active_tone) | (0x08 * timing.priority_tone)
        self.data[SCAN_FLAGS] = (self.data[SCAN_FLAGS] & ~0x2a) | flags
        self.data[SCAN_HANG] = timing.hang
        self.data[SCAN_SAMPLE] = 0xff if timing.sample is None else timing.sample
        self.data[0x6b] = -sum(self.data[0x3a:0x6b]) & 255

    def general_settings(self):
        flags = self.data[TALK_FLAG_OFFSET]
        return GeneralSettings(self.data[0x43], bool(flags & 0x40), bool(flags & 0x20),
                               bool(flags & TALK_CSQ), bool(flags & 0x08), bool(self.data[0x46] & 0x20))

    def set_general(self, settings):
        if not 0 <= settings.timeout <= 255:
            raise ValueError('Time-out timer accepts 0–255 seconds. Zero disables the timer.')
        if settings.talkaround_csq and not self.talk_enabled:
            raise ValueError('Assign Talkaround to a button before enabling Talkaround carrier squelch.')
        flags = ((0x40 * settings.rekey_delay) | (0x20 * settings.standard_mute)
                 | (TALK_CSQ * settings.talkaround_csq) | (0x08 * settings.amber_display))
        self.data[TALK_FLAG_OFFSET] = (self.data[TALK_FLAG_OFFSET] & ~0x6c) | flags
        self.data[0x43] = settings.timeout
        self.data[0x46] = (self.data[0x46] & ~0x20) | (0x20 * settings.handset)
        self.data[0x6b] = -sum(self.data[0x3a:0x6b]) & 255

    def accessory_audio(self):
        flags = self.data[0x46]
        return AccessoryAudio(self.data[0x53], bool(flags & 0x08), bool(flags & 0x01))

    def set_accessory_audio(self, settings):
        if settings.delay != self.data[0x53] and not 12 <= settings.delay <= 254:
            raise ValueError('Accessory power-up delay must be within 0.200–4.200 seconds.')
        flags = (0x08 * settings.external_mic) | settings.post_limiter
        self.data[0x46] = (self.data[0x46] & ~0x09) | flags
        self.data[0x53] = settings.delay
        self.data[0x6b] = -sum(self.data[0x3a:0x6b]) & 255

    def button_codes(self):
        return tuple(self.data[offset] for offset in BUTTON_OFFSETS)

    def set_buttons(self, codes):
        prior = self.button_codes()
        if codes == prior:
            return
        if len(codes) != len(prior) or any(code != old and code not in BUTTON_FUNCTIONS
                                          for old, code in zip(prior, codes)):
            raise ValueError('Select supported A, B and C button functions.')
        assigned = tuple(code for code in codes if code)
        if len(set(assigned)) != len(assigned):
            raise ValueError('Assign each button function at most once.')
        with_talk = 9 in codes
        channels = self._stored_channels()
        if with_talk and not self.talk_enabled:
            if any(row.experimental_rx for row in self.rows()):
                raise ValueError('Return experimental frequencies to the standard band before enabling Talkaround.')
            channels = [(record, encode_frequency(row.rx_hz, profile=self.profile)) for (record, _), row
                        in zip(channels, self.rows())]
        candidate = self._stage_channels(channels, self._aliases(), button_codes=codes)
        self.data[:] = candidate.data

    def set_channel(self, number, *, alias=UNSET, rx_hz=UNSET, tx_hz=UNSET,
                    rx_tone=UNSET, tx_tone=UNSET, bandwidth=UNSET, power=UNSET,
                    busy_lockout=UNSET, xpand=UNSET, display=UNSET, receiver=UNSET, phone_system=UNSET,
                    experimental_rx=False):
        original = self.channel(number)
        record = bytearray(self.archive.raw_record(number))
        if alias is not UNSET:
            if (not isinstance(alias, str) or len(alias) > 8
                    or any(not 32 <= ord(char) <= 126 for char in alias)):
                raise ValueError('Aliases accept up to eight printable ASCII characters.')
        talk = None
        updated_rx = original.rx_hz if rx_hz is UNSET else rx_hz
        updated_tx = original.tx_hz if tx_hz is UNSET else tx_hz
        extended = type(updated_rx) is not int or not self.profile.band[0] <= updated_rx <= self.profile.band[1]
        if extended:
            if self.profile.uhf:
                raise ValueError('This UHF profile is verified for 450–470 MHz editing.')
            if original.tx_hz is not None or updated_tx is not None:
                raise ValueError('Use an existing receive-only channel for an experimental frequency.')
            if updated_rx != original.rx_hz and not experimental_rx:
                raise ValueError('Enable Experimental RX before entering an out-of-band frequency.')
        if updated_rx != original.rx_hz:
            record[1:4] = encode_frequency(updated_rx, receive=True, experimental_rx=extended, profile=self.profile)
            if self.talk_enabled and not extended:
                talk = encode_frequency(updated_rx, profile=self.profile)
            record[12] = (record[12] & ~0x40) | (0x40 if receive_spur(updated_rx, uhf=self.profile.uhf) else 0)
            if not extended and not self.profile.uhf:
                record[13] = (record[13] & 0xf8) | tracking_filter(updated_rx)
        if tx_hz is not UNSET and tx_hz != original.tx_hz:
            record[4:7] = encode_frequency(tx_hz, profile=self.profile)
            filt = tracking_filter(tx_hz, uhf=self.profile.uhf) if tx_hz is not None else 0
            record[11] = (record[11] & 0xf8) | filt
        if rx_tone is not UNSET and rx_tone != original.rx_tone:
            set_tone(record, rx_tone, receive=True)
        if tx_tone is not UNSET and tx_tone != original.tx_tone:
            set_tone(record, tx_tone, receive=False)
        if bandwidth is not UNSET:
            if bandwidth not in ('Wide', 'Narrow'):
                raise ValueError('Select wide or narrow channel spacing.')
            record[13] = (record[13] & ~0x08) | (0x08 if bandwidth == 'Narrow' else 0)
        if power is not UNSET:
            if power not in ('High', 'Low'):
                raise ValueError('Select high or low power.')
            record[11] = (record[11] & ~0x80) | (0x80 if power == 'High' else 0)
        if busy_lockout is not UNSET:
            if type(busy_lockout) is not bool:
                raise ValueError('Busy channel lockout must be on or off.')
            record[12] = (record[12] & ~0x80) | (0x80 if busy_lockout else 0)
        if xpand is not UNSET:
            if type(xpand) is not bool:
                raise ValueError('X-Pand must be on or off.')
            record[11] = (record[11] & ~0x40) | (0x40 if xpand else 0)
        if display is not UNSET and display != original.display:
            if display not in ('Default', 'Alias'):
                raise ValueError('Select Default or Alias display.')
            record[0] = (record[0] & ~0xc0) | (0x40 if display == 'Alias' else 0)
        if receiver is not UNSET:
            if receiver not in ('Local', 'Distance'):
                raise ValueError('Select Local or Distance reception.')
            record[11] = (record[11] & ~0x10) | (0x10 if receiver == 'Local' else 0)
        if phone_system is UNSET and updated_tx is None and original.tx_hz is not None:
            phone_system = 0
        if phone_system is not UNSET and phone_system != original.phone_system:
            if (type(phone_system) is not int or not 0 <= phone_system <= 3
                    or phone_system and (updated_tx is None or phone_system > len(self.dtmf_systems()))):
                raise ValueError('A phone system requires a configured DTMF system and a transmit frequency.')
            record[14] = (record[14] & 0x3f) | (phone_system << 6)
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
        has_phones = bool(self._pointer(PHONE_POINTER))
        if index < len(aliases) and current.count(index) == 1 and not has_phones:
            aliases[index] = value
            return
        if not alias.strip():
            index = NO_ALIAS
        elif value in aliases:
            index = aliases.index(value)
        else:
            index = (len(aliases) if has_phones else
                     next((slot for slot in range(len(aliases)) if slot not in current), len(aliases)))
            if index == len(aliases):
                aliases.append(value)
            else:
                aliases[index] = value
        record[0] = (record[0] & ~ALIAS_INDEX_MASK) | index

    def _stored_channels(self):
        records = []
        for number in range(1, self.count + 1):
            talk = self.talk_position(number)
            word = bytes(self.data[talk:talk + 3]) if self.talk_enabled else b''
            records.append((self.archive.raw_record(number), word))
        return records

    def _aliases(self):
        return [bytes(self.data[offset:offset + 8])
                for offset in range(self.alias_start, self.talk_start, 8)]

    def alias_names(self):
        return tuple(value.decode('ascii').rstrip() for value in self._aliases())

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

    def _stage_channels(self, channels, aliases, *, button_codes=None, order=None, auxiliary=None):
        count = len(channels)
        if not 1 <= count <= self.draft_capacity:
            raise ValueError(f'This archive draft supports 1–{self.draft_capacity} records.')
        storage = COPYRIGHT_OFFSET - OFF
        with_talk = self.talk_enabled if button_codes is None else 9 in button_codes
        auxiliary = self.section_bytes() if auxiliary is None else auxiliary
        signalling, phones = auxiliary
        with_aliases = bool(aliases or self._pointer(ALIAS_POINTER))
        required = (3 + 15 * count + (3 if with_aliases else 0) + (3 * count + 1 if with_talk else 0)
                    + len(signalling) + len(phones))
        alias_budget = (storage - required) // 8
        if len(aliases) > alias_budget and not phones:
            channels, aliases = self._compact_aliases(channels, aliases)
        if len(aliases) > alias_budget:
            raise ValueError('Channel and alias tables exceed the available codeplug space.')
        records, talk = (b''.join(values) for values in zip(*channels))
        header = bytes((0x2f, count))
        alias_header = bytes((0x5e, len(aliases)))
        alias_bytes = b''.join(aliases)
        sections = b''.join((
            header, bytes((-(sum(header) + sum(records)) & 255,)), records,
            signalling, phones,
            alias_header + bytes((-(sum(alias_header) + sum(alias_bytes)) & 255,)) + alias_bytes
            if with_aliases else b'',
            talk + bytes((-sum(talk) & 255,)) if with_talk else b'',
        ))
        raw = bytearray(self.data)
        if button_codes is not None:
            for offset, code in zip(BUTTON_OFFSETS, button_codes):
                raw[offset] = code
        raw[OFF:COPYRIGHT_OFFSET] = sections.ljust(storage, b'\xff')
        system_offset = OFF + 3 + len(records)
        phone_offset = system_offset + len(signalling)
        alias_offset = phone_offset + len(phones)
        talk_offset = alias_offset + (3 if with_aliases else 0) + len(alias_bytes)
        if self.talk_enabled != with_talk:
            raw[TALK_FLAG_OFFSET] = (raw[TALK_FLAG_OFFSET] & ~TALK_CSQ) | (TALK_CSQ if with_talk else 0)
        if count > self.capacity:
            raw[TALK_FLAG_OFFSET] |= CAPACITY_FLAG
        for offset, value in ((USED_LENGTH, OFF + len(sections)),
                              (SYSTEM_POINTER, CODEPLUG_BASE + system_offset if signalling else 0),
                              (PHONE_POINTER, CODEPLUG_BASE + phone_offset if phones else 0),
                              (ALIAS_POINTER, CODEPLUG_BASE + alias_offset if with_aliases else 0),
                              (TALK_POINTER, CODEPLUG_BASE + talk_offset if with_talk else 0)):
            raw[offset:offset + 2] = value.to_bytes(2, 'big')
        if order is not None:
            settings = self.scan_settings()
            positions = {original: number for number, original in enumerate(order, 1)}
            priority = positions.get(settings.priority)
            self._store_scan(raw, ScanSettings(tuple(positions[number] for number in settings.members
                                                    if number in positions),
                                               priority, settings.button, settings.dual and priority is not None), count)
        raw[0x6b] = -sum(raw[0x3a:0x6b]) & 255
        return MobileCodeplug(Archive.load(raw))

    def _insert(self, position, source, *, duplicate):
        self.archive.position(source)
        if type(position) is not int or not 1 <= position <= self.count + 1:
            raise ValueError('Invalid insertion position.')
        channels = self._stored_channels()
        record, talk = channels[source - 1]
        if not duplicate:
            record = bytes(((record[0] & ~ALIAS_INDEX_MASK) | NO_ALIAS,)) + record[1:14] + b'\x00'
        channels.insert(position - 1, (record, talk))
        order = list(range(1, self.count + 1))
        order.insert(position - 1, None)
        candidate = self._stage_channels(channels, self._aliases(), order=order)
        if not duplicate:
            channel = self.channel(source)
            rx = (self.talk_frequency(source) or self.profile.band[0]
                  if channel.experimental_rx else channel.rx_hz)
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
        aliases = self._aliases()
        removed, _ = channels.pop(number - 1)
        slot = removed[0] & ALIAS_INDEX_MASK
        if (slot < len(aliases) and not self._pointer(PHONE_POINTER)
                and all(record[0] & ALIAS_INDEX_MASK != slot for record, _ in channels)):
            aliases.pop(slot)
            for position, (record, talk) in enumerate(channels):
                index = record[0] & ALIAS_INDEX_MASK
                if slot < index < NO_ALIAS:
                    channels[position] = (bytes((record[0] - 1,)) + record[1:], talk)
        order = [position for position in range(1, self.count + 1) if position != number]
        self.data[:] = self._stage_channels(channels, aliases, order=order).data
        return min(number, self.count)

    def move_channel(self, number, destination):
        self.archive.position(number)
        self.archive.position(destination)
        channels = self._stored_channels()
        channels.insert(destination - 1, channels.pop(number - 1))
        order = list(range(1, self.count + 1))
        order.insert(destination - 1, order.pop(number - 1))
        self.data[:] = self._stage_channels(channels, self._aliases(), order=order).data
        return destination

    def export(self):
        self.validate()
        return self.archive.serialize()

    def export_rss(self):
        if self.archive.encrypted:
            return self.export()
        self.validate()
        return build_rss_archive(self.data, self.profile.model)


def build_rss_archive(data, model):
    today = date.today()
    stamp = f'{RSS_MONTHS[today.month - 1]} {today.day:02d} {today.year:04d}'
    metadata = RSS_ARCHIVE_MARKER + model.encode('ascii') + stamp.encode('ascii')
    metadata += b'Radius 1225 Studio'
    result = bytearray(data[:SIZE] + metadata.ljust(60, b'\x00'))
    result[16] = randbelow(255) + 1
    result[18] = header_crc(result)
    crypt_archive(result, encrypt=True)
    return bytes(result)


def open_mobile(archive):
    """Dispatch the known profile; other layouts remain with the legacy viewer."""
    if any(archive.model == profile.model or (archive.native and archive.data[10:16] == profile.header)
           for profile in MOBILE_PROFILES):
        return MobileCodeplug(archive)
    return None


def preview_uhf_mobile(archive):
    if archive.ls:
        layout = ls_layout(archive.data)
        records = [archive.raw_record(number) for number in range(1, layout.count + 1)]
        records.extend(archive.data[start + 1:start + 8] for start in range(layout.pairs_start, layout.pairs_end, 8))
        rows = []
        for number, record in enumerate(records, 1):
            rx_hz = decode_frequency(record[1:4], receive=True, uhf=True)
            tx_hz = decode_frequency(record[4:7], uhf=True)
            if not 450_000_000 <= rx_hz <= 474_000_000 or (tx_hz is not None and
                    not 450_000_000 <= tx_hz <= 474_000_000):
                raise ValueError('M1225 LS frequency is outside the documented band.')
            rows.append((number, rx_hz, tx_hz))
        return tuple(rows)
    if archive.stride != 15 or archive.data[10:16] not in UHF_PROFILE_HEADERS.get(archive.model, ()):
        return ()
    rows = []
    for number in range(1, archive.count + 1):
        record = archive.raw_record(number)
        receive = decode_frequency(record[1:4], receive=True, uhf=True)
        transmit = decode_frequency(record[4:7], uhf=True)
        if not 400_000_000 <= receive <= 520_000_000 or (transmit is not None and
                not 400_000_000 <= transmit <= 520_000_000):
            raise ValueError('UHF frequency decode is outside the known inspection range.')
        rows.append((number, receive, transmit))
    return tuple(rows)
