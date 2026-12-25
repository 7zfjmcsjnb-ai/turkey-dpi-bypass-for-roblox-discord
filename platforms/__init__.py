"""Platform katmanı: get_backend() çalışılan işletim sistemine uygun Backend döndürür."""
import os
import sys

from .base import Backend

_backend = None


class NullBackend(Backend):
    """Sistem ayarlarına hiç dokunmayan arka uç (mobil çekirdek, bilinmeyen platformlar)."""
    name = "null"


def get_backend():
    global _backend
    if _backend is None:
        _backend = _make()
    return _backend


def _make():
    if os.environ.get("BYPASS_MOBILE") == "1" or sys.platform == "android":
        return NullBackend()
    if sys.platform == "win32":
        from .windows import WindowsBackend
        return WindowsBackend()
    if sys.platform == "darwin":
        from .macos import MacBackend
        return MacBackend()
    if sys.platform.startswith("linux"):
        from .linux import LinuxBackend
        return LinuxBackend()
    return NullBackend()
