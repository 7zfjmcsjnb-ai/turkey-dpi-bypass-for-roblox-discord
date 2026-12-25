"""Mobil çekirdek testleri (loopback; gerçek DPI/Android gerekmez)."""
import asyncio
import os
import socket
import struct
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bypass                       # noqa: E402
import bypass_mobile as bm          # noqa: E402
from tests.test_bypass import start_fake_dpi_server   # noqa: E402

os.environ.pop("BYPASS_MOBILE", None)   # içe aktarma ortamı sızdırır; diğer testleri etkilemesin
import platforms                       # noqa: E402
platforms._backend = None


def dns_query(name, qtype=1):
    q = b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\x00"
    return b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00" + q + struct.pack(">HH", qtype, 1)


def answers(resp):
    return struct.unpack(">H", resp[6:8])[0]


class FakeIpPoolTests(unittest.TestCase):
    def test_stable_mapping_lookup_and_range(self):
        p = bm.FakeIpPool()
        a = p.alloc("Discord.com")
        self.assertEqual(a, p.alloc("discord.com."))
        self.assertEqual(p.lookup(a), "discord.com")
        self.assertNotEqual(a, p.alloc("roblox.com"))
        import ipaddress
        self.assertIn(ipaddress.ip_address(a), ipaddress.ip_network(bm.FAKE_NET))
        self.assertNotIn(ipaddress.ip_address(a), ipaddress.ip_network("198.18.0.0/24"))   # ayrılmış blok

    def test_wraps_and_evicts_oldest(self):
        p = bm.FakeIpPool(capacity=3)
        ips = [p.alloc(f"h{i}.discord.com") for i in range(3)]
        again = p.alloc("h3.discord.com")
        self.assertEqual(again, ips[0])
        self.assertIsNone(p.lookup(ips[0]) if p.lookup(ips[0]) != "h3.discord.com" else None)
        self.assertEqual(len(p), 3)


class MobileServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.svc = bm.MobileService(delay=0.01)
        self.svc.args.frag_ports = set()
        self.port = await self.svc.start_async()

    async def asyncTearDown(self):
        await self.svc.stop_async()

    async def test_dns_target_gets_fake_ip_aaaa_empty_other_forwarded(self):
        r = await self.svc.handle_dns(dns_query("cdn.discord.com"))
        self.assertEqual(answers(r), 1)
        fake = socket.inet_ntoa(r[-4:])
        self.assertEqual(self.svc.pool.lookup(fake), "cdn.discord.com")
        r6 = await self.svc.handle_dns(dns_query("cdn.discord.com", 28))
        self.assertEqual(answers(r6), 0)
        with mock.patch.object(bypass, "forward_dns", new=mock.AsyncMock(return_value=b"FWD")) as fw:
            self.assertEqual(await self.svc.handle_dns(dns_query("example.org")), b"FWD")
            fw.assert_awaited_once()

    async def _socks_connect(self, ip, port):
        r, w = await asyncio.open_connection("127.0.0.1", self.port)
        w.write(b"\x05\x01\x00")
        self.assertEqual(await r.readexactly(2), b"\x05\x00")
        w.write(b"\x05\x01\x00\x01" + socket.inet_aton(ip) + struct.pack(">H", port))
        rep = await r.readexactly(10)
        return r, w, rep

    async def test_connect_to_non_fake_ip_is_refused(self):
        r, w, rep = await self._socks_connect("93.184.216.34", 443)
        self.assertEqual(rep[1], 2)
        w.close()

    async def test_connect_fake_ip_bypasses_fake_dpi(self):
        dpi = await start_fake_dpi_server()
        dpi_port = dpi.sockets[0].getsockname()[1]
        fake = self.svc.pool.alloc("discord.com")
        hello = bypass.make_client_hello("discord.com")
        with mock.patch.object(bypass, "resolve", new=mock.AsyncMock(return_value=["127.0.0.1"])):
            r, w, rep = await self._socks_connect(fake, dpi_port)
            self.assertEqual(rep[1], 0)
            w.write(hello)
            await w.drain()
            data = await asyncio.wait_for(r.read(64), 8)
            self.assertEqual(data, b"\x16\x03\x03\x00\x05OKDPI")
            w.close()
        dpi.close()

    async def test_sni_not_in_targets_is_dropped(self):
        fake = self.svc.pool.alloc("discord.com")
        r, w, rep = await self._socks_connect(fake, 9)
        self.assertEqual(rep[1], 0)
        w.write(bypass.make_client_hello("example.org"))
        await w.drain()
        self.assertEqual(await asyncio.wait_for(r.read(16), 5), b"")   # bağlantı kapatıldı
        w.close()

    async def test_udp_associate_dns_roundtrip(self):
        r, w = await asyncio.open_connection("127.0.0.1", self.port)
        w.write(b"\x05\x01\x00")
        await r.readexactly(2)
        w.write(b"\x05\x03\x00\x01\x00\x00\x00\x00\x00\x00")
        rep = await r.readexactly(10)
        self.assertEqual(rep[1], 0)
        uport = struct.unpack(">H", rep[8:10])[0]
        loop = asyncio.get_running_loop()
        fut = loop.create_future()

        class P(asyncio.DatagramProtocol):
            def datagram_received(self, data, addr):
                if not fut.done():
                    fut.set_result(data)

        tr, _ = await loop.create_datagram_endpoint(P, local_addr=("127.0.0.1", 0))
        tr.sendto(b"\x00\x00\x00\x01" + socket.inet_aton(bm.DNS_ADDR) + struct.pack(">H", 53)
                  + dns_query("gateway.discord.com"), ("127.0.0.1", uport))
        got = await asyncio.wait_for(fut, 5)
        self.assertEqual(got[:10], b"\x00\x00\x00\x01" + socket.inet_aton(bm.DNS_ADDR) + struct.pack(">H", 53))
        self.assertEqual(answers(got[10:]), 1)
        fake = socket.inet_ntoa(got[-4:])
        self.assertEqual(self.svc.pool.lookup(fake), "gateway.discord.com")
        tr.close()
        w.close()

    async def test_listeners_are_loopback_only(self):
        self.assertEqual(self.svc._tcp.sockets[0].getsockname()[0], "127.0.0.1")
        self.assertEqual(self.svc._udp.get_extra_info("sockname")[0], "127.0.0.1")


if __name__ == "__main__":
    unittest.main()
