$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
if (git status --porcelain --untracked-files=no) { throw 'Commit Studio changes before packaging' }
$Version = python -c 'from studio_app import VERSION; print(VERSION)'
if ($LASTEXITCODE) { throw 'Could not read the app version' }

python -m PyInstaller --noconfirm --clean --onefile --windowed --name Radius1225Studio `
    --icon assets/radius1225.ico --add-data 'assets/radius1225.png:assets' studio_app.py
if ($LASTEXITCODE) { throw 'PyInstaller failed' }

$Stage = Join-Path 'build' "release-$Version"
New-Item -ItemType Directory -Force $Stage | Out-Null
Copy-Item 'dist/Radius1225Studio.exe', 'LICENSE', 'README.md', 'STATUS.md', 'TESTING.md', `
    'FEATURE_PARITY.md', 'CODEPLUG.md', 'PROTOCOL.md', 'CHANGELOG.md' -Destination $Stage
python packaging/windows-licenses.py "$Stage/Third-Party-Licenses"
if ($LASTEXITCODE) { throw 'Could not gather bundled license notices' }
git archive --format zip --prefix 'Radius1225Studio-source/' -o "$Stage/Corresponding-Source.zip" HEAD
if ($LASTEXITCODE) { throw 'Could not archive the corresponding Git source' }
Compress-Archive -Path "$Stage/*" -DestinationPath "dist/Radius1225Studio-$Version-windows.zip" -Force
