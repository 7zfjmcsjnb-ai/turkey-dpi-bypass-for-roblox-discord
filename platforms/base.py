"""Platform katmanı arayüzü ve ortak yardımcılar (durum dosyası, komut çalıştırma, çıkış kancaları)."""
import atexit
import json
import os
import signal
import subprocess
import sys


def run(cmd, timeout=20, check=False):
    """Komutu çalıştırır; (returncode, stdout, stderr). Komut yoksa returncode=127.

    LC_ALL=C: nmcli/networksetup çıktıları yerel dile çevrilmesin (Türkçe sistemde ayrıştırma bozulur)."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, env=dict(os.environ, LC_ALL="C"))
    except FileNotFoundError:
        return 127, "", "not found: " + str(cmd[0])
    except subprocess.TimeoutExpired:
        return 124, "", "timeout: " + " ".join(map(str, cmd))
    if check and r.returncode != 0:
        raise RuntimeError(f"{' '.join(map(str, cmd))}: {(r.stderr or r.stdout).strip()}")
    return r.returncode, r.stdout or "", r.stderr or ""


def state_dir(kind="system"):
    """kind='system': kök yetkisiyle yönetilen DNS durumu; kind='user': kullanıcı oturumu (PAC) durumu."""
    env = os.environ.get("BYPASS_STATE_DIR")
    if env:
        return env
    if kind == "system":
        if sys.platform == "darwin":
            return "/Library/Application Support/Bypass"
        return "/var/lib/bypass"
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    if sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    return os.path.join(base, "bypass")


def load_state(name, kind="system"):
    try:
        with open(os.path.join(state_dir(kind), name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def atomic_write_json(path, data):
    """Atomik yazım: önce geçici dosya, sonra yeniden adlandırma (çökmeye dayanıklı)."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def save_state(name, data, kind="system"):
    d = state_dir(kind)
    os.makedirs(d, exist_ok=True)
    atomic_write_json(os.path.join(d, name), data)


def drop_state(name, kind="system"):
    try:
        os.remove(os.path.join(state_dir(kind), name))
    except OSError:
        pass


class Backend:
    """Platform katmanı sözleşmesi. Çekirdek (bypass.py) yalnızca bu metotları çağırır."""
    name = "base"
    full_supported = False
    always_restore = False        # True: --restore, yedek dosyası olmasa da süpürme yapar
    privilege_hint = ""
    full_started_message = ""
    system_proxy_supported = False
    targets = ()                  # çekirdek start_full içinde TARGETS listesini atar

    def is_privileged(self):
        return False

    def has_backup(self):
        return False

    def dns_apply(self, use_v6=False, verbose=False):
        raise NotImplementedError

    def dns_restore(self):
        return None

    def set_pac(self, url_or_old):
        """str -> uygula ve ESKİ durumu döndür; dict -> eski durumu geri yükle; None -> kapat."""
        raise NotImplementedError

    def restore_saved_pac(self):
        return None

    def port_owner(self, port, proto="tcp"):
        return None

    def client_process(self, peer_port):
        return None

    def install_console_hooks(self, run_cleanups):
        """POSIX varsayılanı: SIGTERM/SIGHUP gelince temizlik çalıştır ve çık."""
        def handler(signum, _frame):
            try:
                run_cleanups()
            finally:
                raise SystemExit(128 + signum)
        for name in ("SIGTERM", "SIGHUP"):
            sig = getattr(signal, name, None)
            if sig is not None:
                try:
                    signal.signal(sig, handler)
                except (ValueError, OSError):   # ana thread değilse
                    pass


def register_atexit(fn):
    atexit.register(fn)
