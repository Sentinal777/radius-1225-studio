# SPDX-License-Identifier: GPL-3.0-only
# Derived from Kamil Palkowski's codeplug_tool 0.1 (2024).
"""Experimental archive parser; native backup parsing and no radio writes."""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re

SIZE=640
OFF=0x6c
MAX_MOBILE_CHANNELS=24
LS_MODEL='M44DGC95A2AA'
LS_HEADERS=(b'\x0c\x01\x35\x14\x16\x02', b'\x0c\x01\x35\x13\x16\x01')
LS_FOOTER=b'(C) MOTOROLA INC 1998'
LS_CONVENTIONAL=0x73
LS_STRIDE=14
STEPS=(6250,5000,3750,2500)
PROFILES={'UHF': (128,44850000,400000000,520000000),
          'VHF': (64,-44850000,136000000,174000000)}
FILTERS={1:'LO',2:'MED',4:'HI'}

def header_crc(b): return (-sum(b[:18])) & 255

def channel_crc(b, stride=16):
    n=b[OFF+1]
    return (-(b[OFF]+n+sum(b[OFF+3:OFF+3+stride*n]))) & 255


def has_ls_header(data):
    return data[10:16] in LS_HEADERS


@dataclass(frozen=True)
class LsLayout:
    count: int
    pairs_start: int
    pairs_end: int


def ls_layout(data):
    base = 0x2d80
    end = int.from_bytes(data[0x55:0x57], 'big')
    ltr = int.from_bytes(data[0x62:0x64], 'big') - base
    alias_pointer = int.from_bytes(data[0x5e:0x60], 'big')
    alias = alias_pointer - base if alias_pointer else end
    count = data[LS_CONVENTIONAL + 2]
    sections = (0x13, 0x3a, 0x65, LS_CONVENTIONAL, ltr, alias, end)
    if (data[0x26b:SIZE] != LS_FOOTER
            or not LS_CONVENTIONAL < ltr < alias <= end <= 0x26b
            or data[0x58:0x5c] != b'\x2d\xe5\x2d\xf3'
            or any(data[offset:offset + 2] != b'\x00\x00' for offset in (0x5c, 0x60))
            or data[LS_CONVENTIONAL] != 0x2f or count != 1
            or ltr - LS_CONVENTIONAL - 3 not in (LS_STRIDE, LS_STRIDE + 3)
            or data[ltr] != 0x55 or data[ltr + 2] != 1
            or alias - ltr != 7 + 8 * (data[ltr + 6] & 0x3f)
            or (alias_pointer and (data[alias] != 0x5e or end - alias != 3 + 7 * data[alias + 2]))
            or any(value != 0xff for value in data[end:0x26b])):
        raise ValueError('This M1225 LS layout differs from the supported read-only sample.')
    if any(sum(data[start:end]) & 255 for start, end in zip(sections, sections[1:])):
        raise ValueError('M1225 LS codeplug section checksum failed.')
    return LsLayout(count, ltr + 7, alias)

def crypt_archive(data, *, encrypt):
    salt = 1
    key = (data[16] - data[9] + data[8]) & 255
    for i in range(10, SIZE):
        plain = data[i]
        if i != 16:
            data[i] ^= key
            if not encrypt:
                plain = data[i]
        salt = (salt * 0x343fd + 0x269ec3) & 0xffffffff
        key = ((salt >> 16 & 0x7fff) + plain + key) & 255


def identify(b):
    """The supplied RSS 4.0 training archives have a plaintext trailer at 0x280."""
    model=bytes(b[0x286:0x292]).decode('ascii',errors='replace')
    if bytes(b[0x26b:0x280])!=b'(C) MOTOROLA INC 1997' or not re.fullmatch(r'[MP][0-9]{2}[A-Z]{3}[0-9]{2}[A-Z][0-9][A-Z]{2}',model):
        return '', 'Unknown', '', ''
    family='P1225' if model[0]=='P' else 'R1225' if model[4:6]=='RC' else 'M1225' if model[4:6]=='GC' else 'Unknown'
    band={'3':'VHF','4':'UHF'}.get(model[2],'')
    desc=bytes(b[0x29d:]).split(b'\0',1)[0].decode('ascii',errors='replace')
    return model,family,band,desc


def mhz_to_hz(value):
    try: x=Decimal(value.strip())*1000000
    except (InvalidOperation, AttributeError): raise ValueError('Enter a frequency in MHz.') from None
    if not x.is_finite() or x!=x.to_integral_value() or x<0 or x>1000000000:
        raise ValueError('Enter a valid frequency with at most six decimal places.')
    return int(x)

@dataclass
class Archive:
    raw: bytes
    baseline: bytes
    data: bytearray
    encrypted: bool
    stride: int = 16
    model: str = ''
    family: str = 'Unknown'
    band_hint: str = ''
    description: str = ''
    ambiguous: bool = False
    native: bool = False
    @property
    def can_edit(self): return self.stride==16 and not self.native and not self.ambiguous and self.family not in ('M1225','P1225')
    def raw_record(self,ch):
        i=self.position(ch)
        return bytes(self.data[i:i+self.stride])
    @property
    def ls(self): return self.model == LS_MODEL and self.family == 'M1225 LS'
    @property
    def count(self): return self.data[LS_CONVENTIONAL+2 if self.ls else OFF+1]
    @classmethod
    def load(cls, raw):
        raw=bytes(raw)
        if len(raw)<SIZE: raise ValueError('File is shorter than the known 640-byte archive block.')
        b=bytearray(raw); encrypted=b[16]!=0
        if encrypted:
            crypt_archive(b, encrypt=False)
        if b[18]!=header_crc(b): raise ValueError('Header checksum mismatch; unsupported or damaged archive.')
        if has_ls_header(b) and (len(raw) == SIZE and not encrypted or
                                 len(raw) == 700 and raw[0x280:0x292] == b'JKAS01' + LS_MODEL.encode('ascii')):
            ls_layout(b)
            if encrypted:
                b[16]=0; b[18]=header_crc(b)
            return cls(raw, bytes(b), b, encrypted, LS_STRIDE, LS_MODEL, 'M1225 LS', 'UHF', native=len(raw)==SIZE)
        n=b[OFF+1]
        native=len(raw)==SIZE and not encrypted and bytes(b[0x26b:0x280])==b'(C) MOTOROLA INC 1997'
        model,family,band,description=identify(b)
        valid=[k for k in (15,16) if n>=1 and OFF+3+k*n<=SIZE and b[OFF+2]==channel_crc(b,k)]
        if native:
            if not 1<=n<=MAX_MOBILE_CHANNELS: raise ValueError('Unsupported native codeplug record count.')
            stride=15
        elif family in ('M1225','P1225'): stride=15
        elif family=='R1225': stride=16
        else: stride=16 if 16 in valid else 15
        if stride not in valid: raise ValueError('Unsupported channel layout or checksum mismatch; refusing to interpret archive.')
        if encrypted:
            b[16]=0; b[18]=header_crc(b)
        return cls(raw,bytes(b),b,encrypted,stride,model,family,band,description,
                   not native and family=='Unknown' and len(valid)>1,native)
    def position(self,ch):
        if not isinstance(ch,int) or not 1<=ch<=self.count: raise ValueError('Invalid channel number.')
        start = LS_CONVENTIONAL if self.ls else OFF
        return start+3+self.stride*(ch-1)
    def get(self,ch,band):
        if not self.can_edit: raise ValueError('Mobile/portable frequency fields are not verified; raw records only.')
        p,offset,lo,hi=PROFILES[band]; i=self.position(ch); b=self.data
        n=((b[i+1]&7)<<8)|b[i+2]; a=(b[i+3]>>1)&127
        hz=STEPS[b[i+1]>>6]*(p*n+a)+offset; f=b[i+13]&7
        return {'channel':ch,'alias':f'{b[i]:02X}','hz':hz,'filter':FILTERS.get(f,f'Unknown ({f})'),
                'plausible':lo<=hz<=hi and a<p and a<=n}
    def rows(self,band): return [self.get(ch,band) for ch in range(1,self.count+1)]
    def set(self,ch,band,hz=None,rxfilter=None):
        if not self.can_edit: raise ValueError('This archive layout is read-only.')
        p,offset,lo,hi=PROFILES[band]; i=self.position(ch); b=self.data
        if not all(row['plausible'] for row in self.rows(band)):
            raise ValueError('Profile does not plausibly decode every channel. No edits allowed.')
        enc=None
        if hz is not None:
            if not isinstance(hz,int) or not lo<=hz<=hi: raise ValueError('Frequency outside profile guardrails.')
            if hz!=self.get(ch,band)['hz']:
                for k,step in enumerate(STEPS):
                    if (hz-offset)%step: continue
                    n,a=divmod((hz-offset)//step,p)
                    if 0<=n<=2047 and a<p and a<=n: enc=(k,n,a); break
                if enc is None: raise ValueError('Frequency not representable by known PLL fields.')
        f=None
        if rxfilter is not None:
            f={v:k for k,v in FILTERS.items()}.get(rxfilter)
            if f is None: raise ValueError('Unknown receiver filter.')
        if enc:
            k,n,a=enc; b[i+1]=(b[i+1]&0x38)|(k<<6)|(n>>8); b[i+2]=n&255; b[i+3]=(b[i+3]&1)|(a<<1)
        if f is not None: b[i+13]=(b[i+13]&0xf8)|f
        b[OFF+2]=channel_crc(b,self.stride)
    def changes(self): return [(i,x,y) for i,(x,y) in enumerate(zip(self.baseline,self.data)) if x!=y]
    def revert(self): self.data[:]=self.baseline
    def serialize(self):
        """Preserve archive encryption and every trailer byte on save."""
        output = bytearray(self.data)
        if self.encrypted:
            output[16] = self.raw[16]
            output[18] = header_crc(output)
            crypt_archive(output, encrypt=True)
        return bytes(output)

    def export(self):
        if not self.can_edit: raise ValueError('Mobile/portable test archive export is disabled.')
        Archive.load(self.data) # Verify before producing a copy.
        return bytes(self.data)


def compare_archives(a,b):
    """Compare normalized codeplug data, not encrypted bytes or trailer metadata."""
    native_pair=(a.native and b.native) or (a.native and b.family=='M1225') or (b.native and a.family=='M1225')
    if a.stride!=b.stride or (not native_pair and (a.model!=b.model or a.family!=b.family)):
        raise ValueError('Compare archives from the same model and record layout.')
    if a.raw[:10]!=b.raw[:10]:
        raise ValueError('Compare two archives from the same radio (serial numbers differ).')
    return [(i,x,y) for i,(x,y) in enumerate(zip(a.baseline[:SIZE],b.baseline[:SIZE])) if x!=y]
