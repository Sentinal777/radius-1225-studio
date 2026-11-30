# SPDX-License-Identifier: GPL-3.0-only
"""Copy license notices from the build runtime into the portable bundle."""

import importlib.metadata
from pathlib import Path
import shutil
import sys

destination = Path(sys.argv[1])
destination.mkdir(parents=True, exist_ok=True)
prefix = Path(sys.base_prefix)
shutil.copyfile(prefix / 'LICENSE.txt', destination / 'Python.txt')
for pattern in ('tcl*/license.terms', 'tk*/license.terms'):
    for source in (prefix / 'tcl').glob(pattern):
        shutil.copyfile(source, destination / f'{source.parent.name}.txt')
for name in ('pyserial', 'pyinstaller'):
    distribution = importlib.metadata.distribution(name)
    licenses = [file for file in distribution.files if file.name.lower().startswith(('license', 'copying'))
                and '.dist-info' in file.as_posix()]
    if not licenses:
        raise SystemExit(f'Missing license notice for {name}')
    for source in licenses:
        shutil.copyfile(distribution.locate_file(source), destination / f'{name}-{source.name}')
