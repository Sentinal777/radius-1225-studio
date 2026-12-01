import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from m1225 import MOBILE_PROFILES, encode_frequency, open_mobile, preview_uhf_mobile
from m1225_ls import conventional_channel, set_conventional_channel
from radius_core import Archive, compare_archives, channel_crc, crypt_archive, header_crc, OFF
import native_read


def mobile_fixture():
    b=bytearray(700)
    b[:10]=b'TEST123456'
    b[OFF]=0x2f
    b[OFF+1]=2
    b[OFF+3:OFF+33]=bytes(range(1,31))
    b[0x26b:0x280]=b'(C) MOTOROLA INC 1997'
    b[0x286:0x292]=b'M43DGC90J2AA'
    b[18]=header_crc(b)
    b[OFF+2]=channel_crc(b,15)
    return bytes(b)


def ls_fixture():
    profile = MOBILE_PROFILES[1]
    data = bytearray(b'\xff' * 640)
    data[:0xc7] = bytes(0xc7)
    data[:16] = b'TESTLS0001' + bytes.fromhex('0c 01 35 14 16 02')
    data[0x26b:] = b'(C) MOTOROLA INC 1998'
    data[0x55:0x57] = b'\x00\xc7'
    for offset, pointer in ((0x58, 0x2de5), (0x5a, 0x2df3), (0x5e, 0x2e36), (0x62, 0x2e07)):
        data[offset:offset + 2] = pointer.to_bytes(2, 'big')
    data[0x73:0x76] = bytes.fromhex('2f 00 01')
    data[0x77:0x7a] = encode_frequency(451_025_000, receive=True, profile=profile)
    data[0x7a:0x7d] = b'\xff' * 3
    data[0x87], data[0xb6] = 0x55, 0x5e
    data[0x89], data[0xb8] = 1, 2
    data[0x8d] = 5
    for index, start in enumerate(range(0x8e, 0xb6, 8)):
        rx_hz = 462_625_000 + index * 25_000
        data[start + 2:start + 5] = encode_frequency(rx_hz, receive=True, profile=profile)
        data[start + 5:start + 8] = encode_frequency(rx_hz + 5_000_000, profile=profile)
    for start, end, checksum in ((0x3a, 0x65, 0x64), (0x73, 0x87, 0x74), (0x87, 0xb6, 0x88),
                                 (0xb6, 0xc7, 0xb7)):
        data[checksum] = -sum(data[start:end]) & 255
    data[18] = header_crc(data)
    return bytes(data)


class NativeTests(unittest.TestCase):
    def test_raw_backup_comparison(self):
        a=Archive.load(mobile_fixture())
        b=Archive.load(mobile_fixture()[:640])
        self.assertTrue(b.native)
        self.assertFalse(b.can_edit)
        self.assertEqual(b.model,'')
        self.assertEqual(b.stride,15)
        self.assertEqual(compare_archives(a,b),[])
        for operation in (lambda:b.get(1,'VHF'),lambda:b.set(1,'VHF',155000000),b.export):
            with self.assertRaises(ValueError): operation()
        damaged=bytearray(b.raw); damaged[OFF+4]^=1
        with self.assertRaises(ValueError): Archive.load(damaged)
        other=bytearray(b.raw); other[0]=0; other[18]=header_crc(other)
        with self.assertRaises(ValueError): compare_archives(a,Archive.load(other))
    def test_backup_never_overwrites(self):
        with TemporaryDirectory() as d:
            p=Path(d)/'new.bin'
            native_read.save_data(mobile_fixture()[:640],p)
            self.assertEqual(p.read_bytes(),mobile_fixture()[:640])
            with self.assertRaises(FileExistsError): native_read.save_data(b'other',p)
    def test_packet_format(self):
        self.assertEqual(native_read.packet(native_read.START),bytes.fromhex('04 30 30 32 31 30 30 30 30 30 30 3d 3f'))
        self.assertEqual(native_read.decode(native_read.encode(bytes(range(256)))),bytes(range(256)))
        with self.assertRaises(ValueError): native_read.decode(b'zz')

    def test_ls_readonly_layout(self):
        data = ls_fixture()
        with patch('native_read.download_codeplug', return_value=data):
            self.assertEqual(native_read.read_radio(None), data)
        archive = Archive.load(data)
        self.assertEqual(archive.model, 'M44DGC95A2AA')
        self.assertEqual(archive.count, 1)
        self.assertEqual(archive.serialize(), data)
        self.assertIsNone(open_mobile(archive))
        with self.assertRaises(ValueError):
            archive.export()
        rows = preview_uhf_mobile(archive)
        self.assertEqual(rows[0], (1, 451_025_000, None))
        self.assertEqual(rows[-1], (6, 462_725_000, 467_725_000))

    def test_ls_rejects_bad_checksum_and_pointer(self):
        data = bytearray(ls_fixture())
        data[0x93] ^= 1
        with self.assertRaisesRegex(ValueError, 'checksum'):
            Archive.load(data)
        data = bytearray(ls_fixture())
        data[0x5b] ^= 1
        with self.assertRaisesRegex(ValueError, 'layout differs'):
            Archive.load(data)

    def test_ls_encrypted_archive_round_trip(self):
        data = bytearray(ls_fixture())
        data.extend(b'JKAS01M44DGC95A2AA'.ljust(60, b'\x00'))
        data[16] = 51
        data[18] = header_crc(data)
        crypt_archive(data, encrypt=True)
        archive = Archive.load(data)
        self.assertTrue(archive.encrypted)
        self.assertTrue(archive.ls)
        self.assertFalse(archive.can_edit)
        self.assertEqual(archive.serialize(), data)

    def test_ls_conventional_edits_protect_other_sections(self):
        raw = ls_fixture()
        archive = Archive.load(raw)
        set_conventional_channel(archive, 1, rx_hz=453_050_000, tx_hz=453_250_000, rx_tone='D023N',
                                 tx_tone='67.0', bandwidth='Narrow', busy_lockout=True, xpand=False,
                                 scan_reply=True)
        reread = Archive.load(archive.serialize())
        channel = conventional_channel(reread, 1)
        self.assertEqual((channel.rx_hz, channel.tx_hz), (453_050_000, 453_250_000))
        self.assertEqual((channel.rx_tone, channel.tx_tone), ('D023N', '67.0'))
        self.assertEqual(reread.data[0x82:0x84], b'\xc9\x29')
        self.assertEqual(reread.data[:0x74], raw[:0x74])
        self.assertEqual(reread.data[0x87:], raw[0x87:])

if __name__=='__main__': unittest.main()
