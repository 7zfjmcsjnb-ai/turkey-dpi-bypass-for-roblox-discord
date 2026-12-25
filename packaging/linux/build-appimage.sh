#!/bin/sh
# AppImage üretir. Python'u GÖMMEZ: hedef sistemde python3 (>= 3.8) gerekir (lisans/boyut nedeniyle bilinçli seçim).
# Gereken: python3 ve appimagetool (https://github.com/AppImage/appimagetool) PATH'te.
set -eu
VERSION="${1:-1.0.0}"
OUT="${2:-dist}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
SRC="$WORK/src"; APPDIR="$WORK/Bypass.AppDir"
mkdir -p "$SRC/platforms" "$APPDIR/usr/lib/bypass" "$APPDIR/usr/bin"
cp "$ROOT/bypass.py" "$ROOT/i18n.py" "$SRC/"; cp "$ROOT/platforms/"*.py "$SRC/platforms/"
cat > "$SRC/__main__.py" <<'PY'
import asyncio
import bypass
try:
    asyncio.run(bypass.main(bypass.parse()))
except KeyboardInterrupt:
    print("\nKapatıldı.")
PY
python3 -m zipapp "$SRC" -o "$APPDIR/usr/lib/bypass/bypass.pyz" -p "/usr/bin/env python3"
cat > "$APPDIR/AppRun" <<'SH'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
case "$1" in
  restore) shift; exec python3 "$HERE/usr/lib/bypass/bypass.pyz" --restore "$@" ;;
  full)    shift; exec python3 "$HERE/usr/lib/bypass/bypass.pyz" --full "$@" ;;
  test)    shift; exec python3 "$HERE/usr/lib/bypass/bypass.pyz" --test "$@" ;;
  *)       exec python3 "$HERE/usr/lib/bypass/bypass.pyz" "$@" ;;
esac
SH
chmod +x "$APPDIR/AppRun"
cat > "$APPDIR/bypass.desktop" <<'DT'
[Desktop Entry]
Type=Application
Name=Bypass
Comment=Discord/Roblox DNS and SNI-DPI bypass
Exec=AppRun
Icon=bypass
Categories=Network;
Terminal=true
DT
python3 "$ROOT/packaging/linux/make_icon.py" "$APPDIR/bypass.png"
mkdir -p "$ROOT/$OUT"
ARCH="${ARCH:-x86_64}" appimagetool "$APPDIR" "$ROOT/$OUT/Bypass-${VERSION}-${ARCH:-x86_64}.AppImage"
