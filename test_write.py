from datetime import datetime as DateTime
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from radius_core import header_crc, channel_crc
from native_write import *
from test_native import mobile_fixture


def sample():
    b=bytearray(mobile_fixture()[:640]);b[0xa:0x10]=bytes.fromhex('0c0231111502')
    b[0x6d]=19; b[0x6e]=channel_crc(b,15);b[18]=header_crc(b)
    b[0x46]=8;b[0x52]=1;b[0x56]=128;b[0x6b]=(-sum(b[0x3a:0x6b]))&255
    return bytes(b)

class WriterTests(unittest.TestCase):
    def test_backups_saved_at_the_same_timestamp_are_distinct(self):
        with TemporaryDirectory() as directory, patch('native_write.datetime') as clock:
            clock.datetime.now.return_value = DateTime(2026, 12, 1, 18, 0)
            original = save_unique(Path(directory), 'pre-write', b'original')
            retry = save_unique(Path(directory), 'pre-write', b'retry')
            self.assertNotEqual(original, retry)
            self.assertEqual(original.read_bytes(), b'original')
            self.assertEqual(retry.read_bytes(), b'retry')

    def test_change_mask(self):
        a=sample();b=make_target(a,a,'pl','keep')
        self.assertEqual({i for i,(x,y) in enumerate(zip(a,b)) if x!=y},{0x52,0x56,0x6b})
        self.assertEqual(make_target(b,a,'null','keep'),a)
        c=make_target(b,a,'csq','keep');self.assertEqual({i for i,(x,y) in enumerate(zip(b,c)) if x!=y},{0x56,0x6b})
        self.assertEqual(make_target(a,a,'keep','flat')[0x46],10)
    def test_blocks(self):
        a=sample();b=make_target(a,a,'pl','keep');req=list(write_requests(a,b))
        self.assertEqual(len(req),37);self.assertEqual(b''.join(r[6:] for r in req),b[58:]);self.assertEqual(req[0][:6],bytes.fromhex('0059112dba00'));self.assertEqual(req[-1][:6],bytes.fromhex('0059072ffa00'))
        for i,r in enumerate(req):self.assertEqual(int.from_bytes(r[3:5],'big'),BASE+58+16*i)
        with self.assertRaises(ValueError):list(write_requests(a,a))
    def test_wrong_radio_and_nonaccessory_change(self):
        a=sample();b=bytearray(a);b[0]^=1;b[18]=header_crc(b)
        with self.assertRaises(ValueError):make_target(b,a,'pl','keep')
        b=bytearray(a);b[0x100]^=1;b[0x6e]=channel_crc(b,15)
        with self.assertRaises(ValueError):make_target(b,a,'pl','keep')
    def test_invalid_checksum_and_unobserved_setting(self):
        a=sample();b=bytearray(a);b[0x6b]^=1
        with self.assertRaises(ValueError):validate(b)
        b=bytearray(a);b[0x46]=0x0b;b[0x6b]=(-sum(b[0x3a:0x6b]))&255
        with self.assertRaises(ValueError):validate(b)
    def test_stop_on_identity_mismatch(self):
        a=sample();b=make_target(a,a,'pl','keep')
        class Port:
            def reset_input_buffer(self):pass
        with patch('time.sleep'),patch('native_read.read_block',return_value=b'WRONG'),patch('native_read.expect_ack') as ack:
            with self.assertRaises(ValueError):write_radio(Port(),a,b)
            ack.assert_not_called()
    def test_stop_after_ack_error(self):
        a=sample();b=make_target(a,a,'pl','keep')
        class Port:
            def reset_input_buffer(self):pass
        responses=[a[:10],a[11:12],a[12:13],a[13:14],b'\xcb',a[12:13],b'\xcb']
        with patch('time.sleep'),patch('native_read.read_block',side_effect=responses),patch('native_read.expect_ack',side_effect=[None,None,ValueError('bad ack')]) as ack:
            with self.assertRaises(ValueError):write_radio(Port(),a,b)
            self.assertEqual(ack.call_count,3)

if __name__=='__main__':unittest.main()
