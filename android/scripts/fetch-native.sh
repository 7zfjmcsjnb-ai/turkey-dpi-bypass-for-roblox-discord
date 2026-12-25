#!/bin/sh
# hev-socks5-tunnel (MIT, doğrulanmadı) kaynağını SABİT bir sürümle indirir.
# HEV_REF değerini inceleyip bir etiket/commit'e SABİTLEYİN (tedarik zinciri güvenliği); varsayılan bilerek boş.
set -eu
: "${HEV_REF:?HEV_REF (etiket veya commit) belirtilmeli; depoyu inceleyip sabitleyin}"
DEST="$(dirname "$0")/../app/src/main/jni/hev-socks5-tunnel"
rm -rf "$DEST"
git clone --recursive https://github.com/heiher/hev-socks5-tunnel "$DEST"
git -C "$DEST" checkout "$HEV_REF"
git -C "$DEST" submodule update --init --recursive
