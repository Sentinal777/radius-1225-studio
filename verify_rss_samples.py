"""Verify the six original RSS v4 training archives from a user-supplied ZIP."""
import sys, zipfile
from radius_core import Archive
EXPECTED={
'M869FXC1.234': ('M44DGC90J2AA','M1225','UHF',15,1),
'M869FZC1.099': ('M34DGC90E2AA','M1225','UHF',15,1),
'R780FXC0.341': ('M44GRC90C2AA','R1225','UHF',16,1),
'P475FYJ6.946': ('P93ZRC90A2AA','P1225','VHF',15,2),
'P475FXE0.125': ('P94ZPC90C2AA','P1225','UHF',15,1),
'P475FYA1.609': ('P94ZPD90C2AA','P1225','UHF',15,1),
}
def main(path):
    with zipfile.ZipFile(path) as z:
        for name, expected in EXPECTED.items():
            a=Archive.load(z.read('Group3/'+name))
            observed=(a.model,a.family,a.band_hint,a.stride,a.count)
            if observed!=expected: raise ValueError((name,observed,expected))
            if a.family!='R1225' and a.can_edit: raise ValueError('Unverified mobile/portable editor exposed')
            print(name,*observed,'PASS')
        print('All six training archive tests passed.')
if __name__=='__main__':
    if len(sys.argv)!=2: raise SystemExit('Usage: python verify_rss_samples.py /path/to/M1225-RSS-v4-extracted.zip')
    main(sys.argv[1])
