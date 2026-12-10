"""互動 HTML 報告、auto 模式時段判斷、名稱整理的測試。"""
import datetime
import json
import os
import shutil
import sys
import tempfile
import unittest

from _load import load, ROOT, FIX

sys.path.insert(0, ROOT)
scan = load("trader-scanner", "scan")
import report  # noqa: E402

DT = datetime.datetime
DAILY = os.path.join(FIX, "trader-scanner", "daily-spark-2026-10-19.json")


class Names(unittest.TestCase):
    def test_clean_name(self):
        self.assertEqual(scan.clean_name("Cisco Systems, Inc. - Common Stock"), "Cisco Systems, Inc.")
        self.assertEqual(scan.clean_name("Nu Holdings Ltd. Class A Ordinary Shares"), "Nu Holdings Ltd.")
        self.assertEqual(scan.clean_name("TENCENT"), "TENCENT")


class Phase(unittest.TestCase):
    def test_market_phase(self):
        until = datetime.time(15, 30)
        self.assertEqual(scan.market_phase("us", scan.parse_now("2026-12-10 07:00"), 15, until)[0], "pre")
        self.assertIn("22:30", scan.market_phase("us", scan.parse_now("2026-12-10 07:00"), 15, until)[1])
        self.assertEqual(scan.market_phase("us", scan.parse_now("2026-12-10 09:40"), 15, until)[0], "early")
        self.assertEqual(scan.market_phase("us", scan.parse_now("2026-12-10 10:15"), 15, until)[0], "open")
        self.assertEqual(scan.market_phase("us", scan.parse_now("2026-12-10 15:45"), 15, until)[0], "late")
        self.assertEqual(scan.market_phase("us", scan.parse_now("2026-12-12 10:15"), 15, until)[0], "closed")
        self.assertEqual(scan.market_phase("hk", scan.parse_now("2026-12-10 10:15", "hk"), 15, until)[0], "open")
        self.assertEqual(scan.market_phase("hk", scan.parse_now("2026-02-17 10:15", "hk"), 15, until)[0], "closed")


class Report(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_daily_report_is_self_contained(self):
        out = os.path.join(self.d, "wl.json")
        html = os.path.join(self.d, "r.html")
        code = scan.main(["daily", "--offline", DAILY, "--now", "2026-10-19 09:00", "--min-volume", "0",
                          "--min-price", "0", "--out", out, "--report", html, "--quiet"])
        self.assertEqual(code, 0)
        doc = json.load(open(out, encoding="utf-8"))
        self.assertEqual(len(doc["hits"][0]["spark"]), scan.SPARK_N)
        text = open(html, encoding="utf-8").read()
        self.assertIn("美股掃描結果", text)
        self.assertIn("hkiei-stock-scanner", text)
        self.assertIn("判定方法", text)
        import re
        self.assertIsNone(re.search(r'(src|href)="https?://(?!hkiei\.com|signup\.hkiei\.com)', text))  # 只連結投創教育網站
        self.assertIsNone(re.search(r'<(script|link|img)[^>]+(src|href)="https?://', text))       # 不載入任何外部資源
        self.assertIn("https://signup.hkiei.com/ringo_webinar_tradernews_aiskill", text)
        self.assertIn("報名炒房交易員訓練導師Ringo的【環球市場短炒策略線上教學】", text)
        self.assertIn('href="https://hkiei.com"', text)
        self.assertIn("未經人手審核，並不代表投創教育及相關人士的立場", text)
        self.assertIn("並非投資邀約", text)
        self.assertIn("概不負責", text)
        self.assertIn('src="data:image/png;base64,', text)                                     # 標誌已嵌入
        data = json.loads(text.split('<script id="data" type="application/json">')[1].split("</script>")[0])
        us = data["markets"][0]
        self.assertEqual(us["id"], "us")
        self.assertEqual(len(us["daily"]["hits"]), 15)

    def test_script_injection_is_escaped(self):
        doc = {"mode": "daily", "market": "us", "status": "ok", "universe": 1, "scanned": 1, "failed": 0, "ohlcv": 0,
               "as_of": "2026-12-09 close", "hits": [{"symbol": "X", "name": "</script><script>alert(1)</script>",
                                                       "setups": ["oversold"], "market": "us", "price": 1, "rsi": 20}]}
        html = report.build([doc])
        self.assertNotIn("</script><script>alert(1)", html)

    def test_failed_scan_is_shown_as_failure(self):
        doc = {"mode": "daily", "market": "us", "status": "failed", "universe": 4, "scanned": 0, "failed": 4,
               "ohlcv": 0, "as_of": None, "hits": [], "fail_reasons": [["無法連線 Yahoo（網絡問題）", 4]]}
        html = report.build([doc], {"us": "美股尚未開市"})
        self.assertIn('"status": "failed"', html)
        self.assertIn("這不代表沒有訊號", html)


if __name__ == "__main__":
    unittest.main()
