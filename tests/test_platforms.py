"""Platform katmanları için SAHTE (mock) testler.

Gerçek resolvectl/nmcli/gsettings/networksetup çalıştırılmaz: PATH başına konulan sahte kabuk betikleri
komut satırlarını bir günlüğe yazar. Bu testler komut ŞEKLİNİ ve geri alma mantığını doğrular;
gerçek bir Linux/macOS sistemindeki davranışı doğrulamaz.
"""
import asyncio
import os
import signal
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

if sys.platform == "win32":
    raise unittest.SkipTest("sh tabanlı sahte komut testleri yalnızca POSIX'te çalışır")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import i18n                                  # noqa: E402
from platforms import base                   # noqa: E402
from platforms.linux import LinuxBackend     # noqa: E402
from platforms.macos import MacBackend, MARK  # noqa: E402

TARGETS = ["discord.com", "roblox.com"]


class ShimEnv:
    """Geçici bin dizini + günlük + durum dizini; with-bloğunda PATH/ortam değişkenlerini ayarlar."""

    def __init__(self, extra_env=None):
        self.td = tempfile.TemporaryDirectory()
        self.root = self.td.name
        self.bin = os.path.join(self.root, "bin")
        self.state = os.path.join(self.root, "state")
        self.log = os.path.join(self.root, "calls.log")
        os.makedirs(self.bin)
        open(self.log, "w").close()
        self.extra = dict(extra_env or {})

    def shim(self, name, body):
        path = os.path.join(self.bin, name)
        with open(path, "w") as f:
            f.write("#!/bin/sh\necho \"%s $*\" >> \"$SHIM_LOG\"\n" % name + textwrap.dedent(body))
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)

    def calls(self):
        with open(self.log) as f:
            return [l.strip() for l in f if l.strip()]

    def env(self):
        e = {"PATH": self.bin + os.pathsep + "/usr/bin:/bin", "SHIM_LOG": self.log,
             "SHIM_DIR": self.root, "BYPASS_STATE_DIR": self.state, "BYPASS_LANG": "en",
             "BYPASS_RESOLVED_DIR": os.path.join(self.root, "resolved.conf.d")}
        e.update(self.extra)
        return e

    def __enter__(self):
        self._p = mock.patch.dict(os.environ, self.env())
        self._p.start()
        return self

    def __exit__(self, *a):
        self._p.stop()
        self.td.cleanup()


RESOLVECTL_OK = "exit 0\n"


class LinuxResolvedTests(unittest.TestCase):
    def backend(self):
        b = LinuxBackend()
        b.targets = list(TARGETS)
        return b

    def shims(self, env, systemctl="exit 0\n"):
        env.shim("resolvectl", RESOLVECTL_OK)
        env.shim("systemctl", systemctl)
        return os.path.join(env.root, "resolved.conf.d", "50-bypass.conf")

    def test_apply_and_restore_domain_scoped(self):
        with ShimEnv() as env:
            dropin = self.shims(env)
            b = self.backend()
            b.dns_apply()
            self.assertTrue(b.has_backup())
            with open(dropin) as f:
                self.assertEqual(f.read(), "# managed-by: bypass\n[Resolve]\nDNS=127.0.0.1\n"
                                           "Domains=~discord.com ~roblox.com\n")
            self.assertFalse(any(c.startswith("resolvectl dns lo") for c in env.calls()))
            b.dns_restore()
            self.assertFalse(os.path.exists(dropin))
            self.assertIn("systemctl reload-or-restart systemd-resolved", env.calls())
            self.assertFalse(b.has_backup())

    def test_failure_midway_keeps_state_so_restore_recovers(self):
        with ShimEnv() as env:
            dropin = self.shims(env, "echo boom >&2; exit 1\n")
            b = self.backend()
            with self.assertRaises(RuntimeError):
                b.dns_apply()
            self.assertTrue(b.has_backup())          # durum önce yazıldı
            env.shim("systemctl", "exit 0\n")
            b.dns_restore()
            self.assertFalse(os.path.exists(dropin))
            self.assertFalse(b.has_backup())

    def test_sweep_without_state_only_removes_our_own_dropin(self):
        with ShimEnv() as env:
            dropin = self.shims(env)
            os.makedirs(os.path.dirname(dropin))
            with open(dropin, "w") as f:
                f.write("# managed-by: bypass\n[Resolve]\n")
            self.backend().dns_restore()
            self.assertFalse(os.path.exists(dropin))
        with ShimEnv() as env:                       # başkasının dosyası: dokunma
            dropin = self.shims(env)
            os.makedirs(os.path.dirname(dropin))
            with open(dropin, "w") as f:
                f.write("[Resolve]\nDNS=10.0.0.53\n")
            self.backend().dns_restore()
            self.assertTrue(os.path.exists(dropin))
            self.assertNotIn("systemctl reload-or-restart systemd-resolved", env.calls())

    def test_networkmanager_fallback(self):
        with ShimEnv({"BYPASS_DNS_MODE": "nm"}) as env:
            env.shim("nmcli", textwrap.dedent("""\
                if [ "$1 $2 $3" = "-t -f RUNNING" ]; then echo running; exit 0; fi
                if [ "$1 $2 $3" = "-t -f DEVICE,TYPE,STATE" ]; then printf 'wlan0:wifi:connected\\nlo:loopback:unmanaged\\n'; exit 0; fi
                exit 0
            """))
            b = self.backend()
            b.dns_apply()
            self.assertIn("nmcli device modify wlan0 ipv4.dns 127.0.0.1 ipv4.ignore-auto-dns yes", env.calls())
            b.dns_restore()
            self.assertIn("nmcli device reapply wlan0", env.calls())
            self.assertFalse(b.has_backup())

    def test_no_dns_manager_gives_clear_error(self):
        with ShimEnv() as env:
            os.environ["PATH"] = env.bin             # gerçek resolvectl/nmcli görülmesin (CI Ubuntu)
            with self.assertRaises(RuntimeError) as cm:
                self.backend().dns_apply()
            self.assertIn("No supported DNS manager", str(cm.exception))


class LinuxPacTests(unittest.TestCase):
    GSETTINGS = """\
        key="$SHIM_DIR/gs_$(echo "$2.$3" | tr -c 'a-z.\\n-' '_')"
        case "$1" in
          get) if [ -f "$key" ]; then cat "$key"; else
                 case "$3" in mode) echo "'none'";; *) echo "''";; esac; fi;;
          set) echo "'$4'" > "$key";;
        esac
        exit 0
    """

    def test_gnome_set_restore_and_crash_recovery(self):
        with ShimEnv() as env:
            env.shim("gsettings", self.GSETTINGS)
            b = LinuxBackend()
            old = b.set_pac("http://127.0.0.1:8080/proxy.pac")
            self.assertEqual(old, {"desktop": "gnome", "mode": "none", "url": ""})
            c = env.calls()
            self.assertIn("gsettings set org.gnome.system.proxy autoconfig-url http://127.0.0.1:8080/proxy.pac", c)
            self.assertIn("gsettings set org.gnome.system.proxy mode auto", c)
            self.assertIsNotNone(base.load_state("pac_state.json", kind="user"))
            b.restore_saved_pac()                      # süreç çöktü senaryosu: yalnızca dosyadan geri al
            self.assertIn("gsettings set org.gnome.system.proxy mode none", env.calls())
            self.assertIsNone(base.load_state("pac_state.json", kind="user"))

    def test_unsupported_desktop_raises(self):
        with ShimEnv({"XDG_CURRENT_DESKTOP": "XFCE"}) as env:
            env.shim("gsettings", "exit 1\n")          # GNOME şeması yok
            with self.assertRaises(RuntimeError):
                LinuxBackend().set_pac("http://x/proxy.pac")


class MacTests(unittest.TestCase):
    def test_resolver_files_apply_restore_and_user_files_untouched(self):
        with tempfile.TemporaryDirectory() as rd:
            with ShimEnv({"BYPASS_RESOLVER_DIR": rd}) as env:
                env.shim("dscacheutil", "exit 0\n")
                env.shim("killall", "exit 0\n")
                mine = os.path.join(rd, "roblox.com")
                theirs = os.path.join(rd, "discord.com")
                with open(theirs, "w") as f:
                    f.write("nameserver 10.1.1.1\n")      # kullanıcının kendi dosyası
                b = MacBackend()
                b.targets = list(TARGETS)
                b.dns_apply()
                with open(mine) as f:
                    self.assertEqual(f.read(), f"{MARK}\nnameserver 127.0.0.1\n")
                with open(theirs) as f:
                    self.assertEqual(f.read(), "nameserver 10.1.1.1\n")
                b.dns_restore()
                self.assertFalse(os.path.exists(mine))
                self.assertTrue(os.path.exists(theirs))
                self.assertFalse(b.has_backup())
                self.assertIn("killall -HUP mDNSResponder", env.calls())

    def test_sweep_after_crash_without_state(self):
        with tempfile.TemporaryDirectory() as rd:
            with ShimEnv({"BYPASS_RESOLVER_DIR": rd}) as env:
                env.shim("dscacheutil", "exit 0\n")
                env.shim("killall", "exit 0\n")
                p = os.path.join(rd, "discord.com")
                with open(p, "w") as f:
                    f.write(f"{MARK}\nnameserver 127.0.0.1\n")
                MacBackend().dns_restore()
                self.assertFalse(os.path.exists(p))

    NETWORKSETUP = """\
        case "$1" in
          -listallnetworkservices) printf 'An asterisk (*) denotes that a network service is disabled.\\nWi-Fi\\n*Thunderbolt Bridge\\n';;
          -getdnsservers) if [ "$2" = "Wi-Fi" ]; then printf '9.9.9.9\\n149.112.112.112\\n'; fi;;
          -getautoproxyurl) printf 'URL: (null)\\nEnabled: No\\n';;
        esac
        exit 0
    """

    def test_networksetup_dns_mode_restores_original_servers(self):
        with ShimEnv({"BYPASS_DNS_MODE": "networksetup"}) as env:
            env.shim("networksetup", self.NETWORKSETUP)
            env.shim("dscacheutil", "exit 0\n")
            env.shim("killall", "exit 0\n")
            b = MacBackend()
            b.targets = list(TARGETS)
            b.dns_apply()
            self.assertIn("networksetup -setdnsservers Wi-Fi 127.0.0.1", env.calls())
            self.assertNotIn("networksetup -setdnsservers Thunderbolt Bridge 127.0.0.1", env.calls())
            b.dns_restore()
            self.assertIn("networksetup -setdnsservers Wi-Fi 9.9.9.9 149.112.112.112", env.calls())

    def test_pac_set_and_restore(self):
        with ShimEnv() as env:
            env.shim("networksetup", self.NETWORKSETUP)
            b = MacBackend()
            old = b.set_pac("http://127.0.0.1:8080/proxy.pac")
            c = env.calls()
            self.assertIn("networksetup -setautoproxyurl Wi-Fi http://127.0.0.1:8080/proxy.pac", c)
            self.assertIn("networksetup -setautoproxystate Wi-Fi on", c)
            b.set_pac(old)
            self.assertEqual(env.calls()[-1], "networksetup -setautoproxystate Wi-Fi off")


class CrashRecoveryCli(unittest.TestCase):
    """Süreç SIGKILL ile öldürülür; ardından `bypass.py --restore` DNS'i geri alır."""

    @unittest.skipUnless(sys.platform.startswith("linux"), "--restore Linux arka ucunu gerektirir")
    def test_kill_9_then_restore_command(self):
        with ShimEnv() as env:
            env.shim("resolvectl", RESOLVECTL_OK)
            env.shim("systemctl", "exit 0\n")
            code = ("import os,sys,time;sys.path.insert(0,%r);"
                    "from platforms.linux import LinuxBackend;b=LinuxBackend();b.targets=['discord.com'];"
                    "b.dns_apply();print('READY',flush=True);time.sleep(60)") % ROOT
            p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, env={k: v for k, v in os.environ.items() if k != "BYPASS_MOBILE"})
            line = ""
            while line != "READY":
                line = p.stdout.readline().strip()
                self.assertNotEqual(line, "", "alt süreç READY yazmadan bitti")
            p.send_signal(signal.SIGKILL)
            p.wait()
            self.assertTrue(os.path.exists(os.path.join(env.state, "dns_state.json")))
            r = subprocess.run([sys.executable, os.path.join(ROOT, "bypass.py"), "--restore"],
                               capture_output=True, text=True, env={k: v for k, v in os.environ.items() if k != "BYPASS_MOBILE"}, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("systemctl reload-or-restart systemd-resolved", env.calls())
            self.assertFalse(os.path.exists(os.path.join(env.state, "dns_state.json")))


class BackendSelectionAndGateTests(unittest.IsolatedAsyncioTestCase):
    def test_get_backend_picks_by_platform(self):
        import platforms
        for plat, name in (("win32", "windows"), ("darwin", "macos"), ("linux", "linux"), ("freebsd13", "null")):
            platforms._backend = None
            with mock.patch.object(sys, "platform", plat), mock.patch.dict(os.environ, {"BYPASS_MOBILE": ""}):
                self.assertEqual(platforms.get_backend().name, name, plat)
        platforms._backend = None
        with mock.patch.dict(os.environ, {"BYPASS_MOBILE": "1"}):
            self.assertEqual(platforms.get_backend().name, "null")
        platforms._backend = None

    async def test_start_full_refuses_when_unsupported_or_unprivileged(self):
        import bypass
        from platforms import NullBackend
        args = mock.MagicMock()
        with mock.patch.object(bypass, "backend", return_value=NullBackend()):
            self.assertIsNone(await bypass.start_full(args))

        class NoRoot(LinuxBackend):
            def is_privileged(self):
                return False
        with mock.patch.object(bypass, "backend", return_value=NoRoot()):
            self.assertIsNone(await bypass.start_full(args))

    async def test_start_full_hands_targets_to_backend_and_applies_dns(self):
        """Windows dışı bir sahte backend ile: dinleyiciler açılır, hedefler backend'e verilir, DNS uygulanır/geri alınır."""
        import bypass
        calls = []

        class Fake(LinuxBackend):
            full_started_message = "ok"
            def is_privileged(self): return True
            def dns_apply(self, use_v6=False, verbose=False): calls.append(("apply", list(self.targets)))
            def dns_restore(self): calls.append(("restore",))

        orig = bypass.asyncio.start_server
        async def high_port_server(cb, host, port, *a, **k):          # 443/80/53 yerine yüksek portlar
            return await orig(cb, host, 0)
        class Dgram: pass
        args = mock.MagicMock(verbose=False)
        be = Fake()
        with mock.patch.object(bypass, "backend", return_value=be), \
             mock.patch.object(bypass.asyncio, "start_server", high_port_server), \
             mock.patch.object(bypass, "install_exit_hook"), \
             mock.patch.object(asyncio.get_running_loop().__class__, "create_datagram_endpoint",
                               new=mock.AsyncMock(return_value=(mock.MagicMock(), None))):
            opened = await bypass.start_full(args)
        self.assertIsNotNone(opened)
        self.assertEqual(calls[0], ("restore",))
        self.assertEqual(calls[1][0], "apply")
        self.assertIn("discord.com", calls[1][1])
        for o in opened:
            o.close()


class I18nTests(unittest.TestCase):
    def test_all_languages_have_same_keys(self):
        ref = set(i18n.STRINGS["en"])
        for lang in i18n.LANGS:
            self.assertEqual(set(i18n.STRINGS[lang]), ref, lang)

    def test_placeholders_match(self):
        import re
        for key in i18n.STRINGS["en"]:
            ph = set(re.findall(r"{(\w+)}", i18n.STRINGS["en"][key]))
            for lang in i18n.LANGS:
                self.assertEqual(set(re.findall(r"{(\w+)}", i18n.STRINGS[lang][key])), ph, (lang, key))


if __name__ == "__main__":
    unittest.main()
