import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from radius_core import Archive, compare_archives, channel_crc, header_crc, OFF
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

if __name__=='__main__': unittest.main()
