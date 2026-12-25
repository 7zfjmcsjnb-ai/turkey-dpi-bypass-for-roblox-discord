"""Düzeltilen hataların tekrar etmemesi için testler."""
import asyncio
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bypass                      # noqa: E402
import bypass_mobile as bm         # noqa: E402
from platforms import windows      # noqa: E402

os.environ.pop("BYPASS_MOBILE", None)
import platforms                   # noqa: E402
platforms._backend = None


class CoreRegressions(unittest.IsolatedAsyncioTestCase):
    def test_truncated_sni_is_rejected(self):
        hello = bypass.make_client_hello("discord.com")
        start, length = bypass.find_sni(hello)
        self.assertIsNone(bypass.find_sni(hello[:start + length - 1]))

    def test_multi_record_input_is_not_resplit(self):
        hello = bypass.make_client_hello("discord.com")
        raw = b"".join(bypass.tls_split(hello, [40]))
        for strat in bypass.STRATS:
            self.assertEqual(b"".join(bypass.plan_segments(raw, strat)), raw, strat["name"])

    async def test_bad_second_record_header_is_not_lost(self):
        hello = bypass.make_client_hello("discord.com")
        first = bypass.tls_split(hello, [40])[0]
        junk = b"\x17\x03\x03\x00\x01"
        reader = asyncio.StreamReader()
        reader.feed_data(first + junk)
        raw, is_tls = await bypass.read_tls_client_hello(reader)
        self.assertEqual((raw, is_tls), (first + junk, True))

    async def test_strategy_off_means_plain_only(self):
        tried = []

        async def fake(ip, port, rec, strat, delay):
            tried.append(strat["name"])
            return None, None, None, "x"

        args = mock.MagicMock(strategy="off", verbose=False)
        with mock.patch.object(bypass, "attempt", fake), mock.patch.object(bypass, "print", create=True):
            await bypass.connect_with_strategies("discord.com", ["1.1.1.1"], 443, b"", args)
        self.assertEqual(tried, ["plain"])


class MobileRegressions(unittest.TestCase):
    def test_failed_start_is_not_cached_and_stop_restores_print(self):
        with mock.patch.object(bm.MobileService, "start_async", side_effect=OSError("boom")):
            with self.assertRaises(RuntimeError):
                bm.start()
        self.assertIsNone(bm._service)
        self.assertGreater(bm.start(), 0)
        bm.stop()
        self.assertNotIn("print", bypass.__dict__)


class WindowsBackupRegressions(unittest.TestCase):
    def run_restore(self, content):
        calls = []

        def fake_ps(script, timeout=40):
            calls.append(script)
            return mock.MagicMock(returncode=0)

        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "dns_backup.json")
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            with mock.patch.object(windows, "BACKUP", path), mock.patch.object(windows, "_ps", fake_ps), \
                 mock.patch("subprocess.run"), mock.patch("builtins.print"):
                windows.dns_restore()
            return calls, os.listdir(td)

    def test_corrupt_backup_resets_adapters_and_is_kept(self):
        calls, files = self.run_restore('[{"Index": 8,')
        self.assertIn("-ResetServerAddresses", calls[0])
        self.assertEqual(files, ["dns_backup.json.corrupt"])

    def test_loopback_is_never_saved_as_original_dns(self):
        out = json.dumps({"Adapters": [{"Index": 8, "Name": "Wi-Fi", "IfType": 71,
                                        "Static": "127.0.0.1", "Static6": "::1"}]})
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "dns_backup.json")
            with mock.patch.object(windows, "BACKUP", path), mock.patch("subprocess.run"), \
                 mock.patch.object(windows, "_ps", return_value=mock.MagicMock(returncode=0, stdout=out)):
                windows.dns_apply()
            with open(path, encoding="utf-8") as f:
                saved = json.load(f)
        self.assertEqual((saved[0]["Static"], saved[0]["Static6"]), ("", ""))


if __name__ == "__main__":
    unittest.main()
