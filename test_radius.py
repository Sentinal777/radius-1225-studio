import unittest
from radius_core import *

def fixture(band, encrypted=False):
    p,off,_,_=PROFILES[band]; b=bytearray(SIZE+17); b[OFF+1]=2
    for j,hz in enumerate((155000000,154250000) if band=='VHF' else (462550000,467550000)):
        i=OFF+3+16*j; n,a=divmod((hz-off)//6250,p); b[i]=j+1; b[i+1]=(n>>8)|0x28; b[i+2]=n&255; b[i+3]=(a<<1)|1; b[i+13]=0xa2; b[i+15]=0x11
    b[OFF+2]=channel_crc(b); b[18]=header_crc(b); b[-1]=0xa5
    if encrypted:
        b[16]=7; b[18]=header_crc(b); salt=1; key=(b[16]-b[9]+b[8])&255
        for i in range(10,SIZE):
            tmp=b[i];
            if i!=16: b[i]^=key
            salt=(salt*0x343fd+0x269ec3)&0xffffffff; key=((salt>>16&0x7fff)+tmp+key)&255
    return bytes(b)

class Tests(unittest.TestCase):
    def test_plain_and_encrypted(self):
        for band in PROFILES:
            for enc in (False,True):
                a=Archive.load(fixture(band,enc)); self.assertEqual(a.encrypted,enc); self.assertEqual(a.count,2); self.assertEqual(a.get(1,band)['hz'],155000000 if band=='VHF' else 462550000); self.assertTrue(all(r['plausible'] for r in a.rows(band))); self.assertEqual(a.export(),fixture(band))
    def test_edits_and_preservation(self):
        for band,hz in [('VHF',154570000),('UHF',462562500)]:
            a=Archive.load(fixture(band)); other=a.get(2,band); a.set(1,band,hz,'HI'); self.assertEqual(a.get(1,band)['hz'],hz); self.assertEqual(a.get(1,band)['filter'],'HI'); self.assertEqual(a.get(2,band),other); i=a.position(1); self.assertEqual(a.data[i+1]&0x38,0x28); self.assertEqual(a.data[i+3]&1,1); self.assertEqual(a.data[i+13]&0xf8,0xa0); self.assertEqual(a.data[-1],0xa5); self.assertTrue(set(x[0] for x in a.changes())<={OFF+2,i+1,i+2,i+3,i+13}); self.assertEqual(Archive.load(a.export()).get(1,band)['hz'],hz); a.revert(); self.assertFalse(a.changes())
    def test_invalid_inputs(self):
        for raw in (b'',b'\0'*640,fixture('UHF')[:100]):
            with self.assertRaises(ValueError): Archive.load(raw)
        for i in (18,OFF+2):
            b=bytearray(fixture('UHF')); b[i]^=1
            with self.assertRaises(ValueError): Archive.load(b)
        a=Archive.load(fixture('UHF'))
        for ch,hz in ((0,462550000),(3,462550000),(1,123000000),(1,462550001)):
            with self.assertRaises(ValueError): a.set(ch,'UHF',hz)
        # Some UHF records also appear plausible under the VHF formula.
        # Band selection must be verified against original RSS values, not inferred.
        self.assertTrue(a.get(1,'VHF')['plausible'])
        wrong=Archive.load(fixture('UHF')); i=wrong.position(1); wrong.data[i+3]=255; wrong.data[OFF+2]=channel_crc(wrong.data)
        with self.assertRaises(ValueError): wrong.set(1,'VHF',155000000)
        with self.assertRaises(ValueError): a.set(1,'UHF',462550000,'INVALID')
        self.assertFalse(a.changes())
    def test_mhz(self):
        self.assertEqual(mhz_to_hz('462.5625'),462562500)
        for x in ('NaN','Infinity','-4','abc','462.0000001'):
            with self.assertRaises(ValueError): mhz_to_hz(x)
    def test_mobile_layout(self):
        b=bytearray(700); b[:10]=b'TEST123456'; b[OFF]=0x2f; b[OFF+1]=2
        b[OFF+3:OFF+33]=bytes(range(1,31)); b[OFF+33]=0xa5
        b[0x26b:0x280]=b'(C) MOTOROLA INC 1997'; b[0x286:0x292]=b'M43DGC90J2AA'
        b[18]=header_crc(b); b[OFF+2]=channel_crc(b,15)
        a=Archive.load(b); self.assertEqual(a.model,'M43DGC90J2AA'); self.assertEqual(a.family,'M1225'); self.assertEqual(a.band_hint,'VHF'); self.assertEqual(a.stride,15); self.assertEqual(a.raw_record(2),bytes(range(16,31))); self.assertFalse(a.can_edit)
        for operation in (lambda:a.get(1,'VHF'),lambda:a.set(1,'VHF',155000000),a.export):
            with self.assertRaises(ValueError): operation()
        b[OFF+4]^=1
        with self.assertRaises(ValueError): Archive.load(b)
    def test_compare(self):
        a=Archive.load(fixture('UHF',True)); b=Archive.load(fixture('UHF'))
        self.assertEqual(compare_archives(a,b),[])
        b.set(1,'UHF',462562500); c=Archive.load(b.export()); self.assertTrue(compare_archives(a,c))
        different=bytearray(fixture('UHF')); different[0]=1; different[18]=header_crc(different)
        with self.assertRaises(ValueError): compare_archives(a,Archive.load(different))
if __name__=='__main__': unittest.main()
