# SPDX-License-Identifier: GPL-3.0-only
from contextlib import contextmanager
from dataclasses import replace
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from channel_csv import export_channels, import_channels
from m1225 import (HEADER, MODEL, MOBILE_PROFILES, SCAN_BUTTONS, MobileCodeplug, ScanSettings, decode_frequency, encode_frequency,
                    mobile_profile, rss_frequency_entry, tracking_filter)
from m1225_accessories import (PinSetting, accessory_mode, package_pins, read_pins, store_pins)
from m1225_signalling import DTMF_DEFAULT, PhoneEntry, decode_dtmf
import native_read
import native_write
from programming import prepare_write, program, validated_changes
from radius_core import Archive, OFF, crypt_archive, header_crc


def fixture():
    """Synthetic serial and settings. Divider vectors come from controlled RSS edits."""
    count = 19
    raw = bytearray(b'\xff' * 700)
    raw[:58] = bytes(58)
    raw[:10] = b'TESTCODE01'
    raw[10:16] = HEADER
    raw[18] = header_crc(raw)
    raw[58:OFF] = bytes(OFF - 58)
    raw[0x42], raw[0x46], raw[0x52], raw[0x56] = 4, 8, 1, 0x80
    raw[0x59] = 0xc0
    raw[0x3e] = 0x85
    raw[0x3f], raw[0x41] = 9, 8
    raw[0x47], raw[0x49], raw[0x4d], raw[0x4e], raw[0x4f] = 0x37, 0x50, 0x3e, 0xff, 1
    raw[0x6b] = -sum(raw[58:0x6b]) & 255
    raw[OFF:OFF + 3] = bytes((0x2f, count, 0))
    for index in range(count):
        start = OFF + 3 + 15 * index
        raw[start:start + 15] = bytes.fromhex('40 82 11 d5 89 21 ee 00 00 00 00 80 00 00 00')
        raw[start] += index
    alias = OFF + 3 + 15 * count
    raw[alias:alias + 3] = bytes((0x5e, count, 0))
    for index in range(count):
        start = alias + 3 + 8 * index
        raw[start:start + 8] = f'TEST {index + 1:02d} '.encode('ascii')
    talk = alias + 3 + 8 * count
    for index in range(count):
        start = talk + 3 * index
        raw[start:start + 3] = bytes.fromhex('89 21 ee')
    talk_crc = talk + 3 * count
    raw[talk_crc] = -sum(raw[talk:talk_crc]) & 255
    raw[0x5c:0x5e] = (talk_crc + 1).to_bytes(2, 'big')
    raw[0x67:0x69] = (0x2d80 + alias).to_bytes(2, 'big')
    raw[0x69:0x6b] = (0x2d80 + talk).to_bytes(2, 'big')
    raw[0x6b] = -sum(raw[58:0x6b]) & 255
    raw[alias + 2] = -sum(raw[alias:talk]) & 255
    raw[OFF + 2] = -sum(raw[OFF:alias]) & 255
    raw[0x26b:0x280] = b'(C) MOTOROLA INC 1997'
    raw[0x286:0x292] = MODEL.encode()
    raw[16] = 0x29
    raw[18] = header_crc(raw)
    crypt_archive(raw, encrypt=True)
    return bytes(raw)


class SimulatedPort:
    """Echo and respond at byte level using an expected transaction script."""

    def __init__(self, transactions):
        self.transactions = iter(transactions)
        self.pending = b''
        self.reply = b''
        self.body = b''
        self.sent = []
        self.baudrate = 1200

    def reset_input_buffer(self):
        self.reply = b''

    def write(self, byte):
        if not self.pending:
            self.body, response, self.expected_rate = next(self.transactions)
            self.pending = native_read.packet(self.body)
            self.response = response
        if self.pending[:1] != byte or self.expected_rate != self.baudrate:
            raise AssertionError('Unexpected command or baud rate.')
        self.reply += byte
        self.pending = self.pending[1:]
        if not self.pending:
            self.sent.append(self.body)
            if self.response is not None:
                self.reply += b'\x1c' + native_read.encode(
                    self.response + bytes((-sum(self.response) & 255,)))
        return 1

    def flush(self):
        pass

    def read(self, length):
        chunk, self.reply = self.reply[:length], self.reply[length:]
        if not chunk:
            raise TimeoutError('Missing simulated radio response.')
        return chunk


def read_transaction(address, content, baud):
    size = len(content)
    req = native_read.read_request(address, size)
    return req, bytes((0, 0x38, size + 1, address >> 8, address & 255, 0)) + content, baud


def preparation_commands(before):
    base = native_write.BASE
    return [
        read_transaction(base, before[:10], 1200),
        read_transaction(base + 11, before[11:12], 1200),
        read_transaction(base + 12, before[12:13], 1200),
        read_transaction(base + 13, before[13:14], 1200),
        read_transaction(0x103f, b'\xcb', 1200),
        (native_read.START, native_read.ACK, 1200),
        read_transaction(base + 12, before[12:13], 1200),
        read_transaction(0x103f, b'\xcb', 1200),
        (native_read.SPEED, native_read.ACK, 1200),
    ]


class CodecTests(unittest.TestCase):
    def setUp(self):
        self.document = MobileCodeplug(Archive.load(fixture()))

    def test_roundtrip_archive(self):
        self.assertEqual(self.document.export(), fixture())
        self.document.set_channel(1, alias='UPDATED', rx_hz=155_025_000, tx_hz=None)
        parsed = MobileCodeplug(Archive.load(self.document.export()))
        self.assertEqual(parsed.channel(1), self.document.channel(1))
        self.assertEqual(parsed.archive.raw[640:], fixture()[640:])
        self.assertNotEqual(parsed.archive.raw[10:640], parsed.data[10:640])
        self.assertEqual(parsed.channel(2), self.document.channel(2))

    def test_native_can_export_an_encrypted_rss_archive(self):
        native = MobileCodeplug(Archive.load(bytes(self.document.data[:640])))
        native.set_channel(1, alias='RSS COPY')
        output = native.export_rss()
        parsed = Archive.load(output)
        self.assertEqual(len(output), 700)
        self.assertNotEqual(output[:640], native.export())
        self.assertTrue(parsed.encrypted)
        self.assertEqual(parsed.model, MODEL)
        self.assertEqual(parsed.data[:640], native.data)
        self.assertEqual(parsed.serialize(), output)

    def test_real_divider_vectors(self):
        for hz, receive, talk in (
            (150_000_000, '82 11 d5', '89 21 ee'),
            (150_025_000, '82 19 d5', '89 29 ee'),
            (155_000_000, '80 71 75', '8a 21 ae'),
            (155_025_000, '80 79 75', '8a 29 ae'),
            (160_000_000, '01 11 b6', '88 81 cd'),
            (160_025_000, '81 79 35', '88 89 cd'),
            (158_150_000, '81 c1 55', '88 d1 ed'),
            (158_162_500, '81 c5 55', '88 d5 ed'),
            (158_175_000, '81 c9 55', '88 d9 ed'),
        ):
            with self.subTest(frequency=hz):
                self.assertEqual(encode_frequency(hz, receive=True), bytes.fromhex(receive))
                self.assertEqual(encode_frequency(hz), bytes.fromhex(talk))
                self.assertEqual(decode_frequency(bytes.fromhex(receive), receive=True), hz)
                self.assertEqual(decode_frequency(bytes.fromhex(talk)), hz)

    def test_uhf_divider_matches_rss_and_rejects_out_of_range(self):
        profile = MOBILE_PROFILES[1]
        for rx, tx, receive, transmit in (
            (450_000_000, 450_000_000, '82 71 51', '80 c1 8f'),
            (455_025_000, 460_025_000, '80 d8 f1', '80 28 ef'),
            (462_562_500, 467_562_500, '82 64 91', '81 b4 8f'),
            (451_095_000, 451_395_000, '91 7b 31', '93 1f 8f'),
            (456_345_000, 452_445_000, '93 1e f1', '91 7b 6f'),
        ):
            self.assertEqual(encode_frequency(rx, receive=True, profile=profile), bytes.fromhex(receive))
            self.assertEqual(encode_frequency(tx, profile=profile), bytes.fromhex(transmit))
        with self.assertRaisesRegex(ValueError, '450–470'):
            encode_frequency(440_000_000, receive=True, experimental_rx=True, profile=profile)

    def test_four_channel_profile_matches_bench_and_training_headers(self):
        archive = Archive.load(bytes(Archive.load(fixture()).data[:640]))
        for header in ('110931111600', '110931111601'):
            archive.data[10:16] = bytes.fromhex(header)
            profile = mobile_profile(archive)
            self.assertEqual(profile.model, 'M34DGC90E2AA')
            self.assertEqual(profile.standard_capacity, 4)
        archive.data[15] = 2
        self.assertIsNone(mobile_profile(archive))

    def test_signalling_sections_preserve_phone_aliases_through_layout_edits(self):
        doc = self.document
        doc.set_buttons((10, 0, 8))
        original = bytes(doc.data)
        settings = replace(decode_dtmf(DTMF_DEFAULT), access='12*0#', side_tone=True)
        doc.set_dtmf_systems((settings,))
        doc.set_channel(2, phone_system=1, receiver='Local')
        doc.set_phone_entries((PhoneEntry('0123456789', 'Alias', 2),))
        self.assertEqual(doc.dtmf_systems(), (settings,))
        self.assertEqual(doc.archive.raw_record(2)[14], 0x40)
        self.assertTrue(validated_changes(original, doc.data, allow_accessories=True))
        alias = doc.alias_names()[2]
        doc.delete_channel(3)
        self.assertEqual(doc.alias_names()[2], alias)
        self.assertEqual(doc.phone_entries()[0].alias_slot, 2)
        doc.delete_dtmf_system(1)
        self.assertEqual(doc.channel(2).phone_system, 0)
        self.assertEqual(len(doc.export()), 700)
        self.assertEqual(MobileCodeplug(Archive.load(doc.export())).phone_entries(), doc.phone_entries())

    def test_band_step_alias_and_atomic_change(self):
        original = self.document.export()
        for update in ({'rx_hz': 96_900_000}, {'rx_hz': 149_995_000}, {'tx_hz': 174_005_000},
                       {'rx_hz': 150_000_001}, {'alias': 'TOO LONG!'}, {'alias': 'Н'}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                self.document.set_channel(1, **update)
        self.assertEqual(self.document.export(), original)

    def test_all_integer_grid_values(self):
        for hz in range(150_000_000, 174_000_001, 1250):
            if not any(hz % step == 0 for step in (6250, 5000, 3750, 2500)):
                continue
            for receive in (False, True):
                self.assertEqual(decode_frequency(encode_frequency(hz, receive=receive),
                                                  receive=receive), hz)

    def test_checksum_and_talkaround_validation(self):
        for position in (0x20, 0x46, self.document.alias_start, self.document.talk_start):
            bad = bytearray(self.document.data[:640])
            bad[position] ^= 1
            with self.subTest(position=position), self.assertRaises(ValueError):
                MobileCodeplug(Archive.load(bad))

    def test_csv_atomic_import(self):
        csv = io.StringIO()
        export_channels(self.document.rows(), csv)
        self.assertEqual(import_channels(self.document, io.StringIO(csv.getvalue())), 19)
        self.assertEqual(self.document.export(), fixture())
        with self.assertRaises(ValueError):
            import_channels(self.document, io.StringIO(
                'Location,Name,Frequency,Duplex,Offset\n1,NEW,150.025,off,0\n2,NO,96.9,,0\n'))
        self.assertEqual(self.document.export(), fixture())
        count = import_channels(self.document, io.StringIO(
            'Location,Name,Frequency,Duplex,Offset\n1,NEW,150.025,+,0.025\n2,LISTEN,155.025,off,0\n'))
        self.assertEqual(count, 2)
        self.assertEqual(self.document.channel(1).tx_hz, 150_050_000)
        self.assertIsNone(self.document.channel(2).tx_hz)

    def test_tones_and_csv_preserve_independent_polarity(self):
        self.document.set_channel(1, rx_tone='156.7', tx_tone='D023I')
        record = self.document.archive.raw_record(1)
        self.assertEqual(record[7:11], bytes.fromhex('0c 62 00 13'))
        self.assertEqual(record[12], 0x17)
        self.document.set_channel(2, rx_tone='D162N', tx_tone='167.9')
        record = self.document.archive.raw_record(2)
        self.assertEqual(record[7:11], bytes.fromhex('00 72 03 da'))
        self.assertEqual(record[12], 0x29)
        csv = io.StringIO()
        export_channels(self.document.rows(), csv)
        target = MobileCodeplug(Archive.load(fixture()))
        import_channels(target, io.StringIO(csv.getvalue()))
        self.assertEqual(target.export(), self.document.export())

    def test_analog_filter_flag_survives_tx_frequency_changes(self):
        self.document.set_channel(1, rx_tone='179.9')
        self.assertEqual(self.document.archive.raw_record(1)[11], 0x88)
        self.document.set_channel(1, tx_hz=160_000_000)
        self.assertEqual(self.document.archive.raw_record(1)[11], 0x8b)
        self.document.set_channel(1, rx_tone='None')
        self.assertEqual(self.document.archive.raw_record(1)[11], 0x83)

    def test_structure_repackages_all_three_sections(self):
        original = bytes(self.document.data)
        ids = self.document.alias_indices()
        self.document.set_channel(2, alias='SECOND', rx_hz=160_025_000, tx_hz=160_000_000)
        stored = self.document._stored_channels()
        self.document.move_channel(2, 5)
        self.assertEqual(self.document._stored_channels()[4], stored[1])
        self.assertEqual(self.document.alias_indices()[4], ids[1])
        self.document.delete_channel(3)
        self.assertEqual(self.document.count, 18)
        new = self.document.duplicate_channel(4)
        self.assertEqual(self.document.count, 19)
        self.assertEqual(self.document.channel(new).alias, 'SECOND')
        self.assertEqual(self.document.channel(new).rx_hz, 160_025_000)
        self.assertEqual(self.document.channel(new).tx_hz, 160_000_000)
        self.assertEqual(self.document.alias_indices()[new - 1], self.document.alias_indices()[new - 2])
        extra = self.document.duplicate_channel(new)
        self.assertEqual((self.document.count, self.document.alias_count), (20, 18))
        self.document.delete_channel(extra)
        self.document.delete_channel(new)
        new = self.document.insert_channel(3, 4)
        self.assertEqual(self.document.channel(new).alias, '')
        self.assertEqual(self.document.channel(new).rx_hz, 160_025_000)
        self.assertIsNone(self.document.channel(new).tx_hz)
        self.assertEqual(self.document.data[:0x47], original[:0x47])
        self.assertEqual(self.document.data[0x50:0x5c], original[0x50:0x5c])
        self.assertEqual(self.document.data[0x26b:], original[0x26b:])
        self.assertEqual(MobileCodeplug(Archive.load(self.document.export())).data, self.document.data)
        with self.assertRaisesRegex(ValueError, 'outside verified settings'):
            validated_changes(original, self.document.data, allow_accessories=True)
        self.document.archive.revert()
        self.assertEqual(self.document.count, 19)
        self.assertEqual(self.document.data, original)

    def test_draft_space_depends_on_alias_count(self):
        document = self.document
        document.set_channel(1, alias='')
        document.insert_channel(20, 2)
        self.assertEqual((document.count, document.alias_count), (20, 18))
        self.assertEqual(document.channel(1).alias, '')
        self.assertEqual(document.channel(2).alias, 'TEST 02')
        self.assertEqual(document.channel(20).alias, '')
        with self.assertRaisesRegex(ValueError, 'available codeplug space'):
            document.duplicate_channel(2)
        for number in range(3, 12):
            document.set_channel(number, alias='')
        for _ in range(4):
            document.duplicate_channel(document.count)
        self.assertEqual(document.count, 24)
        self.assertTrue(all(not row.alias for row in document.rows()[-5:]))
        self.assertEqual(MobileCodeplug(Archive.load(document.export())).count, 24)

    def test_alias_binding_follows_packed_index_and_copy_on_write(self):
        document = self.document
        document.set_channel(2, alias='SECOND')
        before = document._aliases()
        document.move_channel(2, 5)
        self.assertEqual(document.channel(5).alias, 'SECOND')
        self.assertEqual(document._aliases(), before)
        document.set_channel(5, alias='RENAMED')
        self.assertEqual(document._aliases()[1], b'RENAMED ')
        document.delete_channel(3)
        duplicate = document.duplicate_channel(4)
        self.assertEqual(document.channel(duplicate).alias, 'RENAMED')
        document.set_channel(duplicate, alias='COPY')
        self.assertEqual(document.channel(4).alias, 'RENAMED')
        self.assertEqual(document.channel(duplicate).alias, 'COPY')

    def test_rss_shift_and_extended_filter_edges(self):
        self.assertEqual(rss_frequency_entry('!$(.(&%'), (149_975_000, True))
        self.assertEqual(rss_frequency_entry('!49.975'), (149_975_000, True))
        self.assertEqual(rss_frequency_entry('!&$.)@%'), (174_025_000, True))
        self.assertEqual(rss_frequency_entry('150.025'), (150_025_000, False))
        for text in ('149.975', '(&.^', '184.001', '!#(.((&'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                rss_frequency_entry(text)
        self.assertEqual(tracking_filter(140_000_000), 0)
        self.assertEqual(tracking_filter(184_000_000), 0)
        self.assertEqual(tracking_filter(183_997_500), 7)
        for hz in (140_000_000, 149_975_000, 174_025_000, 183_997_500, 184_000_000):
            word = encode_frequency(hz, receive=True, experimental_rx=True)
            self.assertEqual(decode_frequency(word, receive=True), hz)
            if hz not in range(150_000_000, 174_000_001):
                with self.assertRaises(ValueError):
                    encode_frequency(hz, experimental_rx=True)

    def test_reordering_requires_exact_ids_and_explicit_bench_mode(self):
        original = bytes(self.document.data)
        self.document.move_channel(2, 9)
        self.assertTrue(validated_changes(original, self.document.data, allow_accessories=True,
                                          allow_reorder=True))
        self.document.delete_channel(9)
        with self.assertRaisesRegex(ValueError, 'Live layout changes'):
            validated_changes(original, self.document.data, allow_accessories=True, allow_reorder=True)

    def test_channel_options_and_scan_are_reconstructed_for_write(self):
        document = self.document
        original = bytes(document.data)
        document.set_channel(1, bandwidth='Narrow', power='Low', busy_lockout=True)
        record = document.archive.raw_record(1)
        self.assertEqual(record[11:14], b'\x00\x80\x08')
        document.set_scan(ScanSettings((2, 7, 19), 7, SCAN_BUTTONS[0]))
        self.assertEqual(document.scan_settings(), ScanSettings((2, 19), 7, SCAN_BUTTONS[0]))
        self.assertEqual(document.data[0x4b:0x50], b'\x04\x00\x02\xff\x07')
        descriptions = validated_changes(original, document.data, allow_accessories=True)
        self.assertTrue(any('Bandwidth' in line for line in descriptions))
        self.assertTrue(any('Scan priority' in line for line in descriptions))
        document.set_scan(ScanSettings((2, 19), None, SCAN_BUTTONS[0]))
        self.assertEqual((document.data[0x47], document.data[0x4f]), (0xff, 0xff))
        self.assertTrue(validated_changes(original, document.data, allow_accessories=True))

    def test_extended_options_are_masked_and_reconstructible(self):
        document = self.document
        original = bytes(document.data)
        document.set_channel(1, display='Alias', xpand=True)
        document.set_general(replace(document.general_settings(), timeout=90, talkaround_csq=False,
                                     rekey_delay=True, standard_mute=True, amber_display=True, handset=True))
        document.set_scan_timing(replace(document.scan_timing(), hang=121, sample=61, talkback=True,
                                         active_tone=True, priority_tone=True))
        document.set_accessory_audio(replace(document.accessory_audio(), delay=151, external_mic=False,
                                             post_limiter=True))
        self.assertTrue(document.talk_enabled)
        self.assertEqual(document.data[0x42], 0x68)
        self.assertEqual(document.data[0x43], 90)
        self.assertEqual(document.data[0x46:0x4a], bytes((0x21, 61, 121, 0x7a)))
        self.assertEqual(document.data[0x53], 151)
        self.assertEqual(document.archive.raw_record(1)[0] & 0xc0, 0x40)
        self.assertEqual(document.archive.raw_record(1)[11], 0xc0)
        self.assertEqual(MobileCodeplug(Archive.load(document.export())).data, document.data)
        planned = validated_changes(original, document.data, allow_accessories=True)
        self.assertTrue(any('X-Pand' in item for item in planned))
        self.assertTrue(any('Accessory power-up delay' in item for item in planned))

    def test_accessory_packages_and_pin_edits_preserve_reserved_bits(self):
        original = bytes(self.document.data)
        self.assertEqual(read_pins(original), package_pins('General I/O'))
        pins = package_pins('Phone Patch')
        store_pins(self.document.data, 'Phone Patch', pins)
        self.assertEqual(accessory_mode(self.document.data), 'Phone Patch')
        self.assertEqual(self.document.data[0x52], 3)
        self.assertEqual(self.document.data[0x56:0x59], b'\x82\x00\x83')
        pins[6] = PinSetting('Input', 'I/O hook', True, True)
        store_pins(self.document.data, 'Phone Patch', pins)
        self.assertEqual(self.document.data[0x52], 0x83)
        self.assertEqual(self.document.data[0x54], 0x62)
        self.assertEqual(read_pins(self.document.data), pins)
        self.assertTrue(validated_changes(original, self.document.data, allow_accessories=True))
        pins[9] = pins[6]
        with self.assertRaisesRegex(ValueError, 'at most once'):
            store_pins(self.document.data, 'Phone Patch', pins)

    def test_live_layout_replays_channel_operations_and_protects_capacity(self):
        document = self.document
        document.set_buttons((10, 0, 8))
        original = bytes(document.data)
        document.insert_channel(20, 1)
        self.assertEqual(document.count, 20)
        layout = (('insert', 20, 1),)
        self.assertEqual(validated_changes(original, document.data, allow_accessories=True, layout=layout),
                         ('Insert receive-only channel at 20.',))
        document.set_channel(20, alias='NEW ROW')
        changes = validated_changes(original, document.data, allow_accessories=True, layout=layout)
        self.assertTrue(any(line.startswith('Channel 20 · Alias') and line.endswith('NEW ROW') for line in changes))
        document.delete_channel(20)
        self.assertEqual(document.data, original)
        document.set_channel(2, alias='')
        original = bytes(document.data)
        layout = (('insert', 20, 1), ('insert', 21, 1))
        for _, position, source in layout:
            document.insert_channel(position, source)
        with self.assertRaisesRegex(ValueError, 'up to 20 channels'):
            validated_changes(original, document.data, allow_accessories=True, layout=layout)

    def test_scan_membership_and_priority_follow_existing_channels(self):
        document = self.document
        document.move_channel(1, 12)
        self.assertEqual(document.scan_settings(), ScanSettings((1, 2, 3, 4, 5), 12, SCAN_BUTTONS[1]))
        document.set_channel(6, alias='')
        document.insert_channel(2, 1)
        self.assertEqual(document.scan_settings(), ScanSettings((1, 3, 4, 5, 6), 13, SCAN_BUTTONS[1]))
        document.delete_channel(13)
        self.assertEqual(document.scan_settings(), ScanSettings((1, 3, 4, 5, 6), None, SCAN_BUTTONS[1]))

    def test_disable_talkaround_then_program_experimental_rx(self):
        document = self.document
        document.set_channel(1, tx_hz=None)
        original = bytes(document.data)
        document.set_buttons((10, 0, 8))
        document.set_channel(1, rx_hz=174_025_000, experimental_rx=True)
        self.assertIsNone(document.talk_frequency(1))
        self.assertEqual(document.data[0x69:0x6b], b'\x00\x00')
        self.assertTrue(all(value == 255 for value in document.data[document.talk_start:0x26b]))
        descriptions = validated_changes(original, document.data, allow_accessories=True, experimental_rx=True)
        self.assertTrue(any('Talkaround disabled' in line for line in descriptions))
        with self.assertRaisesRegex(ValueError, 'standard band'):
            document.set_buttons((9, 0, 8))
        document.set_channel(1, rx_hz=150_000_000)
        document.set_buttons((9, 0, 8))
        self.assertEqual(document.data, original)

    def test_experimental_rx_inhibits_out_of_band_tx_and_talkaround(self):
        self.document.set_channel(1, tx_hz=None)
        baseline = bytes(self.document.data)
        for settings in ({'rx_hz': 149_975_000}, {'rx_hz': 96_900_000, 'experimental_rx': True},
                         {'rx_hz': 149_975_000, 'tx_hz': 150_025_000, 'experimental_rx': True}):
            with self.assertRaises(ValueError):
                self.document.set_channel(1, **settings)
        self.assertEqual(self.document.data, baseline)
        with self.assertRaisesRegex(ValueError, 'existing receive-only'):
            self.document.set_channel(2, rx_hz=174_025_000, tx_hz=None, experimental_rx=True)
        before_talk = self.document.talk_frequency(1)
        self.document.set_channel(1, rx_hz=149_975_000, experimental_rx=True)
        target = bytes(self.document.data)
        self.assertEqual(self.document.talk_frequency(1), before_talk)
        self.assertEqual(self.document.archive.raw_record(1)[4:7], b'\xff' * 3)
        with self.assertRaisesRegex(ValueError, 'bench-mode'):
            validated_changes(baseline, target, allow_accessories=True)
        self.assertEqual(len(validated_changes(baseline, target, allow_accessories=True,
                                               experimental_rx=True)), 2)
        with self.assertRaises(ValueError):
            self.document.set_channel(1, tx_hz=150_025_000, experimental_rx=True)
        self.document.set_channel(1, rx_hz=150_000_000)
        self.assertEqual(self.document.data, baseline)
        self.assertTrue(validated_changes(target, baseline, allow_accessories=True))

    def test_unsupported_layout_and_preserved_fields(self):
        original = bytes(self.document.data[:640])
        altered = bytearray(original)
        altered[0x13] ^= 1
        altered[0x14] = (altered[0x14] - 1) & 255
        with self.assertRaisesRegex(ValueError, 'outside verified'):
            validated_changes(original, altered, allow_accessories=True)
        alternate = bytearray(original)
        alternate[10] ^= 1
        alternate[18] = header_crc(alternate)
        with self.assertRaisesRegex(ValueError, 'identity'):
            MobileCodeplug(Archive.load(alternate))


class ProgrammingTests(unittest.TestCase):
    def setUp(self):
        self.document = MobileCodeplug(Archive.load(fixture()))
        self.before = bytes(self.document.data[:640])
        self.document.set_channel(1, alias='CHECK', rx_hz=155_025_000, tx_hz=None)
        self.target = bytes(self.document.data[:640])
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)

    def simulated_plan(self):
        return prepare_write('SIM', self.before, self.target, self.path, require_current=True)

    def actions(self, responses):
        return patch.multiple('programming.native_write',
                              choose_port=lambda device: device, open_port=self.open_port), patch(
                                  'programming.native_read.read_radio', side_effect=responses)

    @contextmanager
    def open_port(self, device):
        yield getattr(self, 'port', object())

    def test_backup_and_approval_precede_write_then_independent_readback(self):
        writes, reads = self.actions([self.before, self.target])
        with writes, reads as reader, patch('programming.native_write.send_write_session') as send:
            plan = self.simulated_plan()
            self.assertEqual(plan.backup.read_bytes(), self.before)
            calls = []
            def accept(phase, reviewed):
                self.assertEqual(reviewed, plan)
                self.assertEqual(send.call_count, len(calls))
                calls.append(phase)
                return True
            self.assertTrue(program(plan, self.path, accept))
            self.assertEqual(calls, ['write', 'verify'])
            self.assertEqual(reader.call_count, 2)
            commands = send.call_args.args[2]
            self.assertEqual(len(commands), 37)
            self.assertEqual(b''.join(command[6:] for command in commands), self.target[58:])
            self.assertEqual(next(self.path.glob('*post-write*')).read_bytes(), self.target)

    def test_decline_and_failed_readback(self):
        writes, reads = self.actions([self.before, self.before])
        with writes, reads, patch('programming.native_write.send_write_session') as send:
            plan = self.simulated_plan()
            self.assertFalse(program(plan, self.path, lambda phase, plan: False))
            send.assert_not_called()
            with self.assertRaisesRegex(ValueError, 'readback differs'):
                program(plan, self.path, lambda phase, plan: True)
            send.assert_called_once()

    def test_reopened_native_file_is_programmable_without_rss(self):
        path = self.path / 'configuration.bin'
        path.write_bytes(self.target)
        opened = MobileCodeplug(Archive.load(path.read_bytes()))
        self.assertTrue(opened.archive.native)
        self.assertEqual(opened.export(), self.target)
        writes, reads = self.actions([self.before, self.target])
        with writes, reads, patch('programming.native_write.send_write_session'):
            plan = prepare_write('SIM', opened.archive.baseline, opened.data, self.path)
            self.assertTrue(program(plan, self.path, lambda phase, plan: phase == 'write'))
        self.assertEqual(plan.before, self.before)
        self.assertEqual(plan.target, self.target)

    def test_native_session_rejects_stale_data_and_other_radio(self):
        other = bytearray(self.before)
        other[:10] = b'TESTCODE02'
        other[18] = header_crc(other)
        for data, message in ((self.target, 'changed since'), (bytes(other), 'serial number')):
            with self.subTest(message=message):
                writes, reads = self.actions([data])
                with writes, reads, self.assertRaisesRegex(ValueError, message):
                    self.simulated_plan()
        self.assertEqual(len(list(self.path.glob('*pre-write*'))), 2)

    def test_reopened_file_cannot_overwrite_factory_bytes(self):
        changed = bytearray(self.target)
        changed[0x13], changed[0x14] = 1, 255
        writes, reads = self.actions([self.before])
        with writes, reads, self.assertRaisesRegex(ValueError, 'outside verified settings'):
            prepare_write('SIM', changed, changed, self.path)

    def test_byte_replay_and_abort_after_missing_ack(self):
        commands = list(native_write.block_requests(self.target))
        transactions = preparation_commands(self.before)
        transactions.extend((command, native_read.ACK, 9600) for command in commands)
        transactions.append((native_read.END, native_read.ACK, 9600))
        with patch('time.sleep'):
            self.port = SimulatedPort(transactions)
            native_write.send_write_session(self.port, self.before, commands)
            self.assertEqual(len(self.port.sent), 47)
            self.assertEqual(self.port.sent[-1], native_read.END)

            first_bad = preparation_commands(self.before) + [(commands[0], None, 9600)]
            self.port = SimulatedPort(first_bad)
            with self.assertRaises(TimeoutError):
                native_write.send_write_session(self.port, self.before, commands)
            self.assertEqual(self.port.sent[-1], commands[0])
            self.assertEqual(len(self.port.sent), 10)

    def test_simulated_read(self):
        base = native_write.BASE
        transactions = [
            (native_read.START, native_read.ACK, 1200),
            read_transaction(base + 12, self.before[12:13], 1200),
            read_transaction(0x103f, b'\xcb', 1200),
            (native_read.SPEED, native_read.ACK, 1200),
        ]
        for offset in range(0, 640, 48):
            transactions.append(read_transaction(base + offset, self.before[offset:offset + 48], 9600))
        transactions.append((native_read.END, native_read.ACK, 9600))
        self.port = SimulatedPort(transactions)
        with patch('time.sleep'):
            self.assertEqual(native_read.read_radio(self.port), self.before)
        self.assertEqual(self.port.sent[-1], native_read.END)


if __name__ == '__main__':
    unittest.main()
