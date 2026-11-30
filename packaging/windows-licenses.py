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
shutil.copyfile(Path(__file__).with_name('pyserial-LICENSE.txt'), destination / 'pyserial.txt')
distribution = importlib.metadata.distribution('pyinstaller')
notice = next((file for file in distribution.files if file.name == 'COPYING.txt'
               and '.dist-info' in file.as_posix()), None)
if notice is None:
    raise SystemExit('Missing PyInstaller license notice.')
shutil.copyfile(distribution.locate_file(notice), destination / 'PyInstaller.txt')
