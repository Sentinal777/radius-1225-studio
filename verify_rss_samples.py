"""Verify the six original RSS v4 training archives from a user-supplied ZIP."""
import sys, zipfile
from pathlib import Path
from m1225 import preview_uhf_mobile
from radius_core import Archive
EXPECTED={
'M869FXC1.234': ('M44DGC90J2AA','M1225','UHF',15,1),
'M869FZC1.099': ('M34DGC90E2AA','M1225','UHF',15,1),
'R780FXC0.341': ('M44GRC90C2AA','R1225','UHF',16,1),
'P475FYJ6.946': ('P93ZRC90A2AA','P1225','VHF',15,2),
'P475FXE0.125': ('P94ZPC90C2AA','P1225','UHF',15,1),
'P475FYA1.609': ('P94ZPD90C2AA','P1225','UHF',15,1),
}
def check(name, contents):
    a = Archive.load(contents)
    observed = (a.model, a.family, a.band_hint, a.stride, a.count)
    if observed != EXPECTED[name]:
        raise ValueError((name, observed, EXPECTED[name]))
    if a.family != 'R1225' and a.can_edit:
        raise ValueError('Unverified legacy mobile or portable editor exposed.')
    if a.serialize() != contents:
        raise ValueError('Untouched encrypted training archive did not round-trip.')
    if a.family == 'M1225' and preview_uhf_mobile(a) != ((1, 450_000_000, 450_000_000),):
        raise ValueError('UHF training sample frequency decode changed.')


def main(path):
    path = Path(path)
    if path.is_dir():
        for name in EXPECTED:
            check(name, (path / name).read_bytes())
    else:
        with zipfile.ZipFile(path) as archive:
            for name in EXPECTED:
                members = [path for path in archive.namelist() if path.endswith('/Group3/' + name)
                           or path == 'Group3/' + name]
                if not members:
                    raise ValueError(f'Archive did not contain training sample {name}.')
                contents = archive.read(members[0])
                if any(archive.read(member) != contents for member in members[1:]):
                    raise ValueError(f'Training sample {name} is ambiguous.')
                check(name, contents)
    print('All six training archive layout and exact round-trip checks passed.')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Usage: python verify_rss_samples.py /path/to/Group3-or-RSS-zip')
    main(sys.argv[1])
