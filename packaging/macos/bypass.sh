#!/bin/sh
# /usr/local/bin/bypass  -  alt komutlar: full | restore | test | (diğer seçenekler bypass.py'ye gider)
BYPASS_HOME="${BYPASS_HOME:-/usr/local/lib/bypass}"
PY="$(command -v python3 || true)"
[ -n "$PY" ] || { echo "python3 (>= 3.8) bulunamadı. https://www.python.org/downloads/ veya Homebrew ile kur." >&2; exit 1; }
sub="$1"
case "$sub" in
  restore) shift; exec "$PY" "$BYPASS_HOME/bypass.py" --restore "$@" ;;
  full)    shift; exec "$PY" "$BYPASS_HOME/bypass.py" --full "$@" ;;
  test)    shift; exec "$PY" "$BYPASS_HOME/bypass.py" --test "$@" ;;
  *)       exec "$PY" "$BYPASS_HOME/bypass.py" "$@" ;;
esac
