"""Windows platform katmanı (PowerShell DNS, WinINET PAC, konsol kapanış olayları).

Kod, refaktör öncesi bypass.py'den DEĞİŞTİRİLMEDEN taşınmıştır; yalnızca BACKUP yolu
proje köküne (bypass.py'nin yanına) işaret edecek şekilde hesaplanır.
"""
import json
import os
import re
import subprocess
import sys
import threading

from .base import Backend, atomic_write_json

BACKUP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dns_backup.json")
_restore_lock = threading.Lock()
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)    # GUI'de PowerShell penceresi yanıp sönmesin
GUARD_TASK = "BypassDnsGuard"
_PS_UNGUARD = (f"Unregister-ScheduledTask -TaskName '{GUARD_TASK}' -Confirm:$false "
               "-ErrorAction SilentlyContinue")
_OWN_PAC = re.compile(r"^http://127\.0\.0\.1:\d+/proxy\.pac(\?.*)?$")
_LOOPBACK_DNS = {"127.0.0.1", "127.0.10.1", "::1"}

# Yedek dosyası bozuksa: açık fiziksel bağdaştırıcıların DNS'ini "Otomatik" yap
_PS_RESET_ALL = (
    "$ErrorActionPreference='Stop'; Get-NetAdapter | Where-Object { $_.Status -eq 'Up' -and -not $_.Virtual } "
    "| ForEach-Object { Set-DnsClientServerAddress -InterfaceIndex $_.ifIndex -ResetServerAddresses }"
)


def _split_servers(value):
    return [x for x in re.split(r"[,\s]+", value or "") if x]


def _guard_script(adapters):
    """Bilgisayar kapanır/elektrik giderse açılışta DNS'i geri alan betik (dosya gerektirmez)."""
    parts = []
    for a in adapters:
        name = str(a.get("Name") or "").replace('"', "")
        if name:
            target = "-InterfaceAlias '" + name.replace("'", "''") + "'"
        else:
            target = f"-InterfaceIndex {int(a['Index'])}"
        steps = [f"Set-DnsClientServerAddress {target} -ResetServerAddresses"]
        servers = [x for x in _split_servers(a.get("Static")) + _split_servers(a.get("Static6"))
                   if re.fullmatch(r"[0-9A-Fa-f.:%]+", x)]
        if servers:
            joined = ",".join(f"'{x}'" for x in servers)
            steps.append(f"Set-DnsClientServerAddress {target} -ServerAddresses ({joined})")
        parts.append(f"try {{ {'; '.join(steps)} }} catch {{ }}")
    parts.append(_PS_UNGUARD)
    return "; ".join(parts)


def _register_guard(adapters):
    argument = f'-NoProfile -NonInteractive -WindowStyle Hidden -Command "{_guard_script(adapters)}"'
    quoted = argument.replace("'", "''")
    script = (
        "$ErrorActionPreference='Stop'; "
        f"$a = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '{quoted}'; "
        "$t = @((New-ScheduledTaskTrigger -AtStartup), (New-ScheduledTaskTrigger -AtLogOn)); "
        "$p = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -RunLevel Highest; "
        "$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries; "
        f"Register-ScheduledTask -TaskName '{GUARD_TASK}' -Action $a -Trigger $t -Principal $p "
        "-Settings $s -Force | Out-Null"
    )
    try:
        ok = _ps(script).returncode == 0
    except Exception:
        ok = False
    if not ok:
        print("[UYARI] Güvenlik görevi oluşturulamadı: bilgisayar tam mod açıkken kapanırsa restore-dns.bat çalıştır.")


def _load_backup():
    """Yedek listesi; dosya yok/bozuksa None."""
    try:
        with open(BACKUP, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list) and all(isinstance(a, dict) and "Index" in a for a in data):
            return data
    except (OSError, ValueError):
        pass
    return None


def is_admin():
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _ps(script, timeout=40):
    wrapped = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "$OutputEncoding = [System.Text.Encoding]::UTF8; "
        + script
    )
    return subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", wrapped],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
        creationflags=_NO_WINDOW
    )


def _ps_set(index, servers):
    lst = ",".join(f"'{s}'" for s in servers)
    return f"Set-DnsClientServerAddress -InterfaceIndex {int(index)} -ServerAddresses ({lst})"


_PS_GET = r"""
$o = @(Get-NetAdapter | Where-Object { $_.Status -eq 'Up' } | ForEach-Object {
  $g = $_.InterfaceGuid
  $k4 = 'HKLM:\SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces\' + $g
  $k6 = 'HKLM:\SYSTEM\CurrentControlSet\Services\Tcpip6\Parameters\Interfaces\' + $g
  $ns4 = (Get-ItemProperty $k4 -ErrorAction SilentlyContinue).NameServer
  $ns6 = (Get-ItemProperty $k6 -ErrorAction SilentlyContinue).NameServer
  [pscustomobject]@{
    Index   = $_.ifIndex
    Name    = $_.Name
    Desc    = $_.InterfaceDescription
    Virtual = [bool]$_.Virtual
    IfType  = [int]$_.ifType
    Static  = [string]$ns4
    Static6 = [string]$ns6
  }
})
$nrpt = @(Get-DnsClientNrptRule -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Namespace)
$dohPol = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Services\Dnscache\Parameters' -ErrorAction SilentlyContinue).EnableAutoDoh
[pscustomobject]@{ Adapters = $o; Nrpt = $nrpt; AutoDoh = $dohPol } | ConvertTo-Json -Depth 4 -Compress
"""

_VIRTUAL_RE = re.compile(
    r"(splitwire|wintun|wireguard|openvpn|tap-|tun\b|hyper-v|wsl|vmware|virtualbox|"
    r"bluetooth|loopback|zerotier|tailscale|radmin|km-test|teredo|6to4|isatap|vpn)",
    re.I,
)


def _is_virtual_adapter(a):
    if a.get("Virtual"):
        return True
    if a.get("IfType") in (1, 24, 53, 131, 144):
        return True
    text = f"{a.get('Name', '')} {a.get('Desc', '')}"
    return bool(_VIRTUAL_RE.search(text))


def _diagnose_port_owner(port, proto="tcp"):
    try:
        if proto == "udp":
            cmd = (f"$p=(Get-NetUDPEndpoint -LocalPort {int(port)} -ErrorAction SilentlyContinue | "
                   "Select-Object -First 1 -ExpandProperty OwningProcess); "
                   "if($p){(Get-Process -Id $p -ErrorAction SilentlyContinue | "
                   "Select-Object Name,Id | ConvertTo-Json -Compress)}")
        else:
            cmd = (f"$p=(Get-NetTCPConnection -LocalPort {int(port)} -State Listen -ErrorAction SilentlyContinue | "
                   "Select-Object -First 1 -ExpandProperty OwningProcess); "
                   "if($p){(Get-Process -Id $p -ErrorAction SilentlyContinue | "
                   "Select-Object Name,Id | ConvertTo-Json -Compress)}")
        r = _ps(cmd, timeout=8)
        out = r.stdout.strip()
        if out:
            info = json.loads(out)
            return f"{info.get('Name', '?')} (PID {info.get('Id', '?')})"
    except Exception:
        pass
    return None


def dns_apply(use_v6=False, verbose=False):
    r = _ps(_PS_GET)
    if r.returncode != 0:
        raise RuntimeError(f"bağdaştırıcılar okunamadı: {r.stderr.strip() or r.stdout.strip()}")
    raw = json.loads(r.stdout.strip() or "{}")
    if isinstance(raw, list):
        all_adapters, nrpt, auto_doh = raw, [], None
    else:
        all_adapters = raw.get("Adapters") or []
        if isinstance(all_adapters, dict):
            all_adapters = [all_adapters]
        nrpt = raw.get("Nrpt") or []
        auto_doh = raw.get("AutoDoh")

    if nrpt:
        print(f"[UYARI] Sistemde DNS NRPT kuralı var ({', '.join(map(str, nrpt[:3]))}); "
              "aktif VPN varsa yerel DNS'i geçersiz kılabilir.")
    if auto_doh == 2:
        print("[UYARI] Windows 'DNS over HTTPS zorunlu' (EnableAutoDoh=2) açık görünüyor; "
              "Windows şifresiz 127.0.0.1:53 sorgularını reddedebilir.")

    physical, skipped_vpn = [], []
    for a in all_adapters:
        if _is_virtual_adapter(a):
            skipped_vpn.append(a.get("Name", str(a.get("Index"))))
        else:
            physical.append(a)

    if skipped_vpn:
        print(f"[BİLGİ] Sanal/VPN bağdaştırıcılar atlandı: {', '.join(skipped_vpn)}")
        if any("splitwire" in s.lower() or "tun" in s.lower() or "wireguard" in s.lower() for s in skipped_vpn):
            print("[UYARI] Aktif VPN/TUN (ör. SplitWire) algılandı. Çakışmayı önlemek için yalnızca "
                  "bir aracı açık tutmanız önerilir.")

    if not physical:
        raise RuntimeError("değiştirilecek fiziksel ağ bağdaştırıcısı bulunamadı")

    # Geri alınamamış eski yedekteki bağdaştırıcıları koru; kendi 127.0.0.1 ayarımızı "eski DNS" diye kaydetme.
    previous = {a["Index"]: a for a in (_load_backup() or [])}
    saved = []
    for a in physical:
        entry = dict(a)
        for field in ("Static", "Static6"):
            servers = _split_servers(entry.get(field))
            if _LOOPBACK_DNS.intersection(servers):
                entry[field] = previous.get(entry["Index"], {}).get(field, "")
        saved.append(entry)
    current = {a["Index"] for a in saved}
    saved += [a for i, a in previous.items() if i not in current]
    atomic_write_json(BACKUP, saved)
    _register_guard(saved)                 # DNS değişmeden ÖNCE

    servers = ["127.0.0.1", "::1"] if use_v6 else ["127.0.0.1"]
    cmds = ["$ErrorActionPreference='Stop'"]
    for a in physical:
        idx = int(a["Index"])
        cmds.append(
            f"try {{ {_ps_set(idx, servers)} }} catch {{ {_ps_set(idx, ['127.0.0.1'])} }}"
        )
    r = _ps("; ".join(cmds))
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or r.stdout.strip() or "Set-DnsClientServerAddress hatası")
    if verbose:
        print(f"[dns] Değiştirilen bağdaştırıcılar: {', '.join(a.get('Name', '?') for a in physical)}")
    subprocess.run(["ipconfig", "/flushdns"], capture_output=True, creationflags=_NO_WINDOW)


def dns_restore():
    with _restore_lock:
        if not os.path.exists(BACKUP):
            return
        adapters = _load_backup()
        corrupt = adapters is None
        if corrupt:
            print("[UYARI] DNS yedeği okunamadı; fiziksel bağdaştırıcılar 'Otomatik' DNS'e alınıyor.")
            script = f"{_PS_RESET_ALL}; {_PS_UNGUARD}"
        else:
            cmds = ["$ErrorActionPreference='Stop'", "$failed=0"]
            for a in adapters:
                idx = int(a["Index"])
                steps = [f"Set-DnsClientServerAddress -InterfaceIndex {idx} -ResetServerAddresses"]
                both = _split_servers(a.get("Static")) + _split_servers(a.get("Static6"))
                if both:
                    steps.append(_ps_set(idx, both))
                cmds.append(f"try {{ {'; '.join(steps)} }} catch {{ $failed=1 }}")
            cmds.append(f"if ($failed -eq 0) {{ {_PS_UNGUARD} }}")
            cmds.append("exit $failed")
            script = "; ".join(cmds)

        try:
            ok = _ps(script, timeout=25).returncode == 0
        except Exception:
            ok = False
        try:
            subprocess.run(["ipconfig", "/flushdns"], capture_output=True, timeout=5,
                           creationflags=_NO_WINDOW)
        except Exception:
            pass
        if ok:
            try:
                if corrupt:
                    os.replace(BACKUP, BACKUP + ".corrupt")   # elle inceleme için sakla
                else:
                    os.remove(BACKUP)
            except OSError:
                pass
            print("DNS ayarları geri alındı.")
        else:
            print("[UYARI] DNS geri yükleme sırasında hata oluştu; restore-dns.bat ile tekrar deneyin.")


def win_set_pac(url):
    import ctypes
    import winreg
    path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0,
                         winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE)
    try:
        try:
            old = winreg.QueryValueEx(key, "AutoConfigURL")[0]
        except FileNotFoundError:
            old = None
        if url:
            winreg.SetValueEx(key, "AutoConfigURL", 0, winreg.REG_SZ, url)
        else:
            try:
                winreg.DeleteValue(key, "AutoConfigURL")
            except FileNotFoundError:
                pass
    finally:
        winreg.CloseKey(key)
    wininet = ctypes.windll.wininet
    wininet.InternetSetOptionW(0, 39, 0, 0)
    wininet.InternetSetOptionW(0, 37, 0, 0)
    return old


class WindowsBackend(Backend):
    name = "windows"
    full_supported = True
    system_proxy_supported = True
    privilege_hint = "--full için yönetici yetkisi gerekir (DNS ayarı değişiyor). bypass-full.bat ile başlat."
    full_started_message = ("Tam mod açık: sistem DNS'i 127.0.0.1'e çevrildi, kapanırken otomatik geri alınacak.\n"
                            "Discord'u tamamen kapatıp (sağ alt tepsiden Quit) yeniden aç; "
                            "Roblox'u doğrudan başlatabilirsin.")

    def is_privileged(self):
        return is_admin()

    def has_backup(self):
        return os.path.exists(BACKUP)

    def dns_apply(self, use_v6=False, verbose=False):
        return dns_apply(use_v6=use_v6, verbose=verbose)

    def dns_restore(self):
        return dns_restore()

    def set_pac(self, url_or_old):
        # Windows: str -> uygula, eski AutoConfigURL'i döndür; eski değer/None -> geri yükle/sil
        old = win_set_pac(url_or_old)
        # Çökmeden kalan kendi PAC adresimiz "eski ayar" sayılmaz
        return None if old and _OWN_PAC.match(old) else old

    def restore_saved_pac(self):
        import winreg
        path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                current = winreg.QueryValueEx(key, "AutoConfigURL")[0]
        except OSError:
            return
        if _OWN_PAC.match(current or ""):
            win_set_pac(None)
            print("Sistem proxy ayarı geri alındı.")

    def port_owner(self, port, proto="tcp"):
        return _diagnose_port_owner(port, proto)

    def client_process(self, peer_port):
        try:
            r = _ps("$c = Get-NetTCPConnection -LocalPort %d -ErrorAction SilentlyContinue | Select-Object -First 1; "
                    "if ($c) { $p = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue; "
                    "if ($p) { $p.ProcessName + ' | ' + $p.Path } }" % int(peer_port), timeout=15)
            return (r.stdout or "").strip() or None
        except Exception:
            return None

    def install_console_hooks(self, run_cleanups):
        try:
            import ctypes
            proto = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)

            def handler(ev):
                if ev in (0, 1, 2, 5, 6):
                    run_cleanups()
                return 0

            h = proto(handler)
            ctypes.windll.kernel32.SetConsoleCtrlHandler(h, True)
            _keep_handlers.append(h)
        except Exception:
            pass


_keep_handlers = []
