#!/usr/bin/env python3
"""
Discord & Roblox erişim engeli aşıcı (Türkiye) - v2.6
----------------------------------------------------
Sadece Python 3.8+ standart kütüphanesi. Ek paket gerekmez.

Kullanım:
  python bypass.py                  # proxy'yi başlat (varsayılan: auto)
  python bypass.py --profile vodafone
  python bypass.py --full --profile vodafone   # tam mod (yönetici gerekir)
  python bypass.py --test           # hattında hangi yöntem çalışıyor, göster
  python bypass.py --restore        # DNS yedekten geri yükle (+ geçici sertifikayı sil)
"""
import argparse
import asyncio
import atexit
import base64
import collections
import concurrent.futures
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

import platforms
from platforms.base import atomic_write_json
from i18n import t as _tr

TARGETS = [
    "discord.com", "discord.gg", "discordapp.com", "discordapp.net",
    "discord.media", "discordcdn.com", "discordstatus.com", "discordsays.com",
    "discord.dev", "dis.gd", "discord.co", "discord.new", "discord.gift", "discord.gifts",
    "roblox.com", "rbxcdn.com", "robloxlabs.com", "rbxtrk.com", "rbxinfra.net",
]

DOH = [
    ("https://8.8.8.8/resolve", "json"),
    ("https://1.1.1.1/dns-query", "json"),
    ("https://8.8.4.4/resolve", "json"),
    ("https://1.0.0.1/dns-query", "json"),
    ("https://208.67.222.222/dns-query", "wire"),
    ("https://94.140.14.14/dns-query", "wire"),
]

DOH_WIRE = [
    "https://8.8.8.8/dns-query",
    "https://1.1.1.1/dns-query",
    "https://8.8.4.4/dns-query",
    "https://1.0.0.1/dns-query",
    "https://208.67.222.222/dns-query",
    "https://94.140.14.14/dns-query",
]

BLOCK_IPS = {"195.175.254.2"}
_NO_ANSWER = object()

_cache = {}
_ssl_ctx = ssl.create_default_context()
_dns_executor = concurrent.futures.ThreadPoolExecutor(max_workers=32, thread_name_prefix="doh")
_doh_state_lock = threading.Lock()
_doh_fails = {}      # url -> ardışık hata sayısı
_doh_cooldown = {}   # url -> timestamp
_pool_lock = threading.Lock()
_conn_pool = collections.defaultdict(collections.deque)  # (host, port) -> deque[(HTTPSConnection, last_used)]
_POOL_MAX_IDLE = 10.0
_inflight_a = {}     # host -> asyncio.Future
_inflight_raw = {}   # cache_key -> asyncio.Future
_FULL_ACTIVE = False
_VERBOSE = False


# ----------------------------------------------------------------------------
# DNS (DoH - keep-alive havuzlu)
# ----------------------------------------------------------------------------
def _ok_ip(ip):
    if ip in BLOCK_IPS:
        return False
    try:
        addr = ipaddress.ip_address(ip)
        if not addr.is_global:
            return False
        if isinstance(addr, ipaddress.IPv4Address):
            if int(addr) & 0xFFC00000 == 0x64400000:
                return False
        return True
    except ValueError:
        return False


def _dns_query(host):
    q = b"\x00\x00\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00"
    for label in host.strip(".").split("."):
        b = label.encode("ascii", "ignore")
        if b:
            q += bytes([len(b)]) + b
    return q + b"\x00\x00\x01\x00\x01"


def _dns_parse_a(msg):
    def skip(p):
        while p < len(msg):
            n = msg[p]
            if n == 0:
                return p + 1
            if n & 0xC0 == 0xC0:
                return p + 2
            p += n + 1
        raise ValueError("bozuk DNS paketi")

    if len(msg) < 12:
        return []
    qd, an = struct.unpack(">HH", msg[4:8])
    pos = 12
    for _ in range(qd):
        pos = skip(pos) + 4
    ips = []
    for _ in range(an):
        pos = skip(pos)
        if pos + 10 > len(msg):
            break
        t, _c, _ttl, rdl = struct.unpack(">HHIH", msg[pos:pos + 10])
        pos += 10
        if t == 1 and rdl == 4 and pos + 4 <= len(msg):
            ips.append(".".join(str(b) for b in msg[pos:pos + 4]))
        pos += rdl
    return ips


def _doh_get(url, query, accept, timeout=4.5):
    """Keep-alive HTTPSConnection havuzu ile tek DoH GET isteği."""
    u = urllib.parse.urlsplit(url)
    host = u.hostname
    port = u.port or 443
    path = f"{u.path}?{query}"
    headers = {"Accept": accept, "Connection": "keep-alive"}
    key = (host, port)

    for attempt_no in range(2):
        conn = None
        reused = False
        if attempt_no == 0:
            now_m = time.monotonic()
            stale = []
            with _pool_lock:
                dq = _conn_pool.get(key)
                while dq:
                    cand, ts = dq.pop()
                    if now_m - ts <= _POOL_MAX_IDLE:
                        conn = cand
                        reused = True
                        break
                    stale.append(cand)
            for sc in stale:
                try:
                    sc.close()
                except Exception:
                    pass
        if conn is None:
            conn = http.client.HTTPSConnection(host, port, timeout=timeout, context=_ssl_ctx)
        else:
            conn.timeout = timeout
            if conn.sock is not None:
                try:
                    conn.sock.settimeout(timeout)
                except OSError:
                    pass
        try:
            conn.request("GET", path, headers=headers)
            resp = conn.getresponse()
            body = resp.read()
            status = resp.status
            keep = not resp.will_close and status == 200
            if keep:
                with _pool_lock:
                    dq = _conn_pool[key]
                    if len(dq) < 4:
                        dq.append((conn, time.monotonic()))
                        conn = None
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
            if status != 200:
                raise RuntimeError(f"HTTP {status}")
            return body
        except Exception:
            try:
                conn.close()
            except Exception:
                pass
            if reused and attempt_no == 0:
                continue
            raise


def _mark_doh_ok(url):
    with _doh_state_lock:
        _doh_fails[url] = 0
        _doh_cooldown.pop(url, None)


def _mark_doh_fail(url, exc):
    with _doh_state_lock:
        cnt = _doh_fails.get(url, 0) + 1
        _doh_fails[url] = cnt
        if cnt >= 3:
            _doh_cooldown[url] = time.time() + 15
            _doh_fails[url] = 0
            cooled = True
        else:
            cooled = False
    if _VERBOSE:
        if cooled:
            print(f"[doh] soğutma (15s): {url} ({type(exc).__name__}: {exc})")
        else:
            print(f"[doh] hata ({cnt}/3): {url} ({type(exc).__name__}: {exc})")


def _pick_providers(items, now, width=2):
    with _doh_state_lock:
        healthy = [x for x in items if _doh_cooldown.get(x[0] if isinstance(x, tuple) else x, 0) <= now]
        if not healthy:
            _doh_cooldown.clear()
            healthy = list(items)
    return healthy[:width], healthy[width:]


def _doh_one(entry, host):
    url, kind = entry
    try:
        rcode = 0
        if kind == "json":
            body = _doh_get(url, f"name={urllib.parse.quote(host)}&type=A", "application/dns-json")
            data = json.loads(body)
            rcode = int(data.get("Status", 0))
            ips = [a["data"] for a in data.get("Answer", []) if a.get("type") == 1]
        else:
            q = base64.urlsafe_b64encode(_dns_query(host)).rstrip(b"=").decode()
            body = _doh_get(url, f"dns={q}", "application/dns-message")
            if len(body) >= 4:
                rcode = body[3] & 0x0F
            ips = _dns_parse_a(body)
        _mark_doh_ok(url)
        valid = [i for i in ips if _ok_ip(i)]
        if valid:
            return valid
        if ips:
            if _VERBOSE:
                print(f"[doh] engelli/geçersiz IP filtrelendi ({host}, {url}): {ips}")
            return []
        if rcode in (0, 3):
            return _NO_ANSWER
        return []
    except Exception as e:
        _mark_doh_fail(url, e)
        return []


async def _race_doh(entries, host):
    loop = asyncio.get_running_loop()
    futs = [loop.run_in_executor(_dns_executor, _doh_one, e, host) for e in entries]
    saw_empty = False
    try:
        for f in asyncio.as_completed(futs):
            res = await f
            if res is _NO_ANSWER:
                saw_empty = True
            elif res:
                return res
    finally:
        for f in futs:
            f.cancel()
    return _NO_ANSWER if saw_empty else []


async def doh_lookup(host):
    now = time.time()
    primary, backup = _pick_providers(DOH, now, width=2)
    res = await _race_doh(primary, host)
    if res is _NO_ANSWER:
        return []
    if not res and backup:
        res = await _race_doh(backup[:2], host)
        if res is _NO_ANSWER:
            return []
        if not res and len(backup) > 2:
            res = await _race_doh(backup[2:], host)
            if res is _NO_ANSWER:
                return []
    return res or []


def _udp_lookup_a(host):
    pkt = _dns_query(host)
    for srv in ("8.8.8.8", "9.9.9.9", "208.67.222.222"):
        s = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(2)
            s.sendto(pkt, (srv, 53))
            data, _ = s.recvfrom(4096)
            ips = [i for i in _dns_parse_a(data) if _ok_ip(i)]
            if ips:
                return ips
        except Exception:
            continue
        finally:
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass
    return []


def system_lookup(host):
    try:
        ips = {i[4][0] for i in socket.getaddrinfo(host, None, socket.AF_INET)}
        return [i for i in ips if _ok_ip(i)]
    except Exception:
        return []


async def _resolve_uncached(host):
    ips = await doh_lookup(host)
    loop = asyncio.get_running_loop()
    if not ips:
        if _FULL_ACTIVE:
            ips = await loop.run_in_executor(_dns_executor, _udp_lookup_a, host)
        else:
            ips = await loop.run_in_executor(_dns_executor, system_lookup, host)
    if ips:
        if len(_cache) > 5000:
            _cache.clear()
        _cache[host] = (time.time() + 300, ips)
    return ips


async def resolve(host):
    try:
        socket.inet_aton(host)
        return [host]
    except OSError:
        pass
    hit = _cache.get(host)
    if hit and hit[0] > time.time():
        return hit[1]
    inflight = _inflight_a.get(host)
    if inflight is not None:
        return await asyncio.shield(inflight)
    task = asyncio.create_task(_resolve_uncached(host))
    _inflight_a[host] = task
    try:
        return await asyncio.shield(task)
    finally:
        if _inflight_a.get(host) is task:
            _inflight_a.pop(host, None)


# ----------------------------------------------------------------------------
# TLS ClientHello ayrıştırma ve parçalama stratejileri
# ----------------------------------------------------------------------------
def find_sni(rec):
    try:
        if len(rec) < 6 or rec[0] != 0x16 or rec[5] != 0x01:
            return None
        pos = 5 + 4 + 2 + 32
        pos += 1 + rec[pos]
        pos += 2 + struct.unpack(">H", rec[pos:pos + 2])[0]
        pos += 1 + rec[pos]
        ext_end = pos + 2 + struct.unpack(">H", rec[pos:pos + 2])[0]
        pos += 2
        while pos + 4 <= ext_end:
            etype, elen = struct.unpack(">HH", rec[pos:pos + 4])
            if etype == 0:
                nlen = struct.unpack(">H", rec[pos + 7:pos + 9])[0]
                if pos + 9 + nlen > len(rec):
                    return None
                return pos + 9, nlen
            pos += 4 + elen
    except Exception:
        pass
    return None


def tls_split(rec, cuts):
    hdr, payload = rec[:3], rec[5:]
    bounds = [0] + [c - 5 for c in cuts] + [len(payload)]
    return [hdr + struct.pack(">H", b - a) + payload[a:b] for a, b in zip(bounds, bounds[1:])]


STRATS = [
    dict(name="tlsrec-tcp1",         rec=lambda s, m: [s + 1],    tcp=lambda s, m: [1],        disorder=False),
    dict(name="tcp1",                rec=lambda s, m: [],         tcp=lambda s, m: [1],        disorder=False),
    dict(name="tlsrec-mid-tcp2",     rec=lambda s, m: [m],        tcp=lambda s, m: [2],        disorder=False),
    dict(name="multi",               rec=lambda s, m: [s + 1, m], tcp=lambda s, m: [1, s, m],  disorder=False),
    dict(name="tcp-mid",             rec=lambda s, m: [],         tcp=lambda s, m: [m],        disorder=False),
    dict(name="disorder-tlsrec",     rec=lambda s, m: [s + 1],    tcp=lambda s, m: [1],        disorder=True),
    dict(name="disorder-tlsrec-mid", rec=lambda s, m: [m],        tcp=lambda s, m: [2],        disorder=True),
    dict(name="plain",               rec=lambda s, m: [],         tcp=lambda s, m: [],         disorder=False),
]
STRAT = {s["name"]: s for s in STRATS}

PROFILES = {
    "auto": ["tlsrec-tcp1", "tcp1", "tlsrec-mid-tcp2", "multi", "tcp-mid",
             "disorder-tlsrec", "disorder-tlsrec-mid", "plain"],
    "vodafone": ["tlsrec-tcp1", "tlsrec-mid-tcp2", "multi", "disorder-tlsrec",
                 "disorder-tlsrec-mid", "tcp1", "tcp-mid", "plain"],
}


def plan_segments(rec, strat):
    sni_s, sni_l = find_sni(rec) or (6, 0)
    mid = sni_s + sni_l // 2
    # Kayıt bölme yalnızca TEK ve eksiksiz bir TLS kaydında güvenlidir; aksi halde iç başlıklar veri sanılır.
    single = len(rec) > 5 and len(rec) == 5 + struct.unpack(">H", rec[3:5])[0]
    rcuts = sorted({c for c in strat["rec"](sni_s, mid) if 5 < c < len(rec)}) if single else []
    wire = b"".join(tls_split(rec, rcuts)) if rcuts else rec

    def w(o):
        return o + 5 * sum(1 for c in rcuts if c <= o)

    tcuts = sorted({w(c) for c in strat["tcp"](sni_s, mid) if 0 < w(c) < len(wire)})
    segs, prev = [], 0
    for c in tcuts + [len(wire)]:
        if c > prev:
            segs.append(wire[prev:c])
            prev = c
    return segs


def _set_ttl(sock, ttl):
    try:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, ttl)
    except Exception:
        pass


def backend():
    """Geçerli platform katmanı (bkz. platforms/). Testlerde mock.patch ile değiştirilebilir."""
    return platforms.get_backend()


def _get_default_ttl(sock):
    """TTL'i değiştirmeden ÖNCE soketin mevcut değerini okur; okunamazsa eski sabitler."""
    if sock is not None:
        try:
            v = sock.getsockopt(socket.IPPROTO_IP, socket.IP_TTL)
            if 1 < v <= 255:
                return v
        except Exception:
            pass
    return 128 if sys.platform == "win32" else 64


async def send_strategy(w, rec, strat, delay):
    segs = plan_segments(rec, strat)
    sock = w.get_extra_info("socket")
    if sock is not None:
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except Exception:
            pass
    default_ttl = _get_default_ttl(sock)
    for i, seg in enumerate(segs):
        last = i == len(segs) - 1
        if strat["disorder"] and i == 0 and not last and sock is not None:
            _set_ttl(sock, 1)
            w.write(seg)
            await w.drain()
            await asyncio.sleep(max(delay, 0.05))
            _set_ttl(sock, default_ttl)
            continue
        w.write(seg)
        await w.drain()
        if not last and delay:
            await asyncio.sleep(delay)


async def attempt(ip, port, rec, strat, delay):
    sw = None
    try:
        sr, sw = await asyncio.wait_for(asyncio.open_connection(ip, port), 5)
        await send_strategy(sw, rec, strat, delay)
        data = await asyncio.wait_for(sr.read(65536), 4.5 if strat["disorder"] else 2.5)
        if not data:
            why = "bağlantı kapandı"
        elif data[:5] == b"HTTP/":
            why = "engel sayfası"
        elif data[0] == 0x15:
            if len(data) >= 7:
                why = f"TLS uyarısı (level={data[5]}, desc={data[6]})"
            else:
                why = f"TLS uyarısı ({data.hex()})"
        elif data[0] != 0x16:
            why = f"beklenmeyen yanıt ({data[0]:#x}, {len(data)}b)"
        else:
            return sr, sw, data, None
    except asyncio.TimeoutError:
        why = "zaman aşımı"
    except ConnectionError:
        why = "bağlantı sıfırlandı (RST)"
    except OSError as e:
        why = str(e)
    if sw is not None:
        try:
            sw.close()
        except Exception:
            pass
    return None, None, None, why


_win = {}


def host_key(host):
    parts = host.split(".")
    n = 2
    if len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in ("com", "net", "org", "gov", "edu", "co", "k12", "bel"):
        n = 3                                   # ornek.com.tr gibi adlar "com.tr" anahtarını paylaşmasın
    return ".".join(parts[-n:])


async def connect_with_strategies(host, ips, port, rec, args, meta=None):
    key = host_key(host)
    name = "plain" if args.strategy == "off" else args.strategy
    if name in STRAT:
        s = STRAT[name]
        tries = [(s, ip) for ip in ips[:3]]
    else:
        order = [STRAT[n] for n in PROFILES[args.profile]]
        if key in _win:
            order.sort(key=lambda s: s["name"] != _win[key])
        if getattr(args, "all_sites", False) is True and not is_target(host):
            # Tüm siteler modu: hedef dışı adlarda uzun uzun denemeyelim (sonra düz bağlantıya düşülür)
            short = [s for s in order if s["name"] != "plain"][:4] + [STRAT["plain"]]
            if _win.get(key) == "plain":
                short.sort(key=lambda s: s["name"] != "plain")
            order = short
        tries = [(s, ips[n % len(ips)]) for n, s in enumerate(order)]
    for strat, ip in tries:
        sr, sw, data, why = await attempt(ip, port, rec, strat, args.delay)
        if sr is not None:
            if meta is not None:
                meta.update(ip=ip, strat=strat["name"], first_hex=data[:6].hex(), first_len=len(data))
            if _win.get(key) != strat["name"]:
                _win[key] = strat["name"]
                print(f"[OK] {key}: çalışan yöntem = {strat['name']}")
            return sr, sw, data
        if args.verbose:
            print(f"[-] {host}:{port} {strat['name']} ({ip}): {why}")
    print(f"[HATA] {host}:{port}: hiçbir yöntem işe yaramadı (IP engeli veya DNS sorunu olabilir)")
    return None


# ----------------------------------------------------------------------------
# Proxy
# ----------------------------------------------------------------------------
def make_pac(port, all_sites=False):
    if all_sites:
        # Yerel ağ dışındaki her şey proxy'den geçer. Bypass kapalıysa tarayıcı DIRECT'e düşer.
        return (
            "// bypass-pac\n"
            "function FindProxyForURL(url, host) {\n"
            "  if (isPlainHostName(host) || host == 'localhost' || host.indexOf(':') >= 0 ||\n"
            "      /\\.(local|lan|home|internal|localhost|home\\.arpa)$/i.test(host))\n"
            "    return 'DIRECT';\n"
            "  if (/^(0|10|127|192\\.168|169\\.254|172\\.(1[6-9]|2[0-9]|3[01])|"
            "100\\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7]))(\\.[0-9]+)+$/.test(host) &&\n"
            "      /^[0-9]+\\.[0-9]+\\.[0-9]+\\.[0-9]+$/.test(host))\n"
            "    return 'DIRECT';\n"
            f"  return 'PROXY 127.0.0.1:{port}; DIRECT';\n"
            "}\n"
        )
    domains = json.dumps(TARGETS)
    return (
        "// bypass-pac\n"
        "function FindProxyForURL(url, host) {\n"
        f"  var d = {domains};\n"
        "  for (var i = 0; i < d.length; i++) {\n"
        "    if (host == d[i] || dnsDomainIs(host, '.' + d[i]))\n"
        f"      return 'PROXY 127.0.0.1:{port}; DIRECT';\n"
        "  }\n"
        "  return 'DIRECT';\n"
        "}\n"
    )


async def _pipe_one(r, w, counter=None):
    try:
        while True:
            data = await r.read(65536)
            if not data:
                break
            if counter is not None:
                counter[0] += len(data)
            w.write(data)
            await asyncio.wait_for(w.drain(), 30)
        if w.can_write_eof():
            try:
                w.write_eof()
            except Exception:
                pass
        return True, "EOF"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


async def relay(cr, cw, sr, sw, up=None, dn=None, half_close_timeout=15):
    t1 = asyncio.create_task(_pipe_one(cr, sw, up))
    t2 = asyncio.create_task(_pipe_one(sr, cw, dn))
    done, pending = await asyncio.wait((t1, t2), return_when=asyncio.FIRST_COMPLETED)
    first_t = next(iter(done))
    side = "istemci" if first_t is t1 else "sunucu"
    if first_t.cancelled():
        ok, why = False, "iptal"
    elif first_t.exception() is not None:
        ok, why = False, str(first_t.exception())
    else:
        ok, why = first_t.result()
    close_info = f"{side} {why}"
    if not ok:
        for t in pending:
            t.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        return close_info
    if pending:
        try:
            await asyncio.wait_for(asyncio.gather(*pending, return_exceptions=True), half_close_timeout)
        except asyncio.TimeoutError:
            for t in pending:
                t.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
    return close_info


async def read_tls_client_hello(reader, timeout=15):
    """İlk TLS kaydını okur; ClientHello birden fazla kayda bölünmüşse tamamını birleştirir."""
    hdr = await asyncio.wait_for(reader.readexactly(5), timeout)
    if hdr[0] != 0x16:
        return hdr, False
    ln = struct.unpack(">H", hdr[3:5])[0]
    if ln == 0 or ln > 16384:
        return hdr, False
    body = await asyncio.wait_for(reader.readexactly(ln), 10)
    raw = hdr + body
    if len(body) < 4 or body[0] != 0x01:
        return raw, True
    hs_len = (body[1] << 16) | (body[2] << 8) | body[3]
    payload = bytearray(body)
    total_target = 4 + hs_len
    if total_target <= 16384 and len(payload) < total_target:
        while len(payload) < total_target:
            nh = await asyncio.wait_for(reader.readexactly(5), 10)
            nl = struct.unpack(">H", nh[3:5])[0]
            if nh[0] != 0x16 or nl == 0 or nl > 16384 or len(payload) + nl > 65536:
                return raw + nh, True      # okunan baytlar kaybolmasın; olduğu gibi aktar
            nb = await asyncio.wait_for(reader.readexactly(nl), 10)
            payload.extend(nb)
            raw += nh + nb
        if len(payload) <= 16384:
            return hdr[:3] + struct.pack(">H", len(payload)) + bytes(payload), True
    return raw, True


def _any_lookup(host):
    """Yerel ağ / yalnızca IPv6 adları için sistem çözümleyicisi (döngü ve engel IP'leri hariç)."""
    try:
        found = [i[4][0] for i in socket.getaddrinfo(host, None, 0, socket.SOCK_STREAM)]
    except OSError:
        return []
    out = []
    for ip in found:
        try:
            addr = ipaddress.ip_address(ip.split("%")[0])
        except ValueError:
            continue
        if ip not in BLOCK_IPS and not addr.is_loopback and not addr.is_unspecified and ip not in out:
            out.append(ip)
    return out


async def resolve_for_proxy(host, args):
    ips = await resolve(host)
    if ips or getattr(args, "all_sites", False) is not True:
        return ips
    return await asyncio.get_running_loop().run_in_executor(_dns_executor, _any_lookup, host)


async def _write_http_head(sw, data):
    """HTTP (80) isteğini Host adının ortasından iki TCP parçasında gönderir."""
    start = data.lower().find(b"\r\nhost:")
    if start < 0:
        sw.write(data)
    else:
        cut = start + 10                       # "\r\nHost: " sonrası birkaç bayt
        sw.write(data[:cut])
        await sw.drain()
        await asyncio.sleep(0.02)
        sw.write(data[cut:])
    await sw.drain()


async def open_any(ips, port):
    for ip in ips:
        try:
            return await asyncio.wait_for(asyncio.open_connection(ip, port), 6)
        except Exception:
            continue
    return None, None


async def _forward_http_proxy(cr, cw, head, first, args):
    sw = None
    method, target = first[0], first[1]
    ver = first[2] if len(first) >= 3 else "HTTP/1.1"
    u = urllib.parse.urlsplit(target)
    if u.scheme.lower() != "http" or not u.hostname:
        cw.write(b"HTTP/1.1 501 Not Implemented\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        await cw.drain()
        return
    host = u.hostname.lower()
    port = u.port or 80
    path = u.path or "/"
    if u.query:
        path = f"{path}?{u.query}"
    ips = await resolve_for_proxy(host, args)
    if not ips:
        if args.verbose:
            print(f"[x] DNS çözülemedi (http): {host}")
        cw.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        await cw.drain()
        return
    sr, sw = await open_any(ips, port)
    if sw is None:
        cw.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        await cw.drain()
        return
    t0 = time.monotonic()
    up, dn = [0], [0]
    try:
        rest = head.split(b"\r\n", 1)[1]
        lines = []
        for ln_b in rest.split(b"\r\n"):
            if not ln_b:
                continue
            low = ln_b.lower()
            if low.startswith(b"proxy-connection:") or low.startswith(b"connection:"):
                continue
            lines.append(ln_b)
        rebuilt = f"{method} {path} {ver}\r\n".encode("latin-1")
        rebuilt += b"\r\n".join(lines) + b"\r\nConnection: close\r\n\r\n"
        up[0] += len(rebuilt)
        await _write_http_head(sw, rebuilt)
        if args.verbose:
            print(f"[+] (proxy-http:{args.port}) {host}:{port} -> {ips[0]}")
        await relay(cr, cw, sr, sw, up, dn)
    finally:
        if args.verbose:
            dt = time.monotonic() - t0
            print(f"[.] (proxy-http:{args.port}) {host}:{port} bitti: ↑{up[0]} ↓{dn[0]} bayt ({dt:.2f}s)")
        if sw is not None:
            try:
                sw.close()
            except Exception:
                pass


# ----------------------------------------------------------------------------
# TLS 1.2 köprüsü (Discord güncelleyicisi / Squirrel gibi yalnızca TLS 1.2 konuşan istemciler)
#
# Hat, TLS 1.2'de sunucunun ŞİFRESİZ sertifikasını (discord.com yazan) görüp RST gönderiyor.
# TLS 1.3'te sertifika şifreli olduğu için geçiyor. ClientHello'yu parçalamak sunucu cevabını
# gizleyemez. Bu yüzden TLS 1.2 istemcisini burada yerelde sonlandırıp sunucuya TLS 1.3
# (+ ClientHello parçalama) ile bağlanıyoruz.
#
# Güvenlik: her çalıştırmada yeni bir geçici sertifika üretilir, özel anahtar diske yazılmaz
# (yalnızca bellekte tutulur), sertifika sadece Discord adlarını kapsar ve program
# kapanırken Windows sertifika deposundan silinir. Yalnızca TLS 1.3 teklif etmeyen istemciler
# köprülenir; tarayıcı, Electron ve Roblox bu yola hiç girmez.
# ----------------------------------------------------------------------------
MITM_CN = "BypassLocalTLS12"
MITM_SANS = ["updates.discord.com", "discord.com", "*.discord.com",
             "discordapp.net", "*.discordapp.net", "*.dl2.discordapp.net"]
MITM_STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mitm_cert.json")
_mitm = {"ctx": None}
_mitm_lock = threading.Lock()
_mitm_seen = set()
_mitm_err_seen = set()
_UPSTREAM_CTX = None   # testlerde değiştirilir
_upstream_cache = None


def client_hello_offers_tls13(rec):
    """ClientHello supported_versions içinde TLS 1.3 var mı? Emin değilsek True (dokunma)."""
    try:
        if len(rec) < 6 or rec[0] != 0x16 or rec[5] != 0x01:
            return True
        pos = 5 + 4 + 2 + 32
        pos += 1 + rec[pos]
        pos += 2 + struct.unpack(">H", rec[pos:pos + 2])[0]
        pos += 1 + rec[pos]
        ext_end = pos + 2 + struct.unpack(">H", rec[pos:pos + 2])[0]
        pos += 2
        while pos + 4 <= ext_end:
            etype, elen = struct.unpack(">HH", rec[pos:pos + 4])
            if etype == 43:
                vl = rec[pos + 4]
                vers = rec[pos + 5:pos + 5 + vl]
                return any(vers[i:i + 2] == b"\x03\x04" for i in range(0, len(vers) - 1, 2))
            pos += 4 + elen
        return False
    except Exception:
        return True


def _san_match(host, san):
    host = host.rstrip(".").lower()
    if san.startswith("*."):
        base = san[2:]
        return host.endswith("." + base) and "." not in host[:-len(base) - 1]
    return host == san


def mitm_match(host):
    return any(_san_match(host, s) for s in MITM_SANS)


def mitm_wants(host, rec):
    return _mitm["ctx"] is not None and mitm_match(host) and not client_hello_offers_tls13(rec)


class _TlsConn:
    """asyncio akışı üzerinde MemoryBIO tabanlı TLS ucu (istemci ya da sunucu tarafı)."""

    def __init__(self, obj, inc, out, reader, writer):
        self.obj, self.inc, self.out = obj, inc, out
        self.r, self.w = reader, writer
        self._lock = asyncio.Lock()

    async def _flush(self):
        async with self._lock:
            data = self.out.read()
            if data:
                self.w.write(data)
                await asyncio.wait_for(self.w.drain(), 30)

    async def _feed(self):
        chunk = await self.r.read(65536)
        if chunk:
            self.inc.write(chunk)
        else:
            self.inc.write_eof()
        return bool(chunk)

    async def handshake(self, first_bytes=None):
        if first_bytes:
            self.inc.write(first_bytes)
        while True:
            try:
                self.obj.do_handshake()
                await self._flush()
                return
            except ssl.SSLWantReadError:
                await self._flush()
                await self._feed()

    async def read(self, n=65536):
        while True:
            try:
                data = self.obj.read(n)
                await self._flush()
                return data
            except ssl.SSLWantReadError:
                await self._flush()
                await self._feed()
            except (ssl.SSLZeroReturnError, ssl.SSLEOFError):
                return b""

    async def write(self, data):
        self.obj.write(data)
        await self._flush()

    async def aclose(self):
        try:
            try:
                self.obj.unwrap()   # close_notify gönder
            except Exception:
                pass
            await asyncio.wait_for(self._flush(), 3)
        except Exception:
            pass
        try:
            self.w.close()
        except Exception:
            pass


def _get_upstream_ctx():
    global _upstream_cache
    if _UPSTREAM_CTX is not None:
        return _UPSTREAM_CTX
    if _upstream_cache is None:
        c = ssl.create_default_context()
        c.minimum_version = ssl.TLSVersion.TLSv1_2
        _upstream_cache = c
    return _upstream_cache


async def _mitm_upstream(host, ips, port, args):
    """Sunucuya TLS 1.3 ile (parçalanmış ClientHello) bağlanır; sertifika doğrulaması AÇIK."""
    inc, out = ssl.MemoryBIO(), ssl.MemoryBIO()
    obj = _get_upstream_ctx().wrap_bio(inc, out, server_hostname=host)
    try:
        obj.do_handshake()
    except ssl.SSLWantReadError:
        pass
    rec = out.read()
    res = await connect_with_strategies(host, ips, port, rec, args)
    if res is None:
        return None
    sr, sw, data = res
    conn = _TlsConn(obj, inc, out, sr, sw)
    try:
        await asyncio.wait_for(conn.handshake(data), 15)
    except Exception as e:
        try:
            sw.close()
        except Exception:
            pass
        raise RuntimeError(f"{type(e).__name__}: {e}") from e
    return conn


async def _tls_pump(src, dst, counter):
    try:
        while True:
            data = await src.read()
            if not data:
                return True
            counter[0] += len(data)
            await dst.write(data)
    except Exception:
        return False


async def _tls_bridge(client, upstream, up, dn):
    t1 = asyncio.create_task(_tls_pump(client, upstream, up))
    t2 = asyncio.create_task(_tls_pump(upstream, client, dn))
    done, pending = await asyncio.wait((t1, t2), return_when=asyncio.FIRST_COMPLETED)
    if pending:
        if t1 in done:   # istemci bitirdi: sunucu cevabına kısa süre tanı
            await asyncio.wait(pending, timeout=3.0)
        for t in pending:
            t.cancel()
        await asyncio.gather(*pending, return_exceptions=True)


_bg_tasks = set()


def _client_process(peer_port):
    """Bağlanan istemci sürecini bulur (yalnızca Windows; tanı amaçlı)."""
    if sys.platform != "win32":
        return None
    return backend().client_process(peer_port)


async def _report_client(host, peer_port):
    try:
        info = await asyncio.get_running_loop().run_in_executor(None, _client_process, peer_port)
        if info:
            print(f"[MITM] {host} TLS 1.2 istemcisi süreç: {info}")
    except Exception:
        pass


async def handle_mitm(cr, cw, rec, host, ips, port, args, label):
    up, dn = [len(rec)], [0]
    t0 = time.monotonic()
    client = upstream = None
    stage = "sunucuya bağlanma/TLS 1.3 el sıkışması"
    try:
        if host not in _mitm_seen:
            _mitm_seen.add(host)
            print(f"[MITM] {host}: TLS 1.2 istemcisi algılandı ({len(rec)}b ClientHello), "
                  "TLS 1.3 köprüsü kullanılıyor")
            peer = cw.get_extra_info("peername")
            if sys.platform == "win32" and peer:
                t = asyncio.ensure_future(_report_client(host, peer[1]))
                _bg_tasks.add(t)
                t.add_done_callback(_bg_tasks.discard)
        upstream = await _mitm_upstream(host, ips, port, args)
        if upstream is None:
            return
        stage = "istemci (TLS 1.2) el sıkışması"
        inc, out = ssl.MemoryBIO(), ssl.MemoryBIO()
        sobj = _mitm["ctx"].wrap_bio(inc, out, server_side=True)
        inc.write(rec)
        client = _TlsConn(sobj, inc, out, cr, cw)
        await asyncio.wait_for(client.handshake(), 15)
        stage = "veri aktarımı"
        if args.verbose:
            print(f"[+] ({label}) {host} köprülendi (istemci {sobj.version()}, {sobj.cipher()[0]})")
        await _tls_bridge(client, upstream, up, dn)
    except Exception as e:
        key = (host, stage, type(e).__name__)
        if args.verbose or key not in _mitm_err_seen:
            _mitm_err_seen.add(key)
            print(f"[!] ({label}) {host} köprü hatası [{stage}, {time.monotonic() - t0:.2f}s]: "
                  f"{type(e).__name__}: {e}")
            if stage.startswith("istemci"):
                print("    -> İstemci sertifikamıza güvenmemiş olabilir (ör. kendi sertifika deposunu kullanıyor). "
                      "Discord klasöründeki SquirrelSetup.log'a bak.")
    finally:
        for c in (client, upstream):
            if c is not None:
                await c.aclose()
        if args.verbose:
            print(f"[.] ({label}) {host} köprü bitti: ↑{up[0]} ↓{dn[0]} bayt ({time.monotonic() - t0:.2f}s)")


def mitm_build_ctx():
    """Geçici sertifika + anahtar üretir. (sunucu_ctx, der, sha1_thumbprint, cert_pem) döner."""
    import datetime
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, MITM_CN)])
    now = datetime.datetime.now(datetime.timezone.utc)
    pub = key.public_key()
    cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name).public_key(pub)
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(hours=1))
        .not_valid_after(now + datetime.timedelta(days=2))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(s) for s in MITM_SANS]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(
            digital_signature=True, content_commitment=False, key_encipherment=True,
            data_encipherment=False, key_agreement=False, key_cert_sign=False, crl_sign=False,
            encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(pub), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(pub), critical=False)
        .sign(key, hashes.SHA256())
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    der = cert.public_bytes(serialization.Encoding.DER)
    thumb = cert.fingerprint(hashes.SHA1()).hex().upper()
    pw = os.urandom(16).hex().encode()
    key_pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(pw))

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)   # yalnızca 127.0.0.1'e açık, bu yüzden geniş uyumluluk
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    for cs in ("DEFAULT:@SECLEVEL=0", "DEFAULT:@SECLEVEL=1"):
        try:
            ctx.set_ciphers(cs)
            break
        except ssl.SSLError:
            continue
    paths = []
    try:
        for data in (cert_pem, key_pem):   # anahtar parola korumalı ve hemen silinir
            fd, p = tempfile.mkstemp(suffix=".pem")
            paths.append(p)
            os.write(fd, data)
            os.close(fd)
        ctx.load_cert_chain(paths[0], paths[1], password=pw)
    finally:
        for p in paths:
            try:
                os.remove(p)
            except OSError:
                pass
    return ctx, der, thumb, cert_pem


def _run_quiet(cmd, timeout=30):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _ensure_cryptography():
    try:
        import cryptography  # noqa: F401
        return True
    except ImportError:
        pass
    print("[BİLGİ] TLS 1.2 köprüsü için 'cryptography' paketi kuruluyor (tek seferlik)...")
    try:
        _run_quiet([sys.executable, "-m", "pip", "install", "--quiet",
                    "--disable-pip-version-check", "cryptography"], timeout=240)
        import importlib
        importlib.invalidate_caches()
        import cryptography  # noqa: F401
        return True
    except Exception:
        return False


def mitm_remove():
    with _mitm_lock:
        _mitm["ctx"] = None
        if not os.path.exists(MITM_STATE):
            return
        try:
            with open(MITM_STATE, encoding="utf-8") as f:
                thumb = json.load(f).get("thumbprint", "")
        except Exception:
            thumb = ""
        ok = True
        if thumb:
            try:
                r = _run_quiet(["certutil", "-delstore", "Root", thumb])
                if r.returncode != 0:   # zaten silinmiş olabilir
                    v = _run_quiet(["certutil", "-verifystore", "Root", thumb])
                    ok = v.returncode != 0
            except Exception:
                ok = False
        if ok:
            try:
                os.remove(MITM_STATE)
            except OSError:
                pass
            print("Geçici TLS sertifikası Windows deposundan kaldırıldı.")
        else:
            print("[UYARI] Geçici sertifika silinemedi; restore-dns.bat ile tekrar deneyin.")


def mitm_setup(verbose=False):
    if sys.platform != "win32":
        return False
    if not backend().is_privileged():
        print("[BİLGİ] Yönetici değilsin: Discord güncelleyicisi için TLS 1.2 köprüsü kapalı. "
              "bypass-full.bat ile başlat.")
        return False
    if not _ensure_cryptography():
        print("[UYARI] 'cryptography' kurulamadı: TLS 1.2 köprüsü kapalı (Discord güncelleyicisi çalışmayabilir). "
              "Elle dene: pip install cryptography")
        return False
    mitm_remove()   # önceki çalıştırmadan kalan sertifika varsa temizle
    try:
        ctx, der, thumb, _pem = mitm_build_ctx()
    except Exception as e:
        print(f"[UYARI] Geçici sertifika üretilemedi: {type(e).__name__}: {e}")
        return False
    atomic_write_json(MITM_STATE, {"thumbprint": thumb, "cn": MITM_CN})   # önce kaydet: yarıda kalırsa temizlenebilsin
    fd, cer = tempfile.mkstemp(suffix=".cer")
    try:
        os.write(fd, der)
        os.close(fd)
        r = _run_quiet(["certutil", "-addstore", "-f", "Root", cer])
    except Exception as e:
        r = None
        print(f"[UYARI] certutil çalıştırılamadı: {e}")
    finally:
        try:
            os.remove(cer)
        except OSError:
            pass
    if r is None or r.returncode != 0:
        if r is not None:
            print(f"[UYARI] Sertifika Windows'a eklenemedi: {(r.stdout or r.stderr).strip()[:200]}")
        try:
            os.remove(MITM_STATE)
        except OSError:
            pass
        return False
    _mitm["ctx"] = ctx
    install_exit_hook(mitm_remove)
    print("[OK] TLS 1.2 köprüsü hazır (Discord güncelleyicisi için). Geçici sertifika kapanırken silinecek.")
    return True


async def handle(cr, cw, args):
    sw = None
    host = "?"
    port = 0
    t0 = time.monotonic()
    up = [0]
    dn = [0]
    try:
        head = await asyncio.wait_for(cr.readuntil(b"\r\n\r\n"), 15)
        first = head.split(b"\r\n", 1)[0].decode("latin-1").split()
        if len(first) < 2:
            return
        method, target = first[0], first[1]

        if method == "GET" and target.startswith("/proxy.pac"):
            body = make_pac(args.port, getattr(args, "all_sites", False) is True).encode()
            cw.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/x-ns-proxy-autoconfig\r\n"
                     b"Content-Length: %d\r\nConnection: close\r\n\r\n" % len(body) + body)
            await cw.drain()
            return
        if method != "CONNECT":
            await _forward_http_proxy(cr, cw, head, first, args)
            return

        h_part, sep, port_s = target.rpartition(":")
        if not sep or not h_part:
            cw.write(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            await cw.drain()
            return
        try:
            host, port = h_part.strip("[]").lower(), int(port_s)
        except ValueError:
            cw.write(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            await cw.drain()
            return

        ips = await resolve_for_proxy(host, args)
        if not ips:
            if args.verbose:
                print(f"[x] DNS çözülemedi: {host}")
            cw.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            await cw.drain()
            return

        frag = port in args.frag_ports and args.strategy != "off"
        meta = {}
        rec_len = 0
        if frag:
            cw.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            await cw.drain()
            rec, is_tls = await read_tls_client_hello(cr, timeout=10)
            rec_len = len(rec)
            up[0] += rec_len
            if is_tls and rec[0] == 0x16 and rec_len > 5:
                if mitm_wants(host, rec):
                    await handle_mitm(cr, cw, rec, host, ips, port, args, f"proxy:{args.port}")
                    return
                res = await connect_with_strategies(host, ips, port, rec, args, meta=meta)
                if res is not None:
                    sr, sw, data = res
                    dn[0] += len(data)
                    cw.write(data)
                    await cw.drain()
                elif getattr(args, "all_sites", False) is True:
                    # hiçbir yöntem olmadıysa doğrudan bağlantı gibi davran (yavaş sunucular bozulmasın)
                    sr, sw = await open_any(ips, port)
                    if sw is None:
                        return
                    sw.write(rec)
                    await sw.drain()
                else:
                    return
            else:
                sr, sw = await open_any(ips, port)
                if sw is None:
                    return
                sw.write(rec)
                await sw.drain()
        else:
            sr, sw = await open_any(ips, port)
            if sw is None:
                cw.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                await cw.drain()
                return
            cw.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            await cw.drain()

        if args.verbose:
            mode = meta.get("strat") or ("frag" if frag else "düz")
            tgt_ip = meta.get("ip") or ips[0]
            print(f"[+] (proxy:{args.port}) {host}:{port} -> {tgt_ip} ({mode})")
        close_info = await relay(cr, cw, sr, sw, up, dn)
        dt = time.monotonic() - t0
        if meta and dn[0] < 4096 and dt < 2.0 and ("sunucu" in close_info or args.verbose):
            print(f"[!] (proxy:{args.port}) {host}:{port} -> {meta.get('ip')} erken kapandı: "
                  f"CH={rec_len}b, strat={meta.get('strat')}, ilk={meta.get('first_hex')}({meta.get('first_len')}b), "
                  f"↑{up[0]} ↓{dn[0]}b ({dt:.2f}s), sebep={close_info}")
    except Exception as e:
        if args.verbose:
            print(f"[proxy:{args.port}] {host}:{port} kapandı/hata: {type(e).__name__}: {e}")
    finally:
        if args.verbose and host != "?" and (up[0] or dn[0]):
            dt = time.monotonic() - t0
            print(f"[.] (proxy:{args.port}) {host}:{port} bitti: ↑{up[0]} ↓{dn[0]} bayt ({dt:.2f}s)")
        for w in (cw, sw):
            try:
                if w is not None:
                    w.close()
            except Exception:
                pass


# ----------------------------------------------------------------------------
# Tam mod (--full): yerel DNS sunucusu (UDP+TCP) + şeffaf dinleyici
# ----------------------------------------------------------------------------
_dns_cache = {}


def is_target(name):
    name = name.rstrip(".").lower()
    return any(name == d or name.endswith("." + d) for d in TARGETS)


def parse_question(data):
    pos, labels = 12, []
    while pos < len(data):
        n = data[pos]
        if n == 0:
            pos += 1
            break
        if pos + 1 + n > len(data):
            raise ValueError("eksik DNS etiketi")
        labels.append(data[pos + 1:pos + 1 + n].decode("ascii", "ignore"))
        pos += n + 1
    if pos + 4 > len(data):
        raise ValueError("eksik DNS sorgu tipi")
    qtype = struct.unpack(">H", data[pos:pos + 2])[0]
    return ".".join(labels), qtype, pos + 4


def local_answer(data, qtype, qend, target_ip="127.0.0.1"):
    answers, n = b"", 0
    if qtype == 1:
        answers = b"\xc0\x0c\x00\x01\x00\x01\x00\x00\x00\x1e\x00\x04" + socket.inet_aton(target_ip)
        n = 1
    return data[:2] + struct.pack(">HHHHH", 0x8180, 1, n, 0, 0) + data[12:qend] + answers


def _doh_raw(url, packet):
    try:
        q = base64.urlsafe_b64encode(packet).rstrip(b"=").decode()
        resp = _doh_get(url, f"dns={q}", "application/dns-message")
        if len(resp) <= 12:
            raise ValueError(f"kısa DNS yanıtı ({len(resp)} bayt)")
        _mark_doh_ok(url)
        return resp
    except Exception as e:
        _mark_doh_fail(url, e)
        return None


def _udp_raw(packet):
    for srv in ("8.8.8.8", "9.9.9.9", "208.67.222.222", "1.1.1.1"):
        s = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(2)
            s.sendto(packet, (srv, 53))
            data, _ = s.recvfrom(4096)
            if len(data) > 12:
                return data
        except Exception:
            continue
        finally:
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass
    return None


async def _race_doh_raw(urls, packet):
    loop = asyncio.get_running_loop()
    futs = [loop.run_in_executor(_dns_executor, _doh_raw, u, packet) for u in urls]
    try:
        for f in asyncio.as_completed(futs):
            r = await f
            if r and len(r) > 12:
                return r
    finally:
        for f in futs:
            f.cancel()
    return None


async def _forward_dns_uncached(key, data, verbose=False):
    now = time.time()
    primary, backup = _pick_providers(DOH_WIRE, now, width=2)
    resp = await _race_doh_raw(primary, data)
    if resp is None and backup:
        resp = await _race_doh_raw(backup[:2], data)
        if resp is None and len(backup) > 2:
            resp = await _race_doh_raw(backup[2:], data)
    if resp is None:
        loop = asyncio.get_running_loop()
        resp = await loop.run_in_executor(_dns_executor, _udp_raw, data)
        if verbose and resp is None:
            print("[dns] dış sorgu hem DoH hem UDP üzerinden başarısız oldu")
    if not resp:
        return None
    if len(_dns_cache) > 2000:
        _dns_cache.clear()
    _dns_cache[key] = (time.time() + 60, resp[2:])
    return resp[2:]


async def forward_dns(data, verbose=False):
    key = data[2:]
    hit = _dns_cache.get(key)
    if hit and hit[0] > time.time():
        return data[:2] + hit[1]
    inflight = _inflight_raw.get(key)
    if inflight is not None:
        body = await asyncio.shield(inflight)
        return (data[:2] + body) if body else None
    task = asyncio.create_task(_forward_dns_uncached(key, data, verbose))
    _inflight_raw[key] = task
    try:
        body = await asyncio.shield(task)
        return (data[:2] + body) if body else None
    finally:
        if _inflight_raw.get(key) is task:
            _inflight_raw.pop(key, None)


async def build_dns_response(data, target_ip, verbose=False):
    if len(data) < 17:
        return None
    name, qtype, qend = parse_question(data)
    if is_target(name):
        if verbose and qtype == 1:
            print(f"[dns] {name} -> {target_ip}")
        return local_answer(data, qtype, qend, target_ip)
    return await forward_dns(data, verbose=verbose)


class DnsProto(asyncio.DatagramProtocol):
    def __init__(self, target_ip="127.0.0.1", verbose=False):
        self.target_ip = target_ip
        self.verbose = verbose
        self.t = None

    def connection_made(self, transport):
        self.t = transport

    def error_received(self, exc):
        if getattr(exc, "winerror", None) in (1234, 10054):
            return
        if self.verbose:
            print(f"[dns-udp] hata: {exc}")

    def datagram_received(self, data, addr):
        task = asyncio.create_task(self._answer(data, addr))
        _bg_tasks.add(task)                       # güçlü referans: görev yarıda GC olmasın
        task.add_done_callback(_bg_tasks.discard)

    async def _answer(self, data, addr):
        try:
            resp = await build_dns_response(data, self.target_ip, self.verbose)
            if resp and self.t is not None:
                self.t.sendto(resp, addr)
        except Exception as e:
            if self.verbose:
                print(f"[dns-udp] paket hatası: {e}")


async def handle_dns_tcp(cr, cw, target_ip, verbose=False):
    try:
        while True:
            lb = await asyncio.wait_for(cr.readexactly(2), 10)
            ln = struct.unpack(">H", lb)[0]
            if ln == 0 or ln > 4096:
                break
            data = await asyncio.wait_for(cr.readexactly(ln), 10)
            resp = await build_dns_response(data, target_ip, verbose)
            if not resp:
                break
            cw.write(struct.pack(">H", len(resp)) + resp)
            await cw.drain()
    except Exception:
        pass
    finally:
        try:
            cw.close()
        except Exception:
            pass


async def handle_transparent(cr, cw, args, listen_port=443):
    sw = None
    host = "?"
    t0 = time.monotonic()
    up = [0]
    dn = [0]
    try:
        rec, is_tls = await read_tls_client_hello(cr, timeout=15)
        rec_len = len(rec)
        if not is_tls or rec[0] != 0x16 or rec_len <= 5:
            print(f"[!] (şeffaf:{listen_port}) TLS olmayan/geçersiz paket "
                  f"(ilk={rec[:6].hex()}, {rec_len}b), kapatıldı")
            return
        s = find_sni(rec)
        if not s:
            print(f"[!] (şeffaf:{listen_port}) ClientHello içinde SNI bulunamadı ({rec_len}b)")
            return
        host = rec[s[0]:s[0] + s[1]].decode("ascii", "ignore").lower()
        if not is_target(host):
            print(f"[!] (şeffaf:{listen_port}) hedef dışı SNI reddedildi: {host}")
            return
        ips = await resolve(host)
        if not ips:
            print(f"[x] (şeffaf:{listen_port}) DNS çözülemedi: {host}")
            return
        if mitm_wants(host, rec):
            await handle_mitm(cr, cw, rec, host, ips, listen_port, args, f"şeffaf:{listen_port}")
            return
        up[0] += rec_len
        meta = {}
        res = await connect_with_strategies(host, ips, listen_port, rec, args, meta=meta)
        if res is None:
            return
        sr, sw, data = res
        dn[0] += len(data)
        cw.write(data)
        await cw.drain()
        if args.verbose:
            print(f"[+] (şeffaf:{listen_port}) {host} -> {meta.get('ip', ips[0])} ({meta.get('strat', '?')})")
        close_info = await relay(cr, cw, sr, sw, up, dn)
        dt = time.monotonic() - t0
        if dn[0] < 4096 and dt < 2.0 and ("sunucu" in close_info or args.verbose):
            print(f"[!] (şeffaf:{listen_port}) {host} -> {meta.get('ip')} erken kapandı: "
                  f"CH={rec_len}b, strat={meta.get('strat')}, ilk={meta.get('first_hex')}({meta.get('first_len')}b), "
                  f"↑{up[0]} ↓{dn[0]}b ({dt:.2f}s), sebep={close_info}")
    except Exception as e:
        if args.verbose:
            print(f"[şeffaf:{listen_port}] {host} hata: {type(e).__name__}: {e}")
    finally:
        if args.verbose and host != "?" and (up[0] or dn[0]):
            dt = time.monotonic() - t0
            print(f"[.] (şeffaf:{listen_port}) {host} bitti: ↑{up[0]} ↓{dn[0]} bayt ({dt:.2f}s)")
        for w in (cw, sw):
            try:
                if w is not None:
                    w.close()
            except Exception:
                pass


async def handle_transparent_http(cr, cw, args):
    sw = None
    try:
        head = await asyncio.wait_for(cr.readuntil(b"\r\n\r\n"), 10)
        host = None
        for line in head.split(b"\r\n")[1:]:
            if line.lower().startswith(b"host:"):
                host = line.split(b":", 1)[1].strip().decode("ascii", "ignore")
                host = host.split(":", 1)[0].lower()
                break
        if not host or not is_target(host):   # ör. "Host: 127.0.0.1" kendine sonsuz döngü kurardı
            return
        ips = await resolve(host)
        if not ips:
            return
        sr, sw = await open_any(ips, 80)
        if sw is None:
            return
        sw.write(head)
        await sw.drain()
        if args.verbose:
            print(f"[+] (http:80) {host}")
        await relay(cr, cw, sr, sw)
    except Exception:
        pass
    finally:
        for w in (cw, sw):
            try:
                if w is not None:
                    w.close()
            except Exception:
                pass


_cleanup_fns = []
_hook_installed = False


def _run_cleanups():
    for fn in list(_cleanup_fns):
        try:
            fn()
        except Exception:
            pass


def install_exit_hook(fn):
    global _hook_installed
    if fn not in _cleanup_fns:
        _cleanup_fns.append(fn)
    if _hook_installed:
        return
    _hook_installed = True
    atexit.register(_run_cleanups)
    backend().install_console_hooks(_run_cleanups)


async def start_full(args):
    global _FULL_ACTIVE
    be = backend()
    if not be.full_supported:
        print(_tr("full_unsupported"))
        return None
    if not be.is_privileged():
        print(be.privilege_hint or _tr("need_root"))
        return None
    be.targets = list(TARGETS)
    opened = []
    try:
        result = await _open_full(args, be, opened)
    except BaseException:            # iptal dahil
        for o in opened:
            o.close()
        raise
    return result


async def _open_full(args, be, opened):
    loop = asyncio.get_running_loop()

    target_ip = None
    last_err = None
    for cand in ("127.0.0.1", "127.0.10.1"):
        try:
            srv = await asyncio.start_server(
                lambda r, w: handle_transparent(r, w, args, 443), cand, 443)
            opened.append(srv)
            target_ip = cand
            break
        except OSError as e:
            last_err = last_err or e

    if target_ip is None:
        owner = backend().port_owner(443, "tcp")
        who = f" Tutucu süreç: {owner}." if owner else " (IIS, VMware, Docker, Skype veya başka bir VPN olabilir.)"
        print(f"443 portu açılamadı ({last_err}).{who}")
        return None

    if target_ip != "127.0.0.1":
        print(f"[BİLGİ] 127.0.0.1:443 dolu olduğu için şeffaf dinleyici {target_ip}:443 üzerinde açıldı.")

    try:
        opened.append(await asyncio.start_server(
            lambda r, w: handle_transparent_http(r, w, args), target_ip, 80))
    except OSError:
        if args.verbose:
            print(f"[bilgi] {target_ip}:80 açılamadı (isteğe bağlı, devam ediliyor)")

    for extra_port in (2053, 2083, 8443):
        try:
            opened.append(await asyncio.start_server(
                lambda r, w, p=extra_port: handle_transparent(r, w, args, p), target_ip, extra_port))
        except OSError:
            pass

    try:
        t, _ = await loop.create_datagram_endpoint(
            lambda: DnsProto(target_ip=target_ip, verbose=args.verbose),
            local_addr=("127.0.0.1", 53))
        opened.append(t)
    except OSError as e:
        owner = backend().port_owner(53, "udp")
        who = f" Tutucu süreç: {owner}." if owner else " (Mobil Hotspot / ICS / Hyper-V / WSL / Docker olabilir.)"
        print(f"53 UDP portu açılamadı ({e}).{who}")
        for o in opened:
            o.close()
        return None

    try:
        opened.append(await asyncio.start_server(
            lambda r, w: handle_dns_tcp(r, w, target_ip, args.verbose), "127.0.0.1", 53))
    except OSError:
        if args.verbose:
            print("[bilgi] 127.0.0.1:53 TCP açılamadı (yalnızca UDP 53 aktif)")

    v6_bound = False
    try:
        t6, _ = await loop.create_datagram_endpoint(
            lambda: DnsProto(target_ip=target_ip, verbose=args.verbose),
            local_addr=("::1", 53))
        opened.append(t6)
        v6_bound = True
    except OSError:
        pass

    # Önceki çökmeden kalan ayarı temizle. Portlar alındıktan SONRA: ikinci bir kopya
    # çalışan kopyanın DNS ayarını bozmasın.
    be.dns_restore()
    install_exit_hook(be.dns_restore)
    try:
        be.dns_apply(use_v6=v6_bound, verbose=args.verbose)
    except Exception as e:
        print(f"DNS ayarlanamadı: {e}")
        be.dns_restore()
        for o in opened:
            o.close()
        return None

    _FULL_ACTIVE = True
    print(be.full_started_message)
    return opened


# ----------------------------------------------------------------------------
# Tanı modu
# ----------------------------------------------------------------------------
def make_client_hello(host):
    ctx = ssl.create_default_context()
    inc, out = ssl.MemoryBIO(), ssl.MemoryBIO()
    obj = ctx.wrap_bio(inc, out, server_hostname=host)
    try:
        obj.do_handshake()
    except ssl.SSLWantReadError:
        pass
    return out.read()


def make_client_hello_tls12(host):
    ctx = ssl.create_default_context()
    ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    inc, out = ssl.MemoryBIO(), ssl.MemoryBIO()
    obj = ctx.wrap_bio(inc, out, server_hostname=host)
    try:
        obj.do_handshake()
    except ssl.SSLWantReadError:
        pass
    return out.read()


def _has_server_hello_done(buf):
    pos = 0
    while pos + 5 <= len(buf):
        rtype = buf[pos]
        rlen = struct.unpack(">H", buf[pos + 3:pos + 5])[0]
        if pos + 5 + rlen > len(buf):
            break
        rec = buf[pos + 5:pos + 5 + rlen]
        if rtype == 0x16:
            hpos = 0
            while hpos + 4 <= len(rec):
                htype = rec[hpos]
                hlen = (rec[hpos + 1] << 16) | (rec[hpos + 2] << 8) | rec[hpos + 3]
                if htype == 0x0E and hlen == 0:
                    return True
                hpos += 4 + hlen
        pos += 5 + rlen
    return False


async def _test_tls12_flight(ip, port, rec, strat, delay, rcvbuf=None):
    sw = None
    buf = bytearray()
    try:
        if rcvbuf is not None:
            loop = asyncio.get_running_loop()
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.setblocking(False)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, rcvbuf)
            await asyncio.wait_for(loop.sock_connect(s, (ip, port)), 5)
            sr, sw = await asyncio.open_connection(sock=s)
        else:
            sr, sw = await asyncio.wait_for(asyncio.open_connection(ip, port), 5)
        await send_strategy(sw, rec, strat, delay)
        deadline = time.monotonic() + (4.5 if strat["disorder"] else 3.0)
        while time.monotonic() < deadline:
            rem = max(0.2, deadline - time.monotonic())
            chunk = await asyncio.wait_for(sr.read(65536), rem)
            if not chunk:
                return len(buf), "erken EOF"
            buf.extend(chunk)
            if buf[:5] == b"HTTP/":
                return len(buf), "engel sayfası"
            if buf[0] == 0x15:
                return len(buf), "TLS uyarısı"
            if _has_server_hello_done(buf):
                return len(buf), "TAMAM (ServerHelloDone)"
        return len(buf), "eksik/zaman aşımı"
    except asyncio.TimeoutError:
        return len(buf), "eksik/zaman aşımı"
    except ConnectionError as e:
        return len(buf), f"RST ({type(e).__name__})"
    except OSError as e:
        return len(buf), str(e)
    finally:
        if sw is not None:
            try:
                sw.close()
            except Exception:
                pass


async def run_test(args):
    print("=== DNS testi ===")
    resolved = {}
    for host in ("discord.com", "updates.discord.com", "stable.dl2.discordapp.net",
                 "gateway.discord.gg", "roblox.com"):
        ips = await resolve(host)
        resolved[host] = ips
        print(f"  {host:27} -> {', '.join(ips) if ips else 'ÇÖZÜLEMEDİ'}")
    if not any(resolved.values()):
        print("\nDNS hiç çözülemedi: DoH sağlayıcılarına erişim engelli olabilir. İnternet bağlantını kontrol et.")
        return
    print("\n=== Yöntem testi (TLS el sıkışması, 443) ===")
    working = {}
    for host in ("discord.com", "updates.discord.com", "stable.dl2.discordapp.net", "roblox.com"):
        ips = resolved.get(host) or await resolve(host)
        if not ips:
            continue
        rec = make_client_hello(host)
        print(f"{host} ({ips[0]})")
        for strat in STRATS:
            sr, sw, data, why = await attempt(ips[0], 443, rec, strat, args.delay)
            if sr is not None:
                sw.close()
                working.setdefault(host, []).append(strat["name"])
            print(f"  {strat['name']:22} "
                  f"{'ÇALIŞIYOR (' + str(len(data)) + 'b)' if sr is not None else 'başarısız: ' + why}")
    upd_ips = resolved.get("updates.discord.com")
    if upd_ips:
        print(f"\n=== TLS 1.2 tam uçuş testi: updates.discord.com ({upd_ips[0]}) ===")
        rec12 = make_client_hello_tls12("updates.discord.com")
        for name, rcvbuf in (
            ("tlsrec-tcp1", None),
            ("tlsrec-mid-tcp2", None),
            ("multi", None),
            ("disorder-tlsrec", None),
            ("plain", None),
            ("tlsrec-tcp1", 512),
        ):
            nbytes, status = await _test_tls12_flight(
                upd_ips[0], 443, rec12, STRAT[name], args.delay, rcvbuf=rcvbuf)
            label = f"{name} (rcv={rcvbuf})" if rcvbuf else name
            print(f"  {label:24} {status}  ({nbytes}b)")
    print()
    good = [n for n in PROFILES["auto"] if all(n in v for v in working.values())] if working else []
    real = [n for n in good if n != "plain"]
    if real:
        print(f"Sonuç: şu yöntemler hattında çalışıyor: {', '.join(real)}")
        print(f"Elle seçmek için: python bypass.py --strategy {real[0]}")
    elif "plain" in good:
        print("Sonuç: parçalamasız bağlantı da çalışıyor, bu siteler hattında engelli görünmüyor.")
    else:
        print("Sonuç: hiçbir yöntem çalışmadı. Engel IP seviyesinde olabilir; bu durumda parçalama yetmez.")


# ----------------------------------------------------------------------------
# Windows sistem proxy (PAC) ayarı
# ----------------------------------------------------------------------------
def restore_saved_pac():
    """Çökme sonrası: kayıtlı eski sistem proxy ayarını (varsa) geri yükler."""
    try:
        backend().restore_saved_pac()
    except Exception:
        pass


def _bypass_already_running(port):
    """127.0.0.1:port üzerinde başka bir Bypass kopyası mı dinliyor?"""
    try:
        with socket.create_connection(("127.0.0.1", port), 1) as s:
            s.settimeout(1)
            s.sendall(b"GET /proxy.pac HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
            buf = b""
            while len(buf) < 8192:
                chunk = s.recv(4096)
                if not chunk:
                    break
                buf += chunk
        return b"FindProxyForURL" in buf and (b"bypass-pac" in buf or b"discord.com" in buf)
    except OSError:
        return False


def reset_runtime():
    """Motor aynı süreçte yeniden başlatılırken eski olay döngüsüne ait durumu temizler (GUI)."""
    global _FULL_ACTIVE
    _FULL_ACTIVE = False
    for store in (_inflight_a, _inflight_raw, _cache, _dns_cache, _mitm_seen, _mitm_err_seen, _bg_tasks):
        store.clear()


async def main(args):
    global _VERBOSE, _FULL_ACTIVE
    _VERBOSE = args.verbose
    os.environ["BYPASS_DNS_MODE"] = getattr(args, "dns_mode", "auto")

    if args.test:
        await run_test(args)
        return
    if args.restore:
        be = backend()
        if be.has_backup() or be.always_restore:
            be.dns_restore()
        else:
            print("Geri alınacak DNS yedeği yok, DNS ayarların zaten normal.")
        restore_saved_pac()
        mitm_remove()
        return

    if _bypass_already_running(args.port):
        print(f"[HATA] Bypass zaten çalışıyor (port {args.port}). Önce diğer pencereyi/servisi kapat.")
        return

    server = None
    last_err = None
    first_port = args.port
    for p in range(args.port, min(args.port + 10, 65536)):
        try:
            server = await asyncio.start_server(
                lambda r, w: handle(r, w, args), "127.0.0.1", p)
            if p != args.port:
                print(f"[BİLGİ] {args.port} portu doluydu, {p} portu seçildi.")
                if args.port == 8080:
                    print("[UYARI] Discord kısayolunda --proxy-server=http://127.0.0.1:8080 varsa "
                          f"8080 yerine {p} portuna bağlanamaz.")
                args.port = p
            break
        except OSError as e:
            last_err = e

    if server is None:
        print(f"Port {args.port}-{args.port + 9} açılamadı: {last_err}\nBaşka bir port dene: --port 8181")
        return

    if not args.no_mitm:
        mitm_setup(args.verbose)   # yalnızca Windows'ta etkin (diğerlerinde False döner)

    pac_url = f"http://127.0.0.1:{args.port}/proxy.pac?v={int(time.time())}"   # tarayıcı eski PAC'ı kullanmasın
    old_pac = None
    changed = False

    def restore_pac():
        nonlocal changed
        if changed:
            changed = False
            try:
                backend().set_pac(old_pac)
                print("Sistem proxy ayarı geri alındı.")
            except Exception:
                pass

    full = None
    try:
        if backend().system_proxy_supported and not args.no_system:
            if args.port == first_port:
                restore_saved_pac()        # önceki çökmeden kalan kendi ayarımızı "eski ayar" sanma
            try:
                old_pac = backend().set_pac(pac_url)
                changed = True
                install_exit_hook(restore_pac)
                print("Sistem proxy ayarı (PAC) açıldı, kapanırken geri alınacak.")
            except Exception as e:
                print(f"Sistem proxy ayarlanamadı ({e}). Elle ayarla: {pac_url}")
        else:
            print(f"Sistem proxy'ni şu PAC adresine ayarla: {pac_url}")
            print(f"veya doğrudan HTTP proxy olarak 127.0.0.1:{args.port} kullan.")

        if args.full:
            full = await start_full(args)
            if full is None:
                return

        print(f"Hazır: 127.0.0.1:{args.port}  profil={args.profile}  strateji={args.strategy}")
        if getattr(args, "all_sites", False) is True:
            print("Tüm siteler modu açık: yerel ağ dışındaki trafik Bypass üzerinden geçiyor.")
        print("Çalışan yöntem otomatik bulunacak.")
        on_ready = getattr(args, "on_ready", None)
        if callable(on_ready):
            on_ready()
        # "async with server" kullanılmıyor: Python 3.12+ kapanışta açık bağlantıların bitmesini bekler
        await asyncio.Event().wait()
    finally:
        server.close()
        if full is not None:
            backend().dns_restore()
            for o in full:
                try:
                    o.close()
                except Exception:
                    pass
        _FULL_ACTIVE = False
        restore_pac()
        if restore_pac in _cleanup_fns:
            _cleanup_fns.remove(restore_pac)
        mitm_remove()


def parse():
    p = argparse.ArgumentParser(description="Discord/Roblox erişim engeli aşıcı yerel proxy")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--profile", choices=sorted(PROFILES), default="auto",
                   help="deneme sırası: auto (varsayılan) veya vodafone")
    p.add_argument("--strategy", choices=["auto", "off"] + [s["name"] for s in STRATS],
                   default="auto", help="tek bir yöntemi zorla (varsayılan: auto = hepsini sırayla dene)")
    p.add_argument("--delay", type=float, default=0.02, help="parçalar arası bekleme (sn)")
    p.add_argument("--frag-ports", default="443", help="parçalanacak portlar, virgülle")
    p.add_argument("--no-system", action="store_true", help="Windows sistem proxy'sine dokunma")
    p.add_argument("--all-sites", action="store_true",
                   help="yalnızca Discord/Roblox değil, erişime engelli tüm siteler (sistem proxy üzerinden)")
    p.add_argument("--test", action="store_true", help="hangi yöntemin çalıştığını test et ve çık")
    p.add_argument("--full", action="store_true",
                   help="tam mod: yerel DNS + şeffaf dinleyici (Discord uygulaması/güncelleyici/Roblox için, yönetici gerekir)")
    p.add_argument("--restore", action="store_true",
                   help="tam mod temiz kapanmadıysa DNS ayarlarını geri al")
    p.add_argument("--no-mitm", action="store_true",
                   help="TLS 1.2 köprüsünü (geçici yerel sertifika) kapat")
    p.add_argument("--dns-mode", choices=["auto", "resolved", "nm", "resolver", "networksetup"],
                   default="auto", help="Linux/macOS: DNS yöntemi (varsayılan: otomatik)")
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args()
    if not 1 <= a.port <= 65535:
        p.error("--port 1-65535 arasında olmalı")
    try:
        a.frag_ports = {int(x) for x in a.frag_ports.split(",") if x.strip()}
    except ValueError:
        p.error("--frag-ports virgülle ayrılmış sayılar olmalı")
    return a


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")   # Türkçe harfler eski kod sayfasında çökmesin
        except Exception:
            pass
    try:
        asyncio.run(main(parse()))
    except KeyboardInterrupt:
        print("\nKapatıldı.")
