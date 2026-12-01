#!/bin/sh
set -eu
umask 022
cd "$(dirname "$0")/.."
version=$(python3 -c 'from studio_app import VERSION; print(VERSION)')
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT HUP INT TERM
chmod 755 "$stage"
app="$stage/usr/share/radius1225-studio"
docs="$stage/usr/share/doc/radius1225-studio"
icons="$stage/usr/share/icons/hicolor/128x128/apps"
mkdir -p "$app/assets" "$docs" "$icons" "$stage/DEBIAN" "$stage/usr/bin" \
    "$stage/usr/share/applications" "$stage/usr/share/man/man1" dist
install -m 644 studio_app.py radius_studio.py radius_core.py m1225.py native_read.py \
    native_write.py diagnostics.py programming.py channel_csv.py tone.py m1225_accessories.py m1225_signalling.py m1225_ls.py "$app/"
install -m 644 assets/radius1225.png "$app/assets/"
install -m 644 assets/radius1225.png "$icons/radius1225-studio.png"
install -m 755 packaging/radius1225-studio "$stage/usr/bin/"
install -m 644 packaging/radius1225-studio.desktop "$stage/usr/share/applications/"
install -m 644 packaging/copyright "$docs/copyright"
gzip -9n < packaging/changelog > "$docs/changelog.gz"
gzip -9n < packaging/radius1225-studio.1 > "$stage/usr/share/man/man1/radius1225-studio.1.gz"
install -m 644 README.md PROTOCOL.md CODEPLUG.md FEATURE_PARITY.md STATUS.md TESTING.md "$docs/"
cat >"$stage/DEBIAN/control" <<CONTROL
Package: radius1225-studio
Version: $version
Architecture: all
Maintainer: Radius 1225 Studio <studio@localhost>
Depends: python3 (>= 3.10), python3-tk, python3-serial
Section: utils
Priority: optional
Description: Native Motorola Radius M1225 codeplug editor and programmer
 Edit archives and program reviewed changes through a serial programming
 cable. Includes archive and serial diagnostics.
CONTROL
dpkg-deb --root-owner-group --build "$stage" "dist/radius1225-studio_${version}_all.deb"
