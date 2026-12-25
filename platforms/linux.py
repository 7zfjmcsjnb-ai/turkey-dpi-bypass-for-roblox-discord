"""Linux platform katmanı.

DNS: systemd-resolved varsa /run/systemd/resolved.conf.d/ altına geçici bir drop-in yazılır (global DNS=127.0.0.1,
hedef alan adları yönlendirme alanı; yeniden başlatmada kendiliğinden kaybolur). `resolvectl dns lo` KULLANILMAZ:
resolved loopback bağlantısına DNS atanmasını reddeder. Yoksa NetworkManager
(geçici 'device modify'). Sistem proxy/PAC: GNOME (gsettings) veya KDE (kwriteconfig).
Her değişiklikten ÖNCE durum dosyası yazılır; `restore` komutu bu dosyayı (ve güvenli bir süpürmeyi) kullanır.

DOĞRULANMADI: resolved drop-in/nmcli/gsettings/kwriteconfig komut sözdizimi man sayfalarından
bilinenlere dayanır; bu ortamda gerçek bir systemd-resolved/NetworkManager/masaüstü ile denenmedi.
"""
import os
import re
import shutil

from i18n import t
from .base import Backend, run, load_state, save_state, drop_state

DNS_STATE = "dns_state.json"
PAC_STATE = "pac_state.json"
DROPIN = "50-bypass.conf"
MARK = "# managed-by: bypass"


def _resolved_dir():
    return os.environ.get("BYPASS_RESOLVED_DIR", "/run/systemd/resolved.conf.d")


def _is_root():
    return hasattr(os, "geteuid") and os.geteuid() == 0


def _have(cmd):
    return shutil.which(cmd) is not None


def _unquote(v):
    v = (v or "").strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
        v = v[1:-1]
    return v


class LinuxBackend(Backend):
    name = "linux"
    full_supported = True
    always_restore = True
    privilege_hint = ""

    @property
    def full_started_message(self):
        return t("full_started")

    @property
    def system_proxy_supported(self):
        # sudo ile gsettings/kwriteconfig root'un ayarlarını değiştirir, masaüstü kullanıcısınınkini değil
        return not _is_root()

    # ------------------------------------------------------------ yetki
    def is_privileged(self):
        # DNS değiştirmek için yalnızca CAP_NET_BIND_SERVICE yetmez
        return _is_root()

    def has_backup(self):
        return load_state(DNS_STATE) is not None

    # ------------------------------------------------------------ DNS
    def _mode(self):
        want = os.environ.get("BYPASS_DNS_MODE", "auto")
        if want in ("auto", "resolved") and _have("resolvectl"):
            rc, _o, _e = run(["resolvectl", "status", "--no-pager"])
            if rc == 0:
                return "resolved"
        if want in ("auto", "nm") and _have("nmcli"):
            rc, out, _e = run(["nmcli", "-t", "-f", "RUNNING", "general"])
            if rc == 0 and "running" in out:
                return "nm"
        raise RuntimeError(t("linux_no_resolver"))

    @staticmethod
    def _checked(cmd):
        rc, _o, err = run(cmd)
        if rc != 0:
            from i18n import t as _t
            raise RuntimeError(_t("cmd_failed", cmd=" ".join(cmd), err=err.strip()[:200]))

    def _nm_devices(self):
        rc, out, _e = run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device"])
        devs = []
        for line in out.splitlines():
            # nmcli -t, değer içindeki ':' karakterini '\\:' diye kaçışlar
            parts = [p.replace("\\:", ":") for p in re.split(r"(?<!\\):", line)]
            if len(parts) >= 3 and parts[2] == "connected" and parts[1] in ("ethernet", "wifi", "gsm", "wimax"):
                devs.append(parts[0])
        return devs

    def dns_apply(self, use_v6=False, verbose=False):
        mode = self._mode()
        if mode == "resolved":
            save_state(DNS_STATE, {"method": "resolved"})   # önce yedek/durum
            d = _resolved_dir()
            os.makedirs(d, exist_ok=True)
            os.chmod(d, 0o755)                 # systemd-resolved kullanıcısı okuyabilmeli
            path = os.path.join(d, DROPIN)
            domains = " ".join("~" + x for x in self.targets)
            with open(path, "w", encoding="utf-8") as f:
                f.write(f"{MARK}\n[Resolve]\nDNS=127.0.0.1\nDomains={domains}\n")
            os.chmod(path, 0o644)
            self._checked(["systemctl", "reload-or-restart", "systemd-resolved"])
            run(["resolvectl", "flush-caches"])
            print(t("dns_applied_domains", n=len(self.targets)))
        else:
            devs = self._nm_devices()
            if not devs:
                raise RuntimeError(t("linux_no_resolver"))
            save_state(DNS_STATE, {"method": "nm", "devices": devs})
            for dev in devs:
                self._checked(["nmcli", "device", "modify", dev, "ipv4.dns", "127.0.0.1",
                               "ipv4.ignore-auto-dns", "yes"])
                # IPv6 DNS sunucuları yerel sunucuyu atlamasın (IPv6 kapalıysa hata önemsiz)
                run(["nmcli", "device", "modify", dev, "ipv6.ignore-auto-dns", "yes"])
            print(t("dns_applied_all"))

    def _remove_dropin(self):
        """Yalnızca bizim işaretlediğimiz drop-in'i siler; sildiyse True."""
        path = os.path.join(_resolved_dir(), DROPIN)
        try:
            with open(path, encoding="utf-8") as f:
                if f.readline().strip() != MARK:
                    return False
            os.remove(path)
            return True
        except (OSError, UnicodeDecodeError):
            return False

    def dns_restore(self):
        st = load_state(DNS_STATE)
        ok, did = True, False
        removed = self._remove_dropin()      # durum dosyası kaybolsa da süpür
        if removed or (st and st.get("method") == "resolved"):
            rc, _o, _e = run(["systemctl", "reload-or-restart", "systemd-resolved"])
            ok, did = rc == 0, True
            run(["resolvectl", "flush-caches"])
        elif st and st.get("method") == "nm":
            for dev in st.get("devices", []):
                rc, _o, _e = run(["nmcli", "device", "reapply", dev])
                ok = ok and rc == 0
            did = True
        if ok:
            drop_state(DNS_STATE)
            print(t("dns_restored") if did else t("no_backup"))
        else:
            print(t("dns_restore_failed"))

    # ------------------------------------------------------------ PAC
    def _desktop(self):
        if _have("gsettings") and run(["gsettings", "get", "org.gnome.system.proxy", "mode"])[0] == 0:
            return "gnome"
        de = (os.environ.get("XDG_CURRENT_DESKTOP") or "").upper()
        if "KDE" in de and (_have("kwriteconfig6") or _have("kwriteconfig5")):
            return "kde"
        return None

    @staticmethod
    def _kde_tools():
        v = "6" if _have("kwriteconfig6") else "5"
        return f"kreadconfig{v}", f"kwriteconfig{v}"

    def _pac_read(self, desktop):
        if desktop == "gnome":
            mode = _unquote(run(["gsettings", "get", "org.gnome.system.proxy", "mode"])[1])
            url = _unquote(run(["gsettings", "get", "org.gnome.system.proxy", "autoconfig-url"])[1])
            return {"desktop": "gnome", "mode": mode or "none", "url": url}
        rd, _w = self._kde_tools()
        typ = run([rd, "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "ProxyType"])[1].strip()
        scr = run([rd, "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "Proxy Config Script"])[1].strip()
        return {"desktop": "kde", "type": typ or "0", "script": scr}

    def _pac_write(self, st):
        if st["desktop"] == "gnome":
            self._checked(["gsettings", "set", "org.gnome.system.proxy", "autoconfig-url", st["url"]])
            self._checked(["gsettings", "set", "org.gnome.system.proxy", "mode", st["mode"]])
        else:
            _r, wr = self._kde_tools()
            base = [wr, "--file", "kioslaverc", "--group", "Proxy Settings", "--key"]
            self._checked(base + ["Proxy Config Script", st["script"]])
            self._checked(base + ["ProxyType", st["type"]])
            run(["dbus-send", "--type=signal", "/KIO/Scheduler",
                 "org.kde.KIO.Scheduler.reparseSlaveConfiguration", "string:"])

    def set_pac(self, url_or_old):
        if isinstance(url_or_old, str):
            desk = self._desktop()
            if desk is None:
                raise RuntimeError(t("pac_unsupported", url=url_or_old))
            old = self._pac_read(desk)
            save_state(PAC_STATE, old, kind="user")        # önce yedek
            new = ({"desktop": "gnome", "mode": "auto", "url": url_or_old} if desk == "gnome"
                   else {"desktop": "kde", "type": "2", "script": url_or_old})
            self._pac_write(new)
            print(t("pac_set"))
            return old
        if isinstance(url_or_old, dict) and url_or_old.get("desktop"):
            self._pac_write(url_or_old)
        else:                                               # None: kapat
            desk = self._desktop()
            if desk == "gnome":
                self._pac_write({"desktop": "gnome", "mode": "none", "url": ""})
            elif desk == "kde":
                self._pac_write({"desktop": "kde", "type": "0", "script": ""})
        drop_state(PAC_STATE, kind="user")
        return None

    def restore_saved_pac(self):
        st = load_state(PAC_STATE, kind="user")
        if st:
            self._pac_write(st)
            drop_state(PAC_STATE, kind="user")
            print(t("pac_restored"))

    # ------------------------------------------------------------ tanı
    def port_owner(self, port, proto="tcp"):
        flag = "-lunp" if proto == "udp" else "-ltnp"
        rc, out, _e = run(["ss", flag, f"sport = :{int(port)}"])
        m = re.search(r'users:\(\("([^"]+)",pid=(\d+)', out or "")
        return f"{m.group(1)} (PID {m.group(2)})" if m else None
