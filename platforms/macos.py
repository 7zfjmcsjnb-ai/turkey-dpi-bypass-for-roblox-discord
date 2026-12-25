"""macOS platform katmanı.

DNS (varsayılan): /etc/resolver/<alan> dosyaları (resolver(5)) ile YALNIZCA hedef alan adları yerel sunucuya
gider; süreç ölse bile genel internet etkilenmez. Yedek yöntem: `networksetup -setdnsservers` (tüm DNS,
hizmet başına yedekli). PAC: `networksetup -setautoproxyurl/-setautoproxystate`.
Geri alma: durum dosyası + işaretli dosya süpürmesi (`bypass restore`).

DOĞRULANMADI: Gerçek bir macOS üzerinde denenmedi. /etc/resolver girdisinin davranışı ve macOS sürümlerine
göre farkları resmi `man 5 resolver` / `man networksetup` ile doğrulanmalıdır. root yetkisi gerekir.
"""
import os

from i18n import t
from .base import Backend, run, load_state, save_state, drop_state

DNS_STATE = "dns_state.json"
PAC_STATE = "pac_state.json"
MARK = "# managed-by: bypass"


def _resolver_dir():
    return os.environ.get("BYPASS_RESOLVER_DIR", "/etc/resolver")


class MacBackend(Backend):
    name = "macos"
    full_supported = True
    system_proxy_supported = True
    always_restore = True

    @property
    def full_started_message(self):
        return t("full_started")

    def is_privileged(self):
        return hasattr(os, "geteuid") and os.geteuid() == 0

    def has_backup(self):
        return load_state(DNS_STATE) is not None

    # ------------------------------------------------------------ yardımcılar
    def _services(self):
        rc, out, _e = run(["networksetup", "-listallnetworkservices"])
        svcs = []
        for line in out.splitlines()[1:]:          # ilk satır açıklama
            line = line.strip()
            if line and not line.startswith("*"):    # '*' = devre dışı hizmet
                svcs.append(line)
        if not svcs:
            raise RuntimeError(t("mac_service_none"))
        return svcs

    @staticmethod
    def _checked(cmd):
        rc, _o, err = run(cmd)
        if rc != 0:
            raise RuntimeError(t("cmd_failed", cmd=" ".join(cmd), err=err.strip()[:200]))

    @staticmethod
    def _flush():
        run(["dscacheutil", "-flushcache"])
        run(["killall", "-HUP", "mDNSResponder"])

    # ------------------------------------------------------------ DNS
    def dns_apply(self, use_v6=False, verbose=False):
        mode = os.environ.get("BYPASS_DNS_MODE", "auto")
        if mode == "networksetup":
            services = self._services()
            saved = {}
            for svc in services:
                rc, out, _e = run(["networksetup", "-getdnsservers", svc])
                # kendi 127.0.0.1 ayarımızı "eski DNS" diye kaydetme
                saved[svc] = [] if "aren't any" in out else [
                    x.strip() for x in out.splitlines() if x.strip() and x.strip() != "127.0.0.1"]
            save_state(DNS_STATE, {"method": "networksetup", "services": saved})   # önce yedek
            for svc in services:
                self._checked(["networksetup", "-setdnsservers", svc, "127.0.0.1"])
            self._flush()
            print(t("dns_applied_all"))
            return
        d = _resolver_dir()
        os.makedirs(d, exist_ok=True)
        planned = []
        for dom in self.targets:
            path = os.path.join(d, dom)
            if os.path.exists(path):
                try:
                    with open(path, encoding="utf-8") as f:
                        if MARK not in f.read():
                            continue            # kullanıcının kendi dosyası: dokunma
                except OSError:
                    continue
            planned.append(path)
        save_state(DNS_STATE, {"method": "resolver", "files": planned})            # önce durum
        for path in planned:
            with open(path, "w", encoding="utf-8") as f:
                f.write(f"{MARK}\nnameserver 127.0.0.1\n")
        self._flush()
        print(t("dns_applied_domains", n=len(planned)))

    def _sweep_resolver_dir(self):
        d = _resolver_dir()
        removed = 0
        try:
            names = os.listdir(d)
        except OSError:
            return 0
        for name in names:
            path = os.path.join(d, name)
            try:
                with open(path, encoding="utf-8") as f:
                    first = f.readline().strip()
                if first == MARK:
                    os.remove(path)
                    removed += 1
            except (OSError, UnicodeDecodeError):
                continue
        return removed

    def dns_restore(self):
        st = load_state(DNS_STATE)
        ok = True
        did = False
        if st and st.get("method") == "networksetup":
            for svc, servers in st.get("services", {}).items():
                rc, _o, _e = run(["networksetup", "-setdnsservers", svc] + (servers or ["empty"]))
                ok = ok and rc == 0
            did = True
        # resolver dosyaları: her durumda (durum dosyası olmasa da) yalnızca işaretli olanları sil
        if self._sweep_resolver_dir():
            did = True
        if did:
            self._flush()
        if ok:
            drop_state(DNS_STATE)
            print(t("dns_restored") if did else t("no_backup"))
        else:
            print(t("dns_restore_failed"))

    # ------------------------------------------------------------ PAC
    def _pac_read(self, svc):
        rc, out, _e = run(["networksetup", "-getautoproxyurl", svc])
        url, enabled = "", False
        for line in out.splitlines():
            if line.startswith("URL:"):
                url = line.split(":", 1)[1].strip()
                if url == "(null)":
                    url = ""
            elif line.startswith("Enabled:"):
                enabled = line.split(":", 1)[1].strip().lower() == "yes"
        return {"url": url, "enabled": enabled}

    def _pac_apply(self, svc, url, enabled):
        if url:
            self._checked(["networksetup", "-setautoproxyurl", svc, url])
        self._checked(["networksetup", "-setautoproxystate", svc, "on" if enabled else "off"])

    def set_pac(self, url_or_old):
        if isinstance(url_or_old, str):
            old = {"services": {s: self._pac_read(s) for s in self._services()}}
            save_state(PAC_STATE, old, kind="user")
            for svc in old["services"]:
                self._pac_apply(svc, url_or_old, True)
            print(t("pac_set"))
            return old
        if isinstance(url_or_old, dict):
            for svc, st in url_or_old.get("services", {}).items():
                self._pac_apply(svc, st.get("url", ""), st.get("enabled", False))
        else:
            for svc in self._services():
                self._pac_apply(svc, "", False)
        drop_state(PAC_STATE, kind="user")
        return None

    def restore_saved_pac(self):
        st = load_state(PAC_STATE, kind="user")
        if st:
            self.set_pac(st)
            print(t("pac_restored"))

    # ------------------------------------------------------------ tanı
    def port_owner(self, port, proto="tcp"):
        spec = f"-iUDP:{int(port)}" if proto == "udp" else f"-iTCP:{int(port)}"
        cmd = ["lsof", "-nP", spec] + ([] if proto == "udp" else ["-sTCP:LISTEN"])
        rc, out, _e = run(cmd)
        rows = out.splitlines()[1:2]
        if rows:
            f = rows[0].split()
            if len(f) >= 2:
                return f"{f[0]} (PID {f[1]})"
        return None
