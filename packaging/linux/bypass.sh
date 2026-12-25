#!/bin/sh
# /usr/bin/bypass: alt komutlar -> bypass.py
# Kullanım: bypass [full|restore|test] [seçenekler]
BYPASS_HOME="${BYPASS_HOME:-/usr/lib/bypass}"
sub="$1"
case "$sub" in
  restore) shift; exec python3 "$BYPASS_HOME/bypass.py" --restore "$@" ;;
  full)    shift; exec python3 "$BYPASS_HOME/bypass.py" --full "$@" ;;
  test)    shift; exec python3 "$BYPASS_HOME/bypass.py" --test "$@" ;;
  *)       exec python3 "$BYPASS_HOME/bypass.py" "$@" ;;
esac
