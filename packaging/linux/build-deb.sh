#!/bin/sh
# .deb üretir (yalnızca dpkg-deb gerekir). Kullanım: packaging/linux/build-deb.sh [sürüm] [çıktı-dizini]
set -eu
VERSION="${1:-1.0.0}"
OUT="${2:-dist}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
PKG="$STAGE/bypass_${VERSION}_all"
install -d "$PKG/DEBIAN" "$PKG/usr/lib/bypass/platforms" "$PKG/usr/bin" \
  "$PKG/lib/systemd/system" "$PKG/usr/share/doc/bypass"
install -m 644 "$ROOT/bypass.py" "$ROOT/i18n.py" "$PKG/usr/lib/bypass/"
install -m 644 "$ROOT/platforms/"*.py "$PKG/usr/lib/bypass/platforms/"
install -m 755 "$ROOT/packaging/linux/bypass.sh" "$PKG/usr/bin/bypass"
install -m 644 "$ROOT/packaging/linux/bypass.service" "$PKG/lib/systemd/system/bypass.service"
install -m 644 "$ROOT/LICENSE" "$ROOT/README.md" "$PKG/usr/share/doc/bypass/"
cat > "$PKG/DEBIAN/control" <<CTL
Package: bypass
Version: $VERSION
Section: net
Priority: optional
Architecture: all
Depends: python3 (>= 3.8)
Recommends: systemd-resolved | network-manager
Maintainer: Bypass maintainers <noreply@example.invalid>
Description: Discord/Roblox DNS poisoning and SNI-DPI bypass (not a VPN)
 Resolves real addresses over DNS-over-HTTPS and fragments the TLS ClientHello.
 Traffic goes directly to the target servers. No telemetry; listeners are loopback-only.
CTL
cat > "$PKG/DEBIAN/postinst" <<'SH'
#!/bin/sh
set -e
if command -v systemctl >/dev/null 2>&1; then systemctl daemon-reload 2>/dev/null || true; fi
exit 0
SH
cat > "$PKG/DEBIAN/prerm" <<'SH'
#!/bin/sh
set -e
# kaldırırken DNS ayarını garantiye al
if command -v systemctl >/dev/null 2>&1; then systemctl stop bypass.service 2>/dev/null || true; fi
/usr/bin/bypass restore >/dev/null 2>&1 || true
exit 0
SH
chmod 755 "$PKG/DEBIAN/postinst" "$PKG/DEBIAN/prerm"
mkdir -p "$ROOT/$OUT"
dpkg-deb --root-owner-group --build "$PKG" "$ROOT/$OUT/bypass_${VERSION}_all.deb"
echo "-> $OUT/bypass_${VERSION}_all.deb"
