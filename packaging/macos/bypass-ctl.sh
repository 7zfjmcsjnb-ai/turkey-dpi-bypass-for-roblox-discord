#!/bin/sh
# Servisi başlatır/durdurur. Durdururken DNS'i GARANTİ geri alır (launchd'de ExecStopPost yok).
# Kullanım: sudo bypass-ctl start|stop|status
set -u
PLIST=/usr/local/lib/bypass/com.bypass.daemon.plist
case "${1:-}" in
  start)  launchctl bootstrap system "$PLIST" && launchctl kickstart -k system/com.bypass.daemon ;;
  stop)   launchctl bootout system/com.bypass.daemon 2>/dev/null; /usr/local/bin/bypass restore ;;
  status) launchctl print system/com.bypass.daemon 2>/dev/null | head -20 || echo "calışmıyor" ;;
  *) echo "kullanım: sudo $0 start|stop|status" >&2; exit 2 ;;
esac
