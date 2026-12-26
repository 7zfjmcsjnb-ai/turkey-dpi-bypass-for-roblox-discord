"""Tüm siteler modu, yeniden başlatılabilir motor ve arayüzün ekran gerektirmeyen parçaları."""
import asyncio
import os
import queue
import shutil
import socket
import subprocess
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bypass                       # noqa: E402
import engine                       # noqa: E402
import gui                          # noqa: E402
from platforms import windows       # noqa: E402


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(predicate, timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return False


class EngineTests(unittest.TestCase):
    def args(self, port, **extra):
        return engine.make_args(port=port, no_system=True, no_mitm=True, **extra)

    def test_start_stop_twice_on_same_port_with_open_connection(self):
        port = free_port()
        e = engine.Engine()
        with mock.patch("builtins.print"):
            for all_sites in (False, True):
                self.assertTrue(e.start(self.args(port, all_sites=all_sites)))
                self.assertFalse(e.start(self.args(port)))          # ikinci kez başlatılamaz
                self.assertTrue(wait_for(lambda: e.state == engine.RUNNING))
                idle = socket.create_connection(("127.0.0.1", port), 2)   # açık bağlantı durdurmayı kilitlemesin
                e.stop()
                self.assertTrue(wait_for(lambda: e.state == engine.STOPPED, 5))
                e.join(5)
                idle.close()
                self.assertFalse(e.failed)

    def test_immediate_stop(self):
        e = engine.Engine()
        with mock.patch("builtins.print"):
            e.start(self.args(free_port()))
            e.stop()
            self.assertTrue(wait_for(lambda: e.state == engine.STOPPED, 5))

    def test_failed_start_is_reported(self):
        e = engine.Engine()
        with mock.patch("builtins.print"), mock.patch.object(bypass, "_bypass_already_running", return_value=True):
            e.start(self.args(free_port()))
            self.assertTrue(wait_for(lambda: e.state == engine.STOPPED, 5))
        self.assertTrue(e.failed)

    @unittest.skipIf(sys.platform == "win32", "sinyal/ayar davranışı POSIX'te sınanır")
    def test_system_proxy_is_restored_on_stop(self):
        calls = []

        class Fake:
            system_proxy_supported = True

            def set_pac(self, value):
                calls.append(value)
                return None

            def restore_saved_pac(self):
                pass

            def install_console_hooks(self, fn):
                pass

        e = engine.Engine()
        with mock.patch("builtins.print"), mock.patch.object(bypass, "backend", return_value=Fake()):
            e.start(engine.make_args(port=free_port(), no_mitm=True))
            self.assertTrue(wait_for(lambda: e.state == engine.RUNNING))
            e.stop()
            self.assertTrue(wait_for(lambda: e.state == engine.STOPPED, 5))
        self.assertIn("/proxy.pac?v=", calls[0])
        self.assertEqual(calls[-1], None)


class AllSitesProxyTests(unittest.IsolatedAsyncioTestCase):
    async def test_connect_falls_back_to_direct_when_no_method_works(self):
        async def server(r, w):
            data = await r.read(65536)
            w.write(b"PLAIN:" + data[:1])
            await w.drain()
            w.close()

        upstream = await asyncio.start_server(server, "127.0.0.1", 0)
        uport = upstream.sockets[0].getsockname()[1]
        args = engine.make_args(all_sites=True, frag_ports={uport})
        proxy = await asyncio.start_server(lambda r, w: bypass.handle(r, w, args), "127.0.0.1", 0)
        hello = bypass.make_client_hello("example.org")

        async def no_method(*a, **k):
            return None

        with mock.patch.object(bypass, "resolve", return_value=["127.0.0.1"]), \
             mock.patch.object(bypass, "connect_with_strategies", no_method):
            r, w = await asyncio.open_connection("127.0.0.1", proxy.sockets[0].getsockname()[1])
            w.write(f"CONNECT example.org:{uport} HTTP/1.1\r\n\r\n".encode())
            await r.readuntil(b"\r\n\r\n")
            w.write(hello)
            self.assertEqual(await asyncio.wait_for(r.read(7), 5), b"PLAIN:\x16")
            w.close()
        proxy.close()
        upstream.close()

    async def test_short_method_list_only_for_non_targets(self):
        async def run(host, all_sites):
            tried = []

            async def fake(ip, port, rec, strat, delay):
                tried.append(strat["name"])
                return None, None, None, "x"

            with mock.patch.object(bypass, "attempt", fake), mock.patch("builtins.print"), \
                 mock.patch.dict(bypass._win, clear=True):
                await bypass.connect_with_strategies(host, ["1.1.1.1"], 443, b"",
                                                     engine.make_args(all_sites=all_sites))
            return tried

        self.assertEqual(len(await run("example.org", True)), 5)
        self.assertEqual(len(await run("discord.com", True)), 8)
        self.assertEqual(len(await run("example.org", False)), 8)


class PacTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node yok")
    def test_all_sites_pac_routing(self):
        script = bypass.make_pac(8080, True) + """
function isPlainHostName(h){return h.indexOf('.')<0}
var hosts=['example.org','10.example.com','8.8.8.8','localhost','nas','printer.local',
           '192.168.1.1','10.0.0.5','172.20.1.1','172.32.1.1','127.0.0.1','100.64.0.1'];
console.log(hosts.map(function(h){return FindProxyForURL('',h)=='DIRECT'?'D':'P'}).join(''));
"""
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=20)
        self.assertEqual(out.stdout.strip(), "PPPDDDDDDPDD", out.stderr)


class GuiHelperTests(unittest.TestCase):
    def test_single_instance_shows_existing_window(self):
        shown = queue.Queue()
        port = free_port()
        first, server = gui.claim_single_instance(lambda: shown.put(1), port)
        self.assertTrue(first)
        second, _ = gui.claim_single_instance(lambda: None, port)
        self.assertFalse(second)
        self.assertEqual(shown.get(timeout=2), 1)
        server.close()

    def test_guard_script_quotes_names_and_drops_bad_servers(self):
        script = windows._guard_script([{"Index": 8, "Name": "Ali's Wi-Fi", "Static": "8.8.8.8;calc", "Static6": ""},
                                        {"Index": 9, "Static": "1.1.1.1"}])
        self.assertIn("-InterfaceAlias 'Ali''s Wi-Fi'", script)
        self.assertNotIn("calc", script)
        self.assertIn("-InterfaceIndex 9 -ServerAddresses ('1.1.1.1')", script)
        self.assertIn("Unregister-ScheduledTask", script)
        self.assertNotIn('"', script)


if __name__ == "__main__":
    unittest.main()
