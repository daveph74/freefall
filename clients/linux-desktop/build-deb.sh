#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
set -eu
umask 022  # package folders must not be group-writable
cd "$(dirname "$0")"
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
prefix="$stage/usr"
share="$prefix/share"
app="$share/freefall-desktop"
docs="$share/doc/freefall-desktop"
mkdir -p "$stage/DEBIAN" "$prefix/bin" "$share/applications" "$share/icons/hicolor/128x128/apps" "$app" "$docs"
chmod 755 "$stage"
cat > "$stage/DEBIAN/control" <<'CONTROL'
Package: freefall-desktop
Version: 0.1.11
Section: utils
Priority: optional
Architecture: amd64
Maintainer: Freefall Desktop contributors <160468254+daveph74@users.noreply.github.com>
Depends: gcc, libc6-dev, python3 (>= 3.10), python3-pyqt5, python3-venv, python3-xlib, pulseaudio-utils, espeak-ng, curl, ca-certificates, libpipewire-0.3-0t64 | libpipewire-0.3-0, at-spi2-core, libxtst6, libxcomposite1, libxfixes3, libxrandr2, libxi6
Recommends: qtwayland5, xdg-desktop-portal
Homepage: https://github.com/daveph74/freefall
Description: Freefall voice and screen assistant for Linux
 Native Qt desktop frontend with local English speech recognition.
 First-run setup downloads the verified Freefall Linux engine and optional
 speech dependencies into the current user's home directory.
CONTROL
cat > "$prefix/bin/freefall-desktop" <<'LAUNCH'
#!/bin/sh
exec /usr/bin/python3 -EsB /usr/share/freefall-desktop/app.py "$@"
LAUNCH
chmod 755 "$prefix/bin/freefall-desktop"
# The updated client sources, laid out as under clients/ (compat.OVERLAYS).
mkdir -p "$app/capture-src/core/src" "$app/capture-src/linux/src"
install -m644 ../core/src/runner.rs ../core/src/session.rs ../core/src/backend.rs ../core/src/fakes.rs "$app/capture-src/core/src/"
install -m644 ../linux/src/input.rs ../linux/src/x11.rs ../linux/src/lib.rs "$app/capture-src/linux/src/"
install -m644 app.py confirm.py compat.py client-sources.json net.py runtime.py voice.py panel.py shortcut.py "$app/"
install -m644 freefall-desktop.desktop "$share/applications/"
install -m644 README.md "$docs/"
cat > "$docs/copyright" <<'NOTICE'
Freefall Desktop contributors, 2026. GPL-3.0-only.
See /usr/share/common-licenses/GPL-3 for the complete terms.
The drop design follows Freefall by the Freefall contributors.
The standalone upstream engine is obtained separately by the user.
NOTICE
cat UPSTREAM-LICENSE >> "$docs/copyright"
QT_QPA_PLATFORM=offscreen QT_QPA_PLATFORMTHEME= /usr/bin/python3 -B - "$share/icons/hicolor/128x128/apps/freefall-desktop.png" <<'ICON'
import sys
from PyQt5.QtWidgets import QApplication
from panel import logo
app = QApplication([])
assert logo(128).save(sys.argv[1])
ICON
dpkg-deb --root-owner-group -Zxz --build "$stage" "${1:-freefall-desktop_0.1.11_amd64.deb}"
