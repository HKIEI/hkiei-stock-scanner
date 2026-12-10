"""改良版新增功能的測試：港股、時區、失敗處理、完整日線圖形態、相對大市。"""
import datetime
import io
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout, redirect_stderr

from _load import load

scan = load("trader-scanner", "scan")
DT = datetime.datetime
D = datetime.date
EPOCH = DT(1970, 1, 1)


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = scan.main(argv)
    return code, out.getvalue(), err.getvalue()


def hk_ts(text):
    return int((DT.strptime(text, "%Y-%m-%d %H:%M") - datetime.timedelta(hours=8) - EPOCH).total_seconds())


def hk_5m(day, closes_by_time):
    """{'09:30': close, ...} -> v8 風格 series（香港時間）。None = 午休空K。"""
    t, c, h, l, v = [], [], [], [], []
    for hhmm, x in closes_by_time:
        t.append(hk_ts("%s %s" % (day, hhmm)))
        c.append(x)
        h.append(None if x is None else x + 0.1)
        l.append(None if x is None else x - 0.1)
        v.append(None if x is None else 1000)
    return {"t": t, "c": c, "h": h, "l": l, "o": None, "v": v, "meta": {}}


def hk_day_grid(day, price_fn, until="16:05"):
    rows = []
    t = DT.strptime(day + " 09:30", "%Y-%m-%d %H:%M")
    end = DT.strptime(day + " " + until, "%Y-%m-%d %H:%M")
    k = 0
    while t <= end:
        hhmm = t.strftime("%H:%M")
        lunch = "12:00" <= hhmm < "13:00" or hhmm == "16:00"
        rows.append((hhmm, None if lunch else price_fn(k)))
        t += datetime.timedelta(minutes=5)
        k += 1
    return rows


def daily_series(n=40, start=D(2026, 10, 1), market="us", last=None):
    """n 個交易日的日線數據，價格平穩；last = 最後一日的 (o, h, l, c, v)。"""
    t, o, h, l, c, v = [], [], [], [], [], []
    d = start
    while len(t) < n:
        if d.weekday() < 5:
            hour = 9 if market == "hk" else 13  # 當地早上
            stamp = DT.combine(d, datetime.time(hour, 30))
            t.append(int((stamp - EPOCH).total_seconds()))
            k = len(t)
            base = 100 + (k % 3) * 0.5
            o.append(base)
            h.append(base + 2 - (0.05 * (k % 5)))
            l.append(base - 2 + (0.05 * (k % 5)))
            c.append(base + 0.2)
            v.append(1000000.0)
        d += datetime.timedelta(days=1)
    if last:
        o[-1], h[-1], l[-1], c[-1], v[-1] = last
    return {"t": t, "o": o, "h": h, "l": l, "c": c, "v": v,
            "meta": {"regularMarketPrice": c[-1], "regularMarketVolume": v[-1]}}


class Symbols(unittest.TestCase):
    def test_hk_codes_are_normalised(self):
        for raw in ("700", "0700", "00700", "0700.hk", " 700.HK "):
            self.assertEqual(scan.norm_symbol(raw), "0700.HK", raw)
        self.assertEqual(scan.norm_symbol("9988"), "9988.HK")
        self.assertEqual(scan.norm_symbol("80737"), "80737.HK")
        self.assertEqual(scan.norm_symbol("brk.b"), "BRK.B")
        self.assertEqual(scan.norm_symbol("^hsi"), "^HSI")

    def test_yahoo_round_trip(self):
        self.assertEqual(scan.to_yahoo("0700.HK"), "0700.HK")      # 原版會變成 0700-HK，取不到數據
        self.assertEqual(scan.to_yahoo("BRK.B"), "BRK-B")
        self.assertEqual(scan.from_yahoo("BRK-B"), "BRK.B")
        self.assertEqual(scan.from_yahoo("0700.HK"), "0700.HK")
        self.assertEqual(scan.chart_path("^HSI", "3mo", "1d"), "/v8/finance/chart/%5EHSI?range=3mo&interval=1d")
        self.assertEqual(scan.spark_path(["0700.HK", "BRK.B"], "1d", "5m"),
                         "/v7/finance/spark?symbols=0700.HK,BRK-B&range=1d&interval=5m")

    def test_markets(self):
        self.assertEqual(scan.market_of("0700.HK"), "hk")
        self.assertEqual(scan.market_of("^HSI"), "hk")
        self.assertEqual(scan.market_of("^GSPC"), "us")
        self.assertEqual(scan.market_of("BRK.B"), "us")
        self.assertEqual(scan.market_of("D05.SI"), "other")


class HkCalendar(unittest.TestCase):
    def test_holidays_and_half_days(self):
        self.assertFalse(scan.trading_day(D(2026, 2, 17), "hk")[0])         # 農曆年初一
        self.assertIn("清明節翌日", scan.trading_day(D(2026, 4, 6), "hk")[1])
        self.assertTrue(scan.trading_day(D(2026, 2, 17), "us")[0])          # 美股照開
        self.assertTrue(scan.trading_day(D(2026, 11, 26), "hk")[0])         # 感恩節港股照開
        self.assertEqual(scan.session(D(2026, 12, 24), "hk"), [(datetime.time(9, 30), datetime.time(12, 0))])
        self.assertEqual(len(scan.session(D(2026, 12, 10), "hk")), 2)

    def test_lunch_break_slots(self):
        day = D(2026, 12, 10)
        s = scan.slots(day, "hk", DT(2026, 12, 10, 13, 10))
        self.assertEqual(len(s), 32)                                         # 30 支上午 + 13:00、13:05
        self.assertEqual(s[29], DT(2026, 12, 10, 11, 55))
        self.assertEqual(s[30], DT(2026, 12, 10, 13, 0))
        self.assertEqual(len(scan.slots(day, "hk")), 66)

    def test_hk_time(self):
        self.assertEqual(scan.parse_now("2026-12-10 10:15", "hk"), DT(2026, 12, 10, 2, 15))
        self.assertEqual(scan.to_local(DT(2026, 12, 10, 2, 15), "hk"), DT(2026, 12, 10, 10, 15))
        self.assertEqual(scan.dual_clock(DT(2026, 12, 10, 10, 15), "us"), "美東 10:15（新加坡／香港時間 23:15）")
        self.assertEqual(scan.dual_clock(DT(2026, 10, 19, 10, 15), "us"), "美東 10:15（新加坡／香港時間 22:15）")
        self.assertEqual(scan.dual_clock(DT(2026, 12, 10, 14, 0), "us"),
                         "美東 14:00（新加坡／香港時間 12月11日 03:00）")
        self.assertEqual(scan.dual_clock(DT(2026, 12, 10, 10, 15), "hk"), "香港／新加坡時間 10:15")


class HkOrb(unittest.TestCase):
    DAY = "2026-12-10"

    def test_breakout_after_lunch_with_yahoo_gaps(self):
        # 上午橫行 100，下午 13:10 那支收 101 升穿區間高位 100.1；Yahoo 午休K及 16:00 為 None，16:05 有競價K
        def price(k):
            return 101.0 if k >= 44 else 100.0                               # k=44 即 13:10
        s = hk_5m(self.DAY, hk_day_grid(self.DAY, price))
        day = D(2026, 12, 10)
        cut = DT(2026, 12, 10, 13, 20)
        bars = scan.session_bars(s, day, cut, "hk")
        self.assertEqual(len(bars), 34)                                     # 上午 30 支 + 13:00 至 13:15
        self.assertTrue(scan.usable(bars, day, cut, 3, "hk"))
        hits, counts, _ = scan.scan_orb({"0700.HK": s}, ["0700.HK"], day, cut, 15, 0, 0, market="hk")
        self.assertEqual(counts["scanned"], 1)
        self.assertEqual((hits[0]["bar_start"], hits[0]["or_high"], hits[0]["price"]), ("13:10", 100.1, 101.0))
        full = scan.session_bars(s, day, DT(2026, 12, 10, 16, 30), "hk")
        self.assertEqual(len(full), 66)                                      # 16:05 收市競價K不計

    def test_spark_gap_goes_to_stage_two(self):
        # Yahoo spark 漏了 09:50 那支（正好是突破K），v8 有：港股第一階段不可剔除
        def price(k):
            return 101.0 if k >= 4 else 100.0                                 # k=4 即 09:50
        full = hk_5m(self.DAY, hk_day_grid(self.DAY, price, until="10:10"))
        spark = {k: (list(v) if isinstance(v, list) else v) for k, v in full.items()}
        i = [scan.ts_to_local(t, "hk").strftime("%H:%M") for t in spark["t"]].index("09:50")
        for k in ("t", "c", "h", "l", "v"):
            del spark[k][i]
        spark["h"] = spark["l"] = None
        day, cut = D(2026, 12, 10), DT(2026, 12, 10, 10, 0)
        hits, counts, _ = scan.scan_orb({"0388.HK": spark}, ["0388.HK"], day, cut, 15, 0, 0,
                                        confirm=lambda s: full, market="hk")
        self.assertEqual(counts["candidates"], 1)
        self.assertEqual(hits[0]["bar_start"], "09:50")
        # 沒有第二階段（離線 v8）時照舊從嚴
        _, counts, _ = scan.scan_orb({"0388.HK": spark}, ["0388.HK"], day, cut, 15, 0, 0, market="hk")
        self.assertEqual(counts["unusable"], 1)

    def test_window_messages_hk(self):
        until = datetime.time(15, 30)
        with self.assertRaises(scan.ScanError) as cm:
            scan.orb_window(scan.parse_now("2026-02-17 10:15", "hk"), None, 15, until, market="hk")
        self.assertIn("農曆年初一", str(cm.exception))
        with self.assertRaises(scan.ScanError) as cm:
            scan.orb_window(scan.parse_now("2026-12-24 12:30", "hk"), None, 15, until, market="hk")
        self.assertIn("12:00 收市", str(cm.exception))
        day, cut = scan.orb_window(scan.parse_now("2026-12-10 12:30", "hk"), None, 15, until, market="hk")
        self.assertEqual(cut, DT(2026, 12, 10, 12, 30))                      # 午休時間可以掃上午
        with self.assertRaises(scan.ScanError) as cm:
            scan.orb_window(scan.parse_now("2026-12-10 09:45", "hk"), None, 15, until, market="hk")
        self.assertIn("香港時間 09:45", str(cm.exception))

    def test_orb_refuses_mixed_markets(self):
        code, _, err = run(["orb", "--symbols", "TSLA,0700.HK", "--now", "2026-12-10 10:15"])
        self.assertEqual(code, 2)
        self.assertIn("一次只可以掃一個市場", err)


class DailyOhlcv(unittest.TestCase):
    NOW = DT(2026, 12, 10, 22, 0)   # UTC，美東收市後

    def test_new_setups(self):
        flat = daily_series()
        prev_c = flat["c"][-2]
        surge = daily_series(last=(prev_c * 1.04, 110.0, prev_c * 1.035, 109.0, 3000000.0))
        hits, counts, _ = scan.scan_daily({"FLAT": flat, "SURGE": surge}, ["FLAT", "SURGE"], self.NOW, 0, 0)
        self.assertEqual(counts["ohlcv"], 2)
        sur = [h for h in hits if h["symbol"] == "SURGE"][0]
        for tag in ("breakout_20d", "breakout_20d_high", "volume_surge", "gap_up"):
            self.assertIn(tag, sur["setups"])
        self.assertEqual(sur["basis"], "ohlcv")
        self.assertEqual(sur["rel_volume"], 3.0)
        self.assertGreater(sur["atr14"], 0)

    def test_nr7_and_gap_down(self):
        s = daily_series()
        c = s["c"][-2]
        s["o"][-1], s["h"][-1], s["l"][-1], s["c"][-1] = c * 0.96, c * 0.965, c * 0.955, c * 0.96
        tags, nums = scan.find_setups_ohlcv(scan.daily_bars(s, self.NOW))
        self.assertIn("gap_down", tags)
        self.assertIn("nr7", tags)

    def test_relative_strength_vs_benchmark(self):
        stock = daily_series()
        bench = daily_series()
        for i in range(-10, 0):
            stock["c"][i] = 100 + (i + 11) * 2.5                              # 最後一段大升
        stock["meta"]["regularMarketPrice"] = stock["c"][-1]
        data = {"AAA": stock, "SPY": bench}
        b = scan.bench_returns(data, self.NOW, ["us"])
        hits, _, _ = scan.scan_daily(data, ["AAA"], self.NOW, 0, 0, bench=b)
        self.assertIn("strong_vs_market", hits[0]["setups"])
        self.assertGreater(hits[0]["rs_20d"], 10)

    def test_index_skips_liquidity_floor(self):
        idx = daily_series(market="hk")
        idx["meta"]["regularMarketVolume"] = 0
        for i in range(-10, 0):
            idx["c"][i] = 80.0 - i                                            # 製造形態
        hits, counts, _ = scan.scan_daily({"^HSI": idx}, ["^HSI"], DT(2026, 12, 10, 9, 0), 5, 1000000,
                                          floors={"hk": (1.0, 0, 2e7)})
        self.assertEqual(counts["illiquid"], 0)
        self.assertEqual(counts["scanned"], 1)

    def test_hk_turnover_floor(self):
        s = daily_series(market="hk")
        s["meta"] = {"regularMarketPrice": 2.0, "regularMarketVolume": 1000000}   # 成交額 200 萬
        _, counts, _ = scan.scan_daily({"1234.HK": s}, ["1234.HK"], DT(2026, 12, 10, 9, 0), 0, 0,
                                       floors={"hk": (1.0, 0, 2e7)})
        self.assertEqual(counts["illiquid"], 1)


class Failures(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.wl = os.path.join(self.d, "watchlist.json")
        with open(self.wl, "w") as fh:
            json.dump({"mode": "daily", "hits": [{"symbol": "KEEPME"}]}, fh)
        self._get, self._sleep = scan.yahoo_get, scan.SLEEP
        scan.SLEEP = lambda s: None

    def tearDown(self):
        scan.yahoo_get, scan.SLEEP = self._get, self._sleep
        shutil.rmtree(self.d)

    def test_network_down_is_a_failure_not_no_signal(self):
        def down(path):
            raise scan.ScanError("Yahoo answered network: [Errno 8] nodename nor servname provided for %s" % path)
        scan.yahoo_get = down
        code, out, err = run(["daily", "--symbols", "NVDA,TSLA,0700.HK,^HSI", "--out", self.wl])
        self.assertEqual(code, 2)
        self.assertIn("掃描失敗：要求 4 隻，取得 0 隻圖表", err)
        self.assertIn("無法連線 Yahoo（網絡問題）（4 隻）", err)
        self.assertIn("不代表「沒有訊號」", err)
        with open(self.wl) as fh:
            self.assertEqual(json.load(fh)["hits"], [{"symbol": "KEEPME"}])       # 舊名單保留
        code, out, _ = run(["daily", "--symbols", "NVDA", "--out", self.wl, "--json"])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["status"], "failed")

    def test_unsupported_market_is_said(self):
        code, _, err = run(["daily", "--symbols", "D05.SI"])
        self.assertEqual(code, 2)
        self.assertIn("只支援美股及港股", err)


class HkUniverse(unittest.TestCase):
    def xlsx(self, rows):
        def cell(ref, val):
            return '<x:c r="%s" t="inlineStr"><x:is><x:t>%s</x:t></x:is></x:c>' % (ref, val)
        body = []
        for i, r in enumerate(rows, 1):
            body.append('<x:row r="%d">%s</x:row>' % (i, "".join(cell("%s%d" % (chr(65 + j), i), v)
                                                                  for j, v in enumerate(r) if v != "")))
        sheet = ('<?xml version="1.0"?><x:worksheet xmlns:x="http://schemas.openxmlformats.org/spreadsheetml/2006/'
                 'main"><x:sheetData>%s</x:sheetData></x:worksheet>' % "".join(body))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("xl/worksheets/sheet1.xml", sheet)
        return buf.getvalue()

    def test_build_universe_hk(self):
        H = ["Stock Code", "Name of Securities", "Category", "Sub-Category", "Board Lot", "ISIN", "Expiry Date",
             "x", "x", "x", "x", "x", "x", "x", "x", "x", "Trading Currency"]
        rows = [["List of Securities"], ["Updated as at 10/12/2026"], H]

        def rec(code, name, cat, sub, cur):
            return [code, name, cat, sub, "500", "ISIN", ""] + ["Y"] * 9 + [cur]
        rows += [rec("00001", "CKH HOLDINGS", "Equity", "Equity Securities (Main Board)", "HKD"),
                 rec("00700", "TENCENT", "Equity", "Equity Securities (Main Board)", "HKD"),
                 rec("80700", "TENCENT-R", "Equity", "Equity Securities (Main Board)", "CNY"),
                 rec("08001", "ORIENT SEC INTL", "Equity", "Equity Securities (GEM)", "HKD"),
                 rec("02800", "TRACKER FUND", "Exchange Traded Products", "Exchange Traded Funds", "HKD"),
                 rec("12345", "HSBC WARRANT", "Derivative Warrants", "", "HKD")]
        kept, counts, updated = scan.build_universe_hk(self.xlsx(rows))
        self.assertEqual(kept, [("0001.HK", "CKH HOLDINGS"), ("0700.HK", "TENCENT"), ("8001.HK", "ORIENT SEC INTL")])
        self.assertEqual(updated, "2026-12-10")
        self.assertEqual(counts["rows"], 6)
        self.assertEqual(counts["非港元櫃台"], 1)

    def test_not_an_xlsx(self):
        with self.assertRaises(scan.ScanError):
            scan.build_universe_hk(b"<html>maintenance</html>")


if __name__ == "__main__":
    unittest.main()
