"""Mobil (Android) için çekirdek giriş noktası: sahte-IP DNS + yerel SOCKS5 (TCP CONNECT + UDP ASSOCIATE).

Akış (Android VpnService + tun2socks benzeri katman):
  uygulama -> DNS sorgusu (198.18.0.2:53, tün içinde) -> tun2socks -> SOCKS5 UDP ASSOCIATE -> burası
     * hedef alan adı (Discord/Roblox)  -> 198.18.x.x sahte IP döner (AAAA: boş cevap)
     * diğer alan adları                 -> çekirdeğin forward_dns'i (DoH, yedek UDP) ile iletilir
  uygulama -> TCP 198.18.x.x:443 -> tun2socks -> SOCKS5 CONNECT -> burası
     * ClientHello okunur, SNI ile gerçek IP DoH ile çözülür, çekirdekteki bölme stratejileriyle bağlanılır.

Güvenlik: yalnızca 127.0.0.1'e bağlanır; yalnızca sahte-IP havuzundaki (hedef alan adlarına ait) hedeflere
CONNECT kabul edilir, yani açık bir proxy DEĞİLDİR. Telemetri yoktur; ayrıntılı çıktı (alan adları dahil)
varsayılan olarak kapalıdır. TLS 1.2 köprüsü (MITM) mobilde bilerek kullanılmaz.
"""
import asyncio
import collections
import ipaddress
import os
import socket
import struct
import threading
import time
import types

os.environ.setdefault("BYPASS_MOBILE", "1")   # platform katmanı: sistem ayarlarına dokunma

import bypass  # noqa: E402

FAKE_NET = "198.18.0.0/15"          # RFC 2544 kıyaslama aralığı: genel internette yönlendirilmez
TUN_ADDR = "198.18.0.1"
DNS_ADDR = "198.18.0.2"
_RESERVED = 256                      # ilk /24: tün adresi, DNS vb. için ayrılmış


class FakeIpPool:
    """alan adı <-> sahte IP eşlemesi. Dolunca en eski eşlemenin IP'si yeniden kullanılır."""

    def __init__(self, network=FAKE_NET, reserved=_RESERVED, capacity=None):
        net = ipaddress.ip_network(network)
        self._base = int(net.network_address) + reserved
        size = net.num_addresses - reserved - 1
        self._size = min(size, capacity) if capacity else size
        self._by_name = collections.OrderedDict()
        self._by_ip = {}
        self._next = 0

    def alloc(self, name):
        name = name.rstrip(".").lower()
        ip = self._by_name.get(name)
        if ip is not None:
            self._by_name.move_to_end(name)
            return ip
        ip = str(ipaddress.ip_address(self._base + self._next % self._size))
        self._next += 1
        old = self._by_ip.pop(ip, None)
        if old is not None:
            self._by_name.pop(old, None)
        self._by_name[name] = ip
        self._by_ip[ip] = name
        return ip

    def lookup(self, ip):
        return self._by_ip.get(ip)

    def __len__(self):
        return len(self._by_name)


def _quiet_core():
    """Çekirdeğin tanı çıktısı (alan adları içerir) mobilde varsayılan olarak susturulur."""
    bypass.print = lambda *a, **k: None


def _unquiet_core():
    bypass.__dict__.pop("print", None)


async def _read(reader, n):
    return await asyncio.wait_for(reader.readexactly(n), 10)


class MobileService:
    def __init__(self, verbose=False, profile="auto", strategy="auto", delay=0.02):
        self.args = types.SimpleNamespace(profile=profile, strategy=strategy, delay=delay,
                                          verbose=verbose, frag_ports={443}, port=0)
        self.pool = FakeIpPool()
        self.verbose = verbose
        self._tcp = None
        self._udp = None
        self.socks_port = 0
        self._loop = None
        self._thread = None
        self._ready = threading.Event()
        self._stopping = None
        self._error = None
        self._tasks = set()             # çalışan görevlere güçlü referans (GC'ye karşı + temiz kapanış)

    def _track(self, task):
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # ------------------------------------------------------------------ DNS
    async def handle_dns(self, data):
        """Ham DNS sorgusu -> ham yanıt (veya None)."""
        if len(data) < 17:
            return None
        name, qtype, qend = bypass.parse_question(data)
        if bypass.is_target(name):
            ip = self.pool.alloc(name) if qtype == 1 else "0.0.0.0"
            return bypass.local_answer(data, qtype, qend, ip)
        return await bypass.forward_dns(data)

    # ------------------------------------------------------------------ SOCKS5
    @staticmethod
    def _reply(code, addr="0.0.0.0", port=0):
        return b"\x05" + bytes([code]) + b"\x00\x01" + socket.inet_aton(addr) + struct.pack(">H", port)

    async def _socks(self, cr, cw):
        self._track(asyncio.current_task())
        try:
            hdr = await _read(cr, 2)
            if hdr[0] != 5:
                return
            await _read(cr, hdr[1])
            cw.write(b"\x05\x00")
            ver, cmd, _rsv, atyp = await _read(cr, 4)
            if ver != 5:
                return
            if atyp == 1:
                dst = socket.inet_ntoa(await _read(cr, 4))
            elif atyp == 3:
                n = (await _read(cr, 1))[0]
                dst = (await _read(cr, n)).decode("ascii", "ignore").lower()
            else:
                cw.write(self._reply(8))      # adres türü desteklenmiyor (IPv6 vb.)
                await cw.drain()
                return
            port = struct.unpack(">H", await _read(cr, 2))[0]
            if cmd == 3:                       # UDP ASSOCIATE
                cw.write(self._reply(0, "127.0.0.1", self._udp_port()))
                await cw.drain()
                while await cr.read(1024):     # ilişki, TCP kontrol bağlantısı açık kaldıkça sürer
                    pass
                return
            if cmd != 1:
                cw.write(self._reply(7))
                await cw.drain()
                return
            domain = self.pool.lookup(dst) if atyp == 1 else dst
            if not domain or not bypass.is_target(domain):
                cw.write(self._reply(2))       # kurallarca izin verilmiyor: açık proxy olma
                await cw.drain()
                return
            cw.write(self._reply(0))
            await cw.drain()
            if port == 80:
                await self._http(cr, cw, domain)
            else:
                await self._tls(cr, cw, domain, port)
        except (Exception, asyncio.CancelledError):
            pass
        finally:
            try:
                cw.close()
            except Exception:
                pass

    async def _tls(self, cr, cw, mapped, port):
        sw = None
        up, dn = [0], [0]
        try:
            rec, is_tls = await bypass.read_tls_client_hello(cr, timeout=15)
            if not is_tls or rec[0] != 0x16 or len(rec) <= 5:
                return
            s = bypass.find_sni(rec)
            host = rec[s[0]:s[0] + s[1]].decode("ascii", "ignore").lower() if s else mapped
            if not bypass.is_target(host):
                return
            ips = await bypass.resolve(host)
            if not ips:
                return
            up[0] += len(rec)
            res = await bypass.connect_with_strategies(host, ips, port, rec, self.args, meta={})
            if res is None:
                return
            sr, sw, data = res
            cw.write(data)
            await cw.drain()
            await bypass.relay(cr, cw, sr, sw, up, dn)
        finally:
            if sw is not None:
                try:
                    sw.close()
                except Exception:
                    pass

    async def _http(self, cr, cw, mapped):
        sw = None
        try:
            head = await asyncio.wait_for(cr.readuntil(b"\r\n\r\n"), 10)
            host = mapped
            for line in head.split(b"\r\n")[1:]:
                if line.lower().startswith(b"host:"):
                    host = line.split(b":", 1)[1].strip().decode("ascii", "ignore").split(":", 1)[0].lower()
                    break
            if not bypass.is_target(host):
                return
            ips = await bypass.resolve(host)
            if not ips:
                return
            sr, sw = await bypass.open_any(ips, 80)
            if sw is None:
                return
            sw.write(head)
            await sw.drain()
            await bypass.relay(cr, cw, sr, sw)
        finally:
            if sw is not None:
                try:
                    sw.close()
                except Exception:
                    pass

    # ------------------------------------------------------------------ SOCKS5 UDP (yalnızca DNS)
    def _udp_port(self):
        return self._udp.get_extra_info("sockname")[1]

    def _udp_datagram(self, data, addr):
        self._track(asyncio.get_running_loop().create_task(self._udp_answer(data, addr)))

    async def _udp_answer(self, data, addr):
        try:
            if addr[0] != "127.0.0.1" or len(data) < 10 or data[2] != 0 or data[3] != 1:
                return                              # yalnızca yerel, parçasız, IPv4 hedefli
            dst = socket.inet_ntoa(data[4:8])
            dport = struct.unpack(">H", data[8:10])[0]
            if dst != DNS_ADDR or dport != 53:
                return                              # UDP (ses/oyun) kapsam dışı
            resp = await self.handle_dns(data[10:])
            if resp:
                self._udp.sendto(b"\x00\x00\x00\x01" + data[4:10] + resp, addr)
        except Exception:
            pass

    # ------------------------------------------------------------------ yaşam döngüsü
    async def start_async(self):
        loop = asyncio.get_running_loop()
        self._tcp = await asyncio.start_server(self._socks, "127.0.0.1", self.socks_port)
        self.socks_port = self._tcp.sockets[0].getsockname()[1]
        svc = self

        class _P(asyncio.DatagramProtocol):
            def datagram_received(self, data, addr):
                svc._udp_datagram(data, addr)

        self._udp, _ = await loop.create_datagram_endpoint(_P, local_addr=("127.0.0.1", 0))
        return self.socks_port

    async def stop_async(self):
        if self._tcp is not None:
            self._tcp.close()
        if self._udp is not None:
            self._udp.close()
        tasks = [t for t in self._tasks if t is not asyncio.current_task()]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    # Chaquopy/Kotlin tarafı için eşzamanlı sarmalayıcı
    def start(self):
        if self.verbose:
            _unquiet_core()
        else:
            _quiet_core()

        async def main():
            self._stopping = asyncio.Event()
            await self.start_async()
            self._ready.set()
            await self._stopping.wait()
            await self.stop_async()

        def runner():
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            try:
                self._loop.run_until_complete(main())
            except Exception as e:
                self._error = e
            finally:
                self._ready.set()       # hata durumunda 15 sn bekletme
                self._loop.close()

        self._thread = threading.Thread(target=runner, name="bypass-core", daemon=True)
        self._thread.start()
        if not self._ready.wait(15) or self._error is not None:
            self.stop()
            raise RuntimeError(f"çekirdek başlatılamadı: {self._error}")
        return self.socks_port

    def stop(self):
        if self._loop is not None and self._stopping is not None and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._stopping.set)
        if self._thread is not None:
            self._thread.join(5)
        _unquiet_core()


_service = None
_service_lock = threading.Lock()


def start(verbose=False, profile="auto"):
    """Kotlin'den çağrılır: SOCKS5 portunu döndürür."""
    global _service
    with _service_lock:
        if _service is None:
            service = MobileService(verbose=bool(verbose), profile=profile)
            service.start()
            _service = service          # yalnızca başarılı başlatmada sakla
        return _service.socks_port


def stop():
    global _service
    with _service_lock:
        if _service is not None:
            _service.stop()
            _service = None
