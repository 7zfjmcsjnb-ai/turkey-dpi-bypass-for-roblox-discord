#!/bin/sh
# macOS kurulumu (root gerekir): sudo packaging/macos/install.sh [uninstall]
set -eu
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
if [ "$(id -u)" != "0" ]; then echo "sudo ile çalıştır" >&2; exit 1; fi
if [ "${1:-}" = "uninstall" ]; then
  launchctl bootout system/com.bypass.daemon 2>/dev/null || true
  /usr/local/bin/bypass restore || true
  rm -rf /usr/local/lib/bypass /usr/local/bin/bypass /usr/local/bin/bypass-ctl /Library/LaunchDaemons/com.bypass.daemon.plist
  echo "kaldırıldı"; exit 0
fi
install -d /usr/local/lib/bypass/platforms /usr/local/bin
install -m 644 "$ROOT/bypass.py" "$ROOT/i18n.py" /usr/local/lib/bypass/
install -m 644 "$ROOT/platforms/"*.py /usr/local/lib/bypass/platforms/
install -m 755 "$ROOT/packaging/macos/bypass.sh" /usr/local/bin/bypass
install -m 755 "$ROOT/packaging/macos/bypass-ctl.sh" /usr/local/bin/bypass-ctl
# Plist bilerek /Library/LaunchDaemons DIŞINDA: orada olsaydı KeepAlive yüzünden her açılışta kendiliğinden başlardı.
install -m 644 -o root -g wheel "$ROOT/packaging/macos/com.bypass.daemon.plist" /usr/local/lib/bypass/com.bypass.daemon.plist
rm -f /Library/LaunchDaemons/com.bypass.daemon.plist      # eski kurulumdan kalan
echo "kuruldu. Başlat: sudo bypass-ctl start   Durdur: sudo bypass-ctl stop   Acil geri alma: sudo bypass restore"
