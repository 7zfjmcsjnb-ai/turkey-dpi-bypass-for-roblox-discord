#!/usr/bin/env python3
"""
İnternet veya gerçek Vodafone hattı olmadan çalışan yerel döngü (loopback) testleri:
  1) Sahte DPI sunucusu (tek parça SNI görünce bağlantıyı kesen, bölünmüş ClientHello'da yanıt veren)
  2) HTTP CONNECT proxy + /proxy.pac testi
  3) Şeffaf 443 dinleyici + yerel UDP/TCP DNS testi
  4) Sahte PowerShell ile SplitWire-TUN + Türkçe bağdaştırıcı adı yedekle/geri al testi
"""
import asyncio
import json
import os
import socket
import ssl
import struct
import sys
import tempfile
import time
import unittest
from unittest import mock

import bypass
from platforms import windows as winplat


async def start_fake_dpi_server():
    """İlk okumada SNI'nin tamamını tek TLS kaydında görürse bağlantıyı keser, bölünmüşse ServerHello döner."""
    async def client(r, w):
        aborted = False
        try:
            first = await asyncio.wait_for(r.read(4096), 3)
            if not first:
                return
            if first[0] == 0x16 and len(first) > 10 and b"discord.com" in first:
                ln = struct.unpack(">H", first[3:5])[0]
                if len(first) >= 5 + ln:
                    sock = w.get_extra_info("socket")
                    if sock is not None:
                        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                    tr = getattr(w, "transport", None)
                    if tr is not None:
                        tr.abort()
                        aborted = True
                    else:
                        w.close()
                    return
            w.write(b"\x16\x03\x03\x00\x05OKDPI")
            await w.drain()
        except Exception:
            pass
        finally:
            if not aborted:
                try:
                    w.close()
                except Exception:
                    pass

    return await asyncio.start_server(client, "127.0.0.1", 0)


class LocalBypassTests(unittest.IsolatedAsyncioTestCase):
    async def test_fake_dpi_bypass_and_proxy(self):
        dpi = await start_fake_dpi_server()
        dpi_port = dpi.sockets[0].getsockname()[1]
        hello = bypass.make_client_hello("discord.com")

        args = mock.MagicMock()
        args.profile = "auto"
        args.strategy = "auto"
        args.delay = 0.01
        args.verbose = False
        args.frag_ports = {dpi_port}
        args.port = 0

        # 1) plain başarısız (RST veya FIN), tlsrec-tcp1 başarılı olmalı
        sr_fail, _, _, why = await bypass.attempt("127.0.0.1", dpi_port, hello, bypass.STRAT["plain"], 0.01)
        self.assertIsNone(sr_fail)
        self.assertIn(why, ("bağlantı sıfırlandı (RST)", "bağlantı kapandı"))

        sr, sw, data, why = await bypass.attempt("127.0.0.1", dpi_port, hello, bypass.STRAT["tlsrec-tcp1"], 0.01)
        self.assertIsNotNone(sr, why)
        self.assertEqual(data, b"\x16\x03\x03\x00\x05OKDPI")
        sw.close()

        # 2) HTTP CONNECT proxy + /proxy.pac testi
        proxy = await asyncio.start_server(lambda r, w: bypass.handle(r, w, args), "127.0.0.1", 0)
        pport = proxy.sockets[0].getsockname()[1]
        args.port = pport
        with mock.patch.object(bypass, "resolve", return_value=["127.0.0.1"]):
            r, w = await asyncio.open_connection("127.0.0.1", pport)
            w.write(b"GET /proxy.pac HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
            await w.drain()
            pac_resp = await r.read(4096)
            self.assertIn(b"PROXY 127.0.0.1:", pac_resp)
            w.close()

            r, w = await asyncio.open_connection("127.0.0.1", pport)
            w.write(f"CONNECT discord.com:{dpi_port} HTTP/1.1\r\nHost: discord.com\r\n\r\n".encode())
            await w.drain()
            est = await r.readuntil(b"\r\n\r\n")
            self.assertIn(b"200 Connection Established", est)
            w.write(hello)
            await w.drain()
            out = await r.readexactly(10)
            self.assertEqual(out, b"\x16\x03\x03\x00\x05OKDPI")
            w.close()

        proxy.close()
        await proxy.wait_closed()
        dpi.close()
        await dpi.wait_closed()

    async def test_plain_http_proxy_forward(self):
        seen = {}

        async def origin_cb(r, w):
            seen["req"] = await r.readuntil(b"\r\n\r\n")
            w.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nOK")
            await w.drain()
            w.close()

        origin = await asyncio.start_server(origin_cb, "127.0.0.1", 0)
        oport = origin.sockets[0].getsockname()[1]
        args = mock.MagicMock()
        args.verbose = False
        args.port = 0
        proxy = await asyncio.start_server(lambda r, w: bypass.handle(r, w, args), "127.0.0.1", 0)
        pport = proxy.sockets[0].getsockname()[1]
        args.port = pport
        with mock.patch.object(bypass, "resolve", return_value=["127.0.0.1"]):
            r, w = await asyncio.open_connection("127.0.0.1", pport)
            req = (f"GET http://updates.discord.com:{oport}/ping?a=1 HTTP/1.1\r\n"
                   f"Host: updates.discord.com:{oport}\r\n"
                   "Proxy-Connection: keep-alive\r\n\r\n").encode()
            w.write(req)
            await w.drain()
            resp = await r.read(4096)
            w.close()
        self.assertTrue(resp.startswith(b"HTTP/1.1 200 OK"))
        self.assertTrue(resp.endswith(b"OK"))
        self.assertIn(b"GET /ping?a=1 HTTP/1.1\r\n", seen["req"])
        self.assertNotIn(b"Proxy-Connection", seen["req"])
        proxy.close()
        await proxy.wait_closed()
        origin.close()
        await origin.wait_closed()

    async def test_multi_record_and_transparent_client_hello(self):
        dpi = await start_fake_dpi_server()
        dpi_port = dpi.sockets[0].getsockname()[1]
        hello = bypass.make_client_hello("updates.discord.com")
        rec1, rec2 = bypass.tls_split(hello, [40])
        self.assertEqual(rec1[0], 0x16)
        self.assertEqual(rec2[0], 0x16)

        args = mock.MagicMock()
        args.profile = "vodafone"
        args.strategy = "tlsrec-tcp1"
        args.delay = 0.01
        args.verbose = False
        srv = await asyncio.start_server(
            lambda r, w: bypass.handle_transparent(r, w, args, dpi_port), "127.0.0.1", 0)
        sport = srv.sockets[0].getsockname()[1]
        with mock.patch.object(bypass, "resolve", return_value=["127.0.0.1"]):
            r, w = await asyncio.open_connection("127.0.0.1", sport)
            w.write(rec1 + rec2)
            await w.drain()
            out = await r.readexactly(10)
            self.assertEqual(out, b"\x16\x03\x03\x00\x05OKDPI")
            w.close()
        srv.close()
        await srv.wait_closed()
        dpi.close()
        await dpi.wait_closed()

    async def test_forced_strategy_rotates_ips(self):
        args = mock.MagicMock()
        args.strategy = "tlsrec-tcp1"
        args.profile = "vodafone"
        args.delay = 0.0
        args.verbose = False
        tried = []

        async def fake_attempt(ip, port, rec, strat, delay):
            tried.append((ip, strat["name"]))
            if ip == "1.1.1.1":
                return None, None, None, "zaman aşımı"
            return object(), mock.MagicMock(), b"OK", None

        with mock.patch.object(bypass, "attempt", side_effect=fake_attempt):
            res = await bypass.connect_with_strategies(
                "updates.discord.com", ["1.1.1.1", "2.2.2.2", "3.3.3.3"], 443, b"\x16", args)
        self.assertIsNotNone(res)
        self.assertEqual(tried, [("1.1.1.1", "tlsrec-tcp1"), ("2.2.2.2", "tlsrec-tcp1")])

    async def test_relay_cancels_on_peer_reset(self):
        class HangingReader:
            async def read(self, n):
                await asyncio.sleep(30)
                return b""

        class ResetReader:
            async def read(self, n):
                raise ConnectionResetError("reset")

        class DummyWriter:
            def write(self, data):
                pass
            async def drain(self):
                pass
            def can_write_eof(self):
                return False

        t0 = time.monotonic()
        info = await asyncio.wait_for(
            bypass.relay(HangingReader(), DummyWriter(), ResetReader(), DummyWriter(), half_close_timeout=5),
            timeout=1.0,
        )
        self.assertLess(time.monotonic() - t0, 1.0)
        self.assertIn("sunucu ConnectionResetError", info)

    async def test_attempt_rejects_tls_alert(self):
        async def alert_srv(r, w):
            await r.read(4096)
            w.write(b"\x15\x03\x03\x00\x02\x02\x32")
            await w.drain()
            w.close()

        srv = await asyncio.start_server(alert_srv, "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        hello = bypass.make_client_hello("updates.discord.com")
        sr, _, _, why = await bypass.attempt("127.0.0.1", port, hello, bypass.STRAT["plain"], 0.0)
        self.assertIsNone(sr)
        self.assertIn("TLS uyarısı", why)
        self.assertIn("desc=50", why)
        srv.close()
        await srv.wait_closed()

    async def test_tls12_flight_helper(self):
        ch12 = bypass.make_client_hello_tls12("updates.discord.com")
        self.assertEqual(ch12[0], 0x16)
        self.assertIsNotNone(bypass.find_sni(ch12))
        self.assertFalse(bypass._has_server_hello_done(b"\x16\x03\x03\x00\x05\x02\x00\x00\x01\x00"))
        self.assertTrue(bypass._has_server_hello_done(
            b"\x16\x03\x03\x00\x04\x0e\x00\x00\x00"
        ))

    async def test_doh_no_answer_and_stale_pool_and_targets(self):
        for host in ("updates.discord.com", "dl.discordapp.net", "stable.dl2.discordapp.net",
                     "realtime-signalr.roblox.com"):
            self.assertTrue(bypass.is_target(host), host)

        # JSON NXDOMAIN / empty NOERROR must short-circuit backup providers
        with mock.patch.object(bypass, "_doh_get", return_value=b'{"Status": 3}') as mg:
            ips = await bypass.doh_lookup("nonexistent.invalid")
            self.assertEqual(ips, [])
            self.assertEqual(mg.call_count, 2)

        # Stale pooled connection must be closed and replaced
        stale_conn = mock.MagicMock()
        fresh_conn = mock.MagicMock()
        fresh_resp = mock.MagicMock()
        fresh_resp.status = 200
        fresh_resp.will_close = True
        fresh_resp.read.return_value = b'{"Status": 0}'
        fresh_conn.getresponse.return_value = fresh_resp
        with bypass._pool_lock:
            bypass._conn_pool[("8.8.8.8", 443)].clear()
            bypass._conn_pool[("8.8.8.8", 443)].append((stale_conn, time.monotonic() - 999))
        with mock.patch("http.client.HTTPSConnection", return_value=fresh_conn):
            body = bypass._doh_get("https://8.8.8.8/resolve", "name=a&type=A", "application/dns-json")
        self.assertEqual(body, b'{"Status": 0}')
        stale_conn.close.assert_called_once()
        fresh_conn.request.assert_called_once()

    async def test_dns_udp_and_tcp_local_target(self):
        q = bypass._dns_query("discord.com")
        resp = await bypass.build_dns_response(q, "127.0.10.1", verbose=False)
        self.assertEqual(bypass._dns_parse_a(resp), ["127.0.10.1"])

        srv = await asyncio.start_server(
            lambda r, w: bypass.handle_dns_tcp(r, w, "127.0.0.1", False), "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        r, w = await asyncio.open_connection("127.0.0.1", port)
        w.write(struct.pack(">H", len(q)) + q)
        await w.drain()
        ln = struct.unpack(">H", await r.readexactly(2))[0]
        ans = await r.readexactly(ln)
        self.assertEqual(bypass._dns_parse_a(ans), ["127.0.0.1"])
        w.close()
        srv.close()
        await srv.wait_closed()

    def test_fake_powershell_dns_apply_and_restore(self):
        fake_ps_out = json.dumps({
            "Adapters": [
                {"Index": 51, "Name": "SplitWire-TUN", "Desc": "Wintun Userspace Tunnel",
                 "Virtual": False, "IfType": 53, "Static": "172.19.0.2", "Static6": ""},
                {"Index": 8, "Name": "Wi-Fi Bağlantısı", "Desc": "Intel Wi-Fi 6",
                 "Virtual": False, "IfType": 71, "Static": "8.8.8.8", "Static6": "2001:4860:4860::8888"},
            ],
            "Nrpt": [],
            "AutoDoh": 0,
        })
        calls = []

        def fake_ps(script, timeout=40):
            calls.append(script)
            m = mock.MagicMock()
            m.returncode = 0
            m.stderr = ""
            m.stdout = fake_ps_out if "ConvertTo-Json" in script else ""
            return m

        with tempfile.TemporaryDirectory() as td:
            bkp = os.path.join(td, "dns_backup.json")
            with mock.patch.object(winplat, "BACKUP", bkp), \
                 mock.patch.object(winplat, "_ps", side_effect=fake_ps), \
                 mock.patch("subprocess.run"):
                winplat.dns_apply(use_v6=False)
                with open(bkp, encoding="utf-8") as f:
                    saved = json.load(f)
                self.assertEqual([a["Index"] for a in saved], [8])
                self.assertIn("Set-DnsClientServerAddress -InterfaceIndex 8", calls[-1])

                winplat.dns_restore()
                self.assertFalse(os.path.exists(bkp))
                self.assertIn("2001:4860:4860::8888", calls[-1])



class Tls12BridgeTests(unittest.IsolatedAsyncioTestCase):
    """TLS 1.2 istemci -> araç (yerel sonlandırma) -> TLS 1.3 sunucu (parçalanmış ClientHello)."""

    async def asyncSetUp(self):
        self.up_ctx, _, _, self.up_pem = bypass.mitm_build_ctx()
        self.m_ctx, _, _, self.m_pem = bypass.mitm_build_ctx()
        bypass._mitm["ctx"] = self.m_ctx
        bypass._UPSTREAM_CTX = ssl.create_default_context(cadata=self.up_pem.decode())
        bypass._mitm_seen.clear()
        self.seen = {}

        async def origin(r, w):
            try:
                self.seen["req"] = await r.readuntil(b"\r\n\r\n")
                self.seen["ver"] = w.get_extra_info("ssl_object").version()
                w.write(b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\nConnection: close\r\n\r\nhello")
                await w.drain()
            finally:
                w.close()

        self.origin = await asyncio.start_server(origin, "127.0.0.1", 0, ssl=self.up_ctx)
        self.oport = self.origin.sockets[0].getsockname()[1]
        self.args = mock.MagicMock()
        self.args.profile = "vodafone"
        self.args.strategy = "tlsrec-tcp1"
        self.args.delay = 0.0
        self.args.verbose = False
        self.args.frag_ports = {self.oport}
        self.args.port = 0

    async def asyncTearDown(self):
        bypass._mitm["ctx"] = None
        bypass._UPSTREAM_CTX = None
        self.origin.close()
        await self.origin.wait_closed()

    def client_ctx(self):
        c = ssl.create_default_context(cadata=self.m_pem.decode())
        c.maximum_version = ssl.TLSVersion.TLSv1_2
        return c

    async def read_until(self, r, needle):
        buf = b""
        while needle not in buf:
            chunk = await asyncio.wait_for(r.read(65536), 5)
            if not chunk:
                break
            buf += chunk
        return buf

    def test_detect_tls13_and_scope(self):
        self.assertTrue(bypass.client_hello_offers_tls13(bypass.make_client_hello("updates.discord.com")))
        ch12 = bypass.make_client_hello_tls12("updates.discord.com")
        self.assertFalse(bypass.client_hello_offers_tls13(ch12))
        self.assertTrue(bypass.mitm_wants("updates.discord.com", ch12))
        self.assertTrue(bypass.mitm_wants("stable.dl2.discordapp.net", ch12))
        self.assertFalse(bypass.mitm_wants("roblox.com", ch12))
        self.assertFalse(bypass.mitm_wants("updates.discord.com", bypass.make_client_hello("updates.discord.com")))
        self.assertFalse(bypass.mitm_wants("evil.com", ch12))
        bypass._mitm["ctx"] = None
        self.assertFalse(bypass.mitm_wants("updates.discord.com", ch12))

    async def test_transparent_tls12_bridged_to_tls13(self):
        srv = await asyncio.start_server(
            lambda r, w: bypass.handle_transparent(r, w, self.args, self.oport), "127.0.0.1", 0)
        sport = srv.sockets[0].getsockname()[1]
        with mock.patch.object(bypass, "resolve", return_value=["127.0.0.1"]):
            r, w = await asyncio.open_connection(
                "127.0.0.1", sport, ssl=self.client_ctx(), server_hostname="updates.discord.com")
            self.assertEqual(w.get_extra_info("ssl_object").version(), "TLSv1.2")
            w.write(b"GET /x HTTP/1.1\r\nHost: updates.discord.com\r\n\r\n")
            await w.drain()
            resp = await self.read_until(r, b"hello")
            w.close()
        srv.close()
        await srv.wait_closed()
        self.assertIn(b"200 OK", resp)
        self.assertTrue(resp.endswith(b"hello"))
        self.assertIn(b"GET /x HTTP/1.1", self.seen["req"])
        self.assertEqual(self.seen["ver"], "TLSv1.3")

    @unittest.skipIf(sys.version_info < (3, 11), "StreamWriter.start_tls Python 3.11+ gerektirir")
    async def test_connect_proxy_tls12_bridged_to_tls13(self):
        proxy = await asyncio.start_server(lambda r, w: bypass.handle(r, w, self.args), "127.0.0.1", 0)
        pport = proxy.sockets[0].getsockname()[1]
        self.args.port = pport
        with mock.patch.object(bypass, "resolve", return_value=["127.0.0.1"]):
            r, w = await asyncio.open_connection("127.0.0.1", pport)
            w.write(f"CONNECT updates.discord.com:{self.oport} HTTP/1.1\r\nHost: updates.discord.com\r\n\r\n".encode())
            await w.drain()
            await r.readuntil(b"\r\n\r\n")
            await w.start_tls(self.client_ctx(), server_hostname="updates.discord.com")
            w.write(b"GET /y HTTP/1.1\r\nHost: updates.discord.com\r\n\r\n")
            await w.drain()
            resp = await self.read_until(r, b"hello")
            w.close()
        proxy.close()
        await proxy.wait_closed()
        self.assertTrue(resp.endswith(b"hello"))
        self.assertEqual(self.seen["ver"], "TLSv1.3")

    async def test_tls13_client_not_bridged(self):
        """TLS 1.3 teklif eden istemci eski (parçalama) yoldan geçmeli; köprüye girmemeli."""
        srv = await asyncio.start_server(
            lambda r, w: bypass.handle_transparent(r, w, self.args, self.oport), "127.0.0.1", 0)
        sport = srv.sockets[0].getsockname()[1]
        ctx13 = ssl.create_default_context(cadata=self.up_pem.decode())   # gerçek sunucu sertifikasına güvenir
        with mock.patch.object(bypass, "resolve", return_value=["127.0.0.1"]):
            r, w = await asyncio.open_connection(
                "127.0.0.1", sport, ssl=ctx13, server_hostname="updates.discord.com")
            self.assertEqual(w.get_extra_info("ssl_object").version(), "TLSv1.3")
            w.write(b"GET /z HTTP/1.1\r\nHost: updates.discord.com\r\n\r\n")
            await w.drain()
            resp = await self.read_until(r, b"hello")
            w.close()
        srv.close()
        await srv.wait_closed()
        self.assertTrue(resp.endswith(b"hello"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
