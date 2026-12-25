# hev-socks5-tunnel kaynağı scripts/fetch-native.sh ile jni/hev-socks5-tunnel altına indirilir.
# DOĞRULANMADI: alt dizindeki Android.mk'nin varlığı/yapısı projenin dokümanından hatırlananlara dayanır.
LOCAL_PATH := $(call my-dir)
include $(call all-subdir-makefiles)
