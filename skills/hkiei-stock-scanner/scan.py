#!/usr/bin/env python3
"""hkiei-stock-scanner 股票形態掃描（投創教育 HKIEI）：美股及港股圖表掃描。只用 Python 標準庫。

    python3 scan.py auto                              # 用家沒有指定股票：美股＋港股，自動產生 HTML 報告
    python3 scan.py auto --market us                  # 只掃美股
    python3 scan.py daily --symbols TSLA,NVDA,0700.HK,9988,^HSI --report 報告.html
    python3 scan.py orb --market hk --at 10:15        # 港股開市區間突破，截至香港時間 10:15
    python3 scan.py universe --market hk              # 更新港股名單

功能：
  * 美股及港股（0700.HK、700、00700 都會轉為 0700.HK）及指數（^HSI、^GSPC）
  * 美國及香港交易日曆、港股午休及半日市
  * 日線 11 條機械規則及盤中開市區間突破；按平均成交額只掃描頭 N 隻（預設美股 2,500、港股 1,000）
  * 每次掃描有狀態（完整／部分完成／失敗）；失敗時不覆蓋觀察名單，exit code 2
  * 互動 HTML 報告（report.py），時間同時列出市場時間及新加坡／香港時間

輸出的 JSON 欄位與 day-trader-skill 的 trader/watchlist.json 格式相容（hits[].symbol 等）。
掃描結果只是「符合機械規則的圖表」，並非買入名單，亦不構成投資建議。
Exit code：0 有結果；1 掃描完成但沒有結果；2 掃描失敗或未能執行。

Copyright (c) 2026 投創教育 HKIEI。以 PolyForm Noncommercial License 1.0.0 授權（見 LICENSE）。
部分程式源自 Jake Schincariol 的 day-trader-skill v2.0.0（MIT 授權，原聲明見 NOTICE）。
"""

import argparse
import collections
import concurrent.futures
import datetime
import gzip
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

UA = "Mozilla/5.0 (compatible; hkiei-stock-scanner/1.0)"
YAHOO_HOSTS = ("https://query2.finance.yahoo.com", "https://query1.finance.yahoo.com")
NASDAQ_FILES = ("nasdaqlisted.txt", "otherlisted.txt")
NASDAQ_URL = "https://www.nasdaqtrader.com/dynamic/SymDir/"
HKEX_FILE = "ListOfSecurities.xlsx"
HKEX_URL = "https://www.hkex.com.hk/eng/services/trading/securities/securitieslists/" + HKEX_FILE
SPARK_MAX = 20      # Yahoo spark 每次最多 20 隻
PAUSE = 0.3         # 每次請求之間的停頓（秒）
BACKOFF = 5.0       # 遇到 429 後等候再試一次（秒）
SLEEP = time.sleep  # 測試會替換
BAR_MIN = 5
MAX_CONFIRM = 200   # ORB 第二階段最多讀取多少張 v8 圖
MAX_DETAIL = 300    # 日線第二階段最多讀取多少張完整日線圖
WORKERS = 4
MIN_DAILY_BARS = 30
DAILY_RANGE = "3mo"
NOTE = "A scan is a list of charts that match a rule, not a list of stocks to buy."
NOTE_ZH = "掃描結果只代表圖表符合機械規則，並非買入名單，亦不是預測。"
USER_OFFSET = 8
USER_TZ = "新加坡／香港時間"

# ---------------------------------------------------------------- 交易日曆

NYSE_HOLIDAYS = {  # nyse.com，原版於 2026-10-13 核對
    "2026-01-01": "元旦", "2026-01-19": "馬丁路德金紀念日", "2026-02-16": "華盛頓誕辰",
    "2026-04-03": "耶穌受難節", "2026-05-25": "陣亡將士紀念日", "2026-06-19": "六月節",
    "2026-07-03": "獨立日（補假）", "2026-09-07": "勞動節", "2026-11-26": "感恩節",
    "2026-12-25": "聖誕節",
    "2027-01-01": "元旦", "2027-01-18": "馬丁路德金紀念日", "2027-02-15": "華盛頓誕辰",
    "2027-03-26": "耶穌受難節", "2027-05-31": "陣亡將士紀念日", "2027-06-18": "六月節（補假）",
    "2027-07-05": "獨立日（補假）", "2027-09-06": "勞動節", "2027-11-25": "感恩節",
    "2027-12-24": "聖誕節（補假）",
}
NYSE_EARLY_CLOSE = {"2026-11-27": "感恩節翌日", "2026-12-24": "平安夜", "2027-11-26": "感恩節翌日"}

# 香港公眾假期：gov.hk 2026、2027 年表，2026-12-10 核對；只列平日（周六、日本身休市）
HKEX_HOLIDAYS = {
    "2026-01-01": "一月一日", "2026-02-17": "農曆年初一", "2026-02-18": "農曆年初二",
    "2026-02-19": "農曆年初三", "2026-04-03": "耶穌受難節", "2026-04-06": "清明節翌日",
    "2026-04-07": "復活節星期一翌日", "2026-05-01": "勞動節", "2026-05-25": "佛誕翌日",
    "2026-06-19": "端午節", "2026-07-01": "香港特區成立紀念日", "2026-10-01": "國慶日",
    "2026-10-19": "重陽節翌日", "2026-12-25": "聖誕節",
    "2027-01-01": "一月一日", "2027-02-08": "農曆年初三", "2027-02-09": "農曆年初四",
    "2027-03-26": "耶穌受難節", "2027-03-29": "復活節星期一", "2027-04-05": "清明節",
    "2027-05-13": "佛誕", "2027-06-09": "端午節", "2027-07-01": "香港特區成立紀念日",
    "2027-09-16": "中秋節翌日", "2027-10-01": "國慶日", "2027-10-08": "重陽節",
    "2027-12-27": "聖誕節後第一個周日",
}
# 港交所慣例：聖誕前夕、除夕、農曆年除夕如屬平日，只有上午交易
HKEX_HALF_DAY = {
    "2026-02-16": "農曆年除夕", "2026-12-24": "聖誕前夕", "2026-12-31": "除夕",
    "2027-02-05": "農曆年除夕", "2027-12-24": "聖誕前夕", "2027-12-31": "除夕",
}
CALENDAR_YEARS = (2026, 2027)

T = datetime.time
OPEN, CLOSE, EARLY = T(9, 30), T(16, 0), T(13, 0)
HK_NOON, HK_PM = T(12, 0), T(13, 0)

MARKETS = {
    "us": {"key": "us", "name": "美股", "tz": "美東", "holidays": NYSE_HOLIDAYS, "half": NYSE_EARLY_CLOSE,
           "full": ((OPEN, CLOSE),), "short": ((OPEN, EARLY),), "benchmark": "SPY", "bench_name": "標普 500（SPY）",
           "cur": "US$", "universe": "trader/universe.txt"},
    "hk": {"key": "hk", "name": "港股", "tz": "香港", "holidays": HKEX_HOLIDAYS, "half": HKEX_HALF_DAY,
           "full": ((OPEN, HK_NOON), (HK_PM, CLOSE)), "short": ((OPEN, HK_NOON),), "benchmark": "^HSI",
           "bench_name": "恒生指數", "cur": "HK$", "universe": "trader/universe-hk.txt"},
}
# (最低股價, 最低成交量, 最低成交額)，按市場及模式
DEFAULT_FLOORS = {("us", "daily"): (5.0, 1000000, 0.0), ("us", "orb"): (5.0, 0, 0.0),
                  ("hk", "daily"): (1.0, 0, 20000000.0), ("hk", "orb"): (1.0, 0, 0.0)}

SETUPS = [
    ("breakout_20d", "收市價創 20 日新高"),
    ("breakout_20d_high", "收市升穿 20 日最高價"),
    ("bull_flag", "牛旗整固"),
    ("reclaim_ma20", "重上 20 天平均線"),
    ("oversold", "超賣（RSI 低於 30）"),
    ("oversold_bounce", "超賣後回升"),
    ("volume_surge", "放量上升（成交量達 20 日均量 2 倍）"),
    ("gap_up", "裂口高開 3% 以上"),
    ("gap_down", "裂口低開 3% 以上"),
    ("nr7", "7 日最窄波幅（NR7）"),
    ("strong_vs_market", "20 日跑贏大市 10 個百分點以上"),
]
LABEL = dict(SETUPS)
LABEL["orb"] = "開市區間突破"
WEEKDAY = "一二三四五六日"
LAST_DATES = {}  # scan_daily 最近一次：{市場: 最新完整收市日}
FOCUS_ROWS = {}  # scan_daily 最近一次：重點關注代號的狀態（不論有否符合規則）
SPARK_N = 60     # 報告走勢圖用的收市價數目
REPORT_DIR = "hkiei-stock-scanner-reports"
SPARK_CACHE = {}  # 成交額排名時讀到的 3 個月日線收市價，同一次執行的日線掃描直接沿用

# 用家沒有指定股票時，報告頂部固定顯示的重點關注名單（本 skill 自帶，不依賴其他 skill）
DEFAULT_FOCUS = [
    ("^HSI", "恒生指數"), ("9988.HK", "阿里巴巴"), ("0700.HK", "騰訊控股"), ("1810.HK", "小米集團"),
    ("3690.HK", "美團"), ("9618.HK", "京東集團"),
    ("^GSPC", "標普 500 指數"), ("^DJI", "道瓊斯工業平均指數"), ("^IXIC", "納斯達克綜合指數"),
    ("AAPL", "蘋果"), ("MSFT", "微軟"), ("GOOGL", "Alphabet（Google）"), ("AMZN", "亞馬遜"),
    ("META", "Meta Platforms"), ("NVDA", "輝達（Nvidia）"), ("TSLA", "Tesla"),
]
DISPLAY_NAMES = dict(DEFAULT_FOCUS)
DISPLAY_NAMES.update({"SPY": "標普 500 ETF", "^HSCE": "國企指數"})
# 形態分類（報告用）
CATEGORY = {"breakout_20d": "突破", "breakout_20d_high": "突破", "orb": "突破",
            "bull_flag": "趨勢", "reclaim_ma20": "趨勢", "strong_vs_market": "趨勢",
            "volume_surge": "量價", "gap_up": "量價", "nr7": "量價",
            "oversold": "反彈", "oversold_bounce": "反彈", "gap_down": "警示"}


class ScanError(Exception):
    pass


# ---------------------------------------------------------------- 代號

HK_CODE = re.compile(r"^0*(\d{1,5})(\.HK)?$")


def norm_symbol(s):
    """'700'、'00700'、'0700.hk' -> '0700.HK'；美股及指數只轉大寫。"""
    s = (s or "").strip().upper()
    m = HK_CODE.match(s)
    if m and int(m.group(1)) > 0:
        return "%04d.HK" % int(m.group(1))
    return s


def market_of(sym):
    s = sym.upper()
    if s.endswith(".HK") or s.startswith("^HS"):
        return "hk"
    if re.search(r"\.[A-Z]{2,}$", s):
        return "other"
    return "us"


def is_index(sym):
    return sym.startswith("^")


def to_yahoo(sym):
    s = sym.upper()
    if s.endswith(".HK") or s.startswith("^"):
        return s
    return s.replace(".", "-")


def from_yahoo(ysym):
    s = ysym.upper()
    if s.endswith(".HK") or s.startswith("^"):
        return s
    return s.replace("-", ".")


def _q(sym):
    return urllib.parse.quote(to_yahoo(sym), safe="-.")


def spark_path(symbols, rng, interval):
    return "/v7/finance/spark?symbols=%s&range=%s&interval=%s" % (",".join(_q(s) for s in symbols), rng, interval)


def chart_path(sym, rng, interval):
    return "/v8/finance/chart/%s?range=%s&interval=%s" % (_q(sym), rng, interval)


# ---------------------------------------------------------------- 時間

def _nth_sunday(year, month, n):
    d = datetime.date(year, month, 1)
    d += datetime.timedelta(days=(6 - d.weekday()) % 7)
    return d + datetime.timedelta(weeks=n - 1)


def eastern_offset(utc):
    """紐約與 UTC 的時差：夏令 -4，其餘 -5（三月第二個周日至十一月第一個周日）。"""
    y = utc.year
    start = datetime.datetime.combine(_nth_sunday(y, 3, 2), T(7, 0))
    end = datetime.datetime.combine(_nth_sunday(y, 11, 1), T(6, 0))
    naive = utc.replace(tzinfo=None)
    return -4 if start <= naive < end else -5


def utc_offset(utc, market="us"):
    return eastern_offset(utc) if market == "us" else 8


def to_local(utc, market="us"):
    utc = utc.replace(tzinfo=None)
    return utc + datetime.timedelta(hours=utc_offset(utc, market))


def to_eastern(utc):
    return to_local(utc, "us")


def eastern_to_utc(local):
    for off in (-4, -5):
        utc = local - datetime.timedelta(hours=off)
        if eastern_offset(utc) == off:
            return utc
    return local + datetime.timedelta(hours=5)


def local_to_utc(local, market="us"):
    return eastern_to_utc(local) if market == "us" else local - datetime.timedelta(hours=8)


def ts_to_local(ts, market="us"):
    return to_local(datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=int(ts)), market)


def ts_to_eastern(ts):
    return ts_to_local(ts, "us")


def parse_now(text, market="us"):
    """ISO 時間 -> naive UTC。沒有時區的時間當作該市場的本地時間。"""
    if not text:
        return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0, tzinfo=None)
    t = text.strip().replace("Z", "+00:00")
    try:
        dt = datetime.datetime.fromisoformat(t)
    except ValueError:
        raise ScanError('--now 要寫成 "2026-10-19 10:15"（市場時間）或 ...Z（UTC）')
    if dt.tzinfo is None:
        return local_to_utc(dt, market)
    return (dt - dt.utcoffset()).replace(tzinfo=None)


def parse_hhmm(text, flag="--at"):
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", text or "")
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ScanError("%s 要寫成市場時間，例如 10:15" % flag)
    return T(int(m.group(1)), int(m.group(2)))


def trading_day(d, market="us"):
    """(是否交易日, 原因)。"""
    if d.weekday() >= 5:
        return False, "周末"
    if d.year not in CALENDAR_YEARS:
        return True, ""
    name = MARKETS[market]["holidays"].get(d.isoformat())
    if name:
        return False, "%s假期：%s" % ("美國交易所" if market == "us" else "香港", name)
    return True, ""


def session(d, market="us"):
    """當日交易時段 [(開, 收), ...]（市場本地時間），休市則 None。"""
    ok, _ = trading_day(d, market)
    if not ok:
        return None
    m = MARKETS[market]
    return list(m["short"] if d.isoformat() in m["half"] else m["full"])


def session_end(d, market="us"):
    s = session(d, market)
    return s[-1][1] if s else None


def clock_label(t):
    """datetime 或 time -> '10:15 AM'（JSON 欄位，與原版相容）。"""
    h = t.hour % 12 or 12
    return "%d:%02d %s" % (h, t.minute, "AM" if t.hour < 12 else "PM")


def hm(t):
    return "%02d:%02d" % (t.hour, t.minute)


def day_label(d):
    return "%s（%s）" % (d.isoformat(), WEEKDAY[d.weekday()])


def user_time(local, market):
    """市場本地時間 -> 用戶時間（UTC+8）。"""
    return local_to_utc(local, market) + datetime.timedelta(hours=USER_OFFSET)


def dual_clock(local, market, with_date=False):
    """'美東 10:15（新加坡／香港時間 23:15）' 或 '香港／新加坡時間 10:15'。"""
    fmt = (lambda x: "%d月%d日 %s" % (x.month, x.day, hm(x))) if with_date else hm
    if market == "hk":
        return "香港／新加坡時間 %s" % fmt(local)
    u = user_time(local, market)
    other = fmt(u) if (with_date or u.date() == local.date()) else "%d月%d日 %s" % (u.month, u.day, hm(u))
    return "美東 %s（%s %s）" % (fmt(local), USER_TZ, other)


# ---------------------------------------------------------------- 網絡

def http_get(url, timeout=20, binary=False):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
    return body if binary else body.decode("utf-8", "replace")


def yahoo_get(path):
    """先 query2，429 或 5xx 轉 query1；見過 429 就等 BACKOFF 秒再試一輪。"""
    last = "no answer"
    for attempt in (0, 1):
        saw_429 = False
        for host in YAHOO_HOSTS:
            try:
                return http_get(host + path)
            except urllib.error.HTTPError as e:
                last = "HTTP %d" % e.code
                try:
                    body = e.read().decode("utf-8", "replace") if 400 <= e.code < 500 and e.code != 429 else ""
                except Exception:
                    body = ""
                finally:
                    e.close()
                if e.code == 429:
                    saw_429 = True
                    continue
                if e.code >= 500:
                    continue
                if body.strip().startswith("{"):
                    return body
                raise ScanError("Yahoo answered %s for %s" % (last, path.split("?")[0]))
            except (urllib.error.URLError, OSError) as e:
                last = "network: %s" % getattr(e, "reason", e)
                continue
        if attempt == 0 and saw_429:
            SLEEP(BACKOFF)
            continue
        break
    raise ScanError("Yahoo answered %s for %s" % (last, path.split("?")[0]))


def reason_zh(msg):
    """失敗原因 -> 一句中文類別（用來歸類）。"""
    m = msg or ""
    if "429" in m:
        return "Yahoo 限制請求次數（HTTP 429）"
    if "network" in m or "URLError" in m or "timed out" in m or "nodename" in m:
        return "無法連線 Yahoo（網絡問題）"
    if re.search(r"HTTP 5\d\d", m):
        return "Yahoo 伺服器錯誤（5xx）"
    if "no data" in m or "No data" in m or "delisted" in m:
        return "Yahoo 沒有這個代號的數據（可能已除牌或代號錯誤）"
    if "missing bar" in m:
        return "K線不完整"
    return m[:60] or "原因不明"


def summarize_failures(failed, symbols):
    c = collections.Counter(reason_zh(failed[s]) for s in symbols if s in failed)
    return c.most_common(3)


# ---------------------------------------------------------------- 解析

def series_from_result(res):
    q = ((res.get("indicators") or {}).get("quote") or [{}])[0] or {}
    t = res.get("timestamp") or []
    n = len(t)

    def col(k):
        v = q.get(k)
        return list(v) + [None] * (n - len(v)) if isinstance(v, list) else None
    return {"t": list(t), "c": col("close") or [None] * n, "o": col("open"), "h": col("high"),
            "l": col("low"), "v": col("volume"), "meta": res.get("meta") or {}}


def parse_spark(text_or_doc, wanted=None):
    doc = json.loads(text_or_doc) if isinstance(text_or_doc, str) else text_or_doc
    sp = (doc or {}).get("spark") if isinstance(doc, dict) else None
    if not isinstance(sp, dict):
        raise ScanError("Yahoo spark 回覆的格式不認得")
    err = sp.get("error")
    out = {}
    for item in sp.get("result") or []:
        resp = item.get("response") or []
        if not resp:
            continue
        ysym = item.get("symbol") or (resp[0].get("meta") or {}).get("symbol") or ""
        sym = (wanted or {}).get(ysym.upper(), from_yahoo(ysym))
        out[sym] = series_from_result(resp[0])
    if err and not out:
        raise ScanError("Yahoo spark: %s" % (err.get("description") or err.get("code") or err))
    return out


def parse_chart(text_or_doc, sym=""):
    try:
        doc = json.loads(text_or_doc) if isinstance(text_or_doc, str) else text_or_doc
        chart = doc["chart"]
    except (ValueError, KeyError, TypeError):
        raise ScanError("Yahoo returned something unexpected for %s" % sym)
    res = chart.get("result")
    if not res:
        err = chart.get("error") or {}
        raise ScanError("no data for %s: %s" % (sym, err.get("description", "unknown ticker")))
    return series_from_result(res[0])


def _read_maybe_gz(path):
    if path.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return fh.read()
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _stem(name):
    for ext in (".json.gz", ".json"):
        if name.endswith(ext):
            return name[:-len(ext)]
    return name


def _absorb(doc, name_hint, data, errors):
    if isinstance(doc, dict) and "spark" in doc:
        data.update(parse_spark(doc))
    elif isinstance(doc, dict) and "chart" in doc:
        sym = name_hint
        if not sym:
            try:
                sym = (doc["chart"].get("result") or [{}])[0]["meta"]["symbol"]
            except (AttributeError, KeyError, TypeError, IndexError):
                raise ScanError("離線 v8 圖表沒有代號：請將檔案命名為 <代號>.json")
        sym = norm_symbol(from_yahoo(sym))
        try:
            data[sym] = parse_chart(doc, sym)
        except ScanError as e:
            errors[sym] = str(e)
    elif isinstance(doc, dict):
        for k, v in doc.items():
            _absorb(v, k, data, errors)
    else:
        raise ScanError("離線檔 %s 不是 spark 回覆、v8 圖表或合集" % name_hint)


def load_offline(path):
    data, errors = {}, {}
    if os.path.isdir(path):
        names = sorted(f for f in os.listdir(path) if f.endswith((".json", ".json.gz")))
        if not names:
            raise ScanError("%s 內沒有 .json 檔" % path)
        for f in names:
            try:
                doc = json.loads(_read_maybe_gz(os.path.join(path, f)))
            except ValueError as e:
                raise ScanError("%s 不是有效 JSON：%s" % (f, e))
            if isinstance(doc, dict) and ("chart" in doc or "spark" in doc):
                _absorb(doc, "" if "spark" in doc else _stem(f), data, errors)
            else:
                _absorb(doc, "", data, errors)
    elif os.path.isfile(path):
        try:
            doc = json.loads(_read_maybe_gz(path))
        except ValueError as e:
            raise ScanError("%s 不是有效 JSON：%s" % (path, e))
        _absorb(doc, "", data, errors)
    else:
        raise ScanError("找不到離線檔案或資料夾：%s" % path)
    return data, errors


# ---------------------------------------------------------------- 美股名單

TICKER = re.compile(r"^[A-Z]{1,5}$|^[A-Z]{1,4}\.[A-Z]$")
ALWAYS_OUT = [
    ("warrant", re.compile(r"\bwarrants?\b")),
    ("unit or right", re.compile(r"\b(units?|rights?),? (each|that|entitling)\b|(?<!the )\brights? to\b")),
    ("note", re.compile(r"\b(notes?|etns?|debentures?)\b")),
    ("coupon", re.compile(r"%")),
    ("depositary", re.compile(r"(?<!american )(?<!global )\bdepositary shares?\b")),
]
COMMON = re.compile(
    r"\bcommon (stock|shares?|units?)\b|\bord(inary)? shares?\b|\bshares? of beneficial interest\b"
    r"|\b(american|global) deposit[ao]ry\b|\bads[s]?\b|\badrs?\b"
    r"|\b(limited partnership|partnership|trust) units?\b|\bl\.?p\.? units?\b"
    r"|\bunits? (of|representing)\b.*\b(limited partner|partnership|beneficial interest|limited liability)")
SOFT_OUT = [
    ("unit", re.compile(r"\bunits?\b")),
    ("right", re.compile(r"\brights?\b")),
    ("bond", re.compile(r"\bbonds?\b")),
    ("preferred", re.compile(r"\bpreferred\b|\bpreference\b")),
]


def classify(row):
    sym = (row.get("Symbol") or row.get("ACT Symbol") or "").strip()
    if (row.get("Test Issue") or "").strip() != "N":
        return "test issue"
    if (row.get("ETF") or "").strip() != "N":
        return "ETF"
    if (row.get("NextShares") or "N").strip() != "N":
        return "NextShares"
    if not TICKER.match(sym):
        return "not a plain ticker"
    if re.search(r"\.[UWR]$", sym):
        return "unit / warrant / right suffix"
    name = " ".join((row.get("Security Name") or "").lower().split())
    for tag, rx in ALWAYS_OUT:
        if rx.search(name):
            return tag
    if COMMON.search(name):
        return "keep"
    for tag, rx in SOFT_OUT:
        if rx.search(name):
            return tag
    return "keep"


def parse_symdir(text):
    lines = [ln for ln in text.replace("\r", "").split("\n") if ln.strip()]
    if not lines or "|" not in lines[0]:
        raise ScanError("不是 Nasdaq Trader 代號檔")
    hdr = [h.strip() for h in lines[0].split("|")]
    if "Security Name" not in hdr or not ({"Symbol", "ACT Symbol"} & set(hdr)):
        raise ScanError("不是 Nasdaq Trader 代號檔（表頭 %s）" % lines[0][:60])
    rows, created = [], None
    for ln in lines[1:]:
        if ln.startswith("File Creation Time"):
            m = re.search(r"(\d{2})(\d{2})(\d{4})(\d{2}):(\d{2})", ln)
            if m:
                created = "%s-%s-%s %s:%s" % (m.group(3), m.group(1), m.group(2), m.group(4), m.group(5))
            continue
        rows.append(dict(zip(hdr, ln.split("|"))))
    return rows, created


def build_universe(texts):
    kept, counts, created = {}, {}, None
    for fname in NASDAQ_FILES:
        if fname not in texts:
            raise ScanError("缺少 %s" % fname)
        rows, c = parse_symdir(texts[fname])
        created = created or c
        counts["rows"] = counts.get("rows", 0) + len(rows)
        for r in rows:
            why = classify(r)
            counts[why] = counts.get(why, 0) + 1
            if why == "keep":
                sym = (r.get("Symbol") or r.get("ACT Symbol")).strip()
                kept[sym] = " ".join((r.get("Security Name") or "").split())
    return sorted(kept.items()), counts, created


# ---------------------------------------------------------------- 港股名單

XNS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _col(ref):
    return re.match(r"[A-Z]+", ref).group(0)


def read_xlsx_rows(blob):
    """xlsx 第一張工作表 -> [{欄: 文字}]。只用標準庫。"""
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        raise ScanError("港交所名單不是有效的 xlsx（可能下載到錯誤頁面）")
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(XNS + "si"):
            shared.append("".join(t.text or "" for t in si.iter(XNS + "t")))
    sheets = sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
    if not sheets:
        raise ScanError("xlsx 內沒有工作表")
    rows = []
    for _, el in ET.iterparse(io.BytesIO(z.read(sheets[0]))):
        if el.tag != XNS + "row":
            continue
        row = {}
        for c in el.iter(XNS + "c"):
            t = c.get("t")
            if t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter(XNS + "t"))
            else:
                v = c.find(XNS + "v")
                val = v.text if v is not None and v.text is not None else ""
                if t == "s" and val:
                    val = shared[int(val)]
            row[_col(c.get("r"))] = val.strip()
        rows.append(row)
        el.clear()
    return rows


def classify_hk(rec):
    if rec.get("Category") != "Equity":
        return "非股本證券（%s）" % (rec.get("Category") or "不明")
    sub = rec.get("Sub-Category") or ""
    if not sub.startswith("Equity Securities"):
        return "股本類其他（%s）" % sub
    if (rec.get("Trading Currency") or "HKD") != "HKD":
        return "非港元櫃台"
    return "keep"


def build_universe_hk(blob):
    """港交所 ListOfSecurities.xlsx -> (kept [(0700.HK, 名稱)], counts, 更新日期)。"""
    rows = read_xlsx_rows(blob)
    hdr_i = next((i for i, r in enumerate(rows) if r.get("A") == "Stock Code"), None)
    if hdr_i is None:
        raise ScanError("港交所名單格式已改變：找不到 Stock Code 表頭")
    hdr = rows[hdr_i]
    updated = None
    for r in rows[:hdr_i]:
        m = re.search(r"(\d{2})/(\d{2})/(\d{4})", " ".join(r.values()))
        if m:
            updated = "%s-%s-%s" % (m.group(3), m.group(2), m.group(1))
    kept, counts = {}, collections.Counter()
    for r in rows[hdr_i + 1:]:
        rec = {hdr[k]: v for k, v in r.items() if k in hdr}
        code = rec.get("Stock Code") or ""
        if not code.isdigit():
            continue
        counts["rows"] += 1
        why = classify_hk(rec)
        counts[why] += 1
        if why == "keep":
            kept["%04d.HK" % int(code)] = " ".join((rec.get("Name of Securities") or "").split())
    return sorted(kept.items()), dict(counts), updated


# ---------------------------------------------------------------- 日線形態

def rsi(closes, n=14):
    if len(closes) < n + 1:
        return None
    g = [max(0.0, closes[i] - closes[i - 1]) for i in range(1, len(closes))]
    lo = [max(0.0, closes[i - 1] - closes[i]) for i in range(1, len(closes))]
    ag, al = sum(g[:n]) / n, sum(lo[:n]) / n
    for i in range(n, len(g)):
        ag = (ag * (n - 1) + g[i]) / n
        al = (al * (n - 1) + lo[i]) / n
    return 100 - 100 / (1 + ag / al) if al else 100.0


def daily_bars(series, now_utc, market="us"):
    """已完成的日線數據 [{d,o,h,l,c,v}]：未收市的當日數據不計，時鐘之後的不計。"""
    now = to_local(now_utc, market)
    today = now.date()
    end = session_end(today, market)
    today_done = end is None or now.time() >= end
    out = {}
    cols = {k: series.get(k) for k in ("o", "h", "l", "v")}
    for i, ts in enumerate(series["t"]):
        c = series["c"][i]
        if c is None:
            continue
        d = ts_to_local(ts, market).date()
        if d > today or (d == today and not today_done):
            continue
        b = {"d": d, "c": float(c)}
        for k, col in cols.items():
            b[k] = None if not col or col[i] is None else float(col[i])
        out[d] = b
    return [out[d] for d in sorted(out)]


def daily_closes(series, now_utc, market="us"):
    return [(b["d"], b["c"]) for b in daily_bars(series, now_utc, market)]


def find_setups(closes):
    """只用收市價的五個原版形態。closes 由舊至新，至少 30 個。"""
    c = closes
    last = c[-1]
    hi20 = max(c[-21:-1])
    ma20 = sum(c[-20:]) / 20.0
    ma20_prev = sum(c[-21:-1]) / 20.0
    run = c[-6] / c[-16] - 1
    rng5 = (max(c[-5:]) - min(c[-5:])) / last
    r = rsi(c)
    r_prev = rsi(c[:-1])
    tags = []
    if last > hi20:
        tags.append("breakout_20d")
    if run > 0.10 and rng5 < 0.05:
        tags.append("bull_flag")
    if c[-2] < ma20_prev and last > ma20:
        tags.append("reclaim_ma20")
    if r is not None and r < 30:
        tags.append("oversold")
    if r_prev is not None and r_prev < 30 and last > c[-2]:
        tags.append("oversold_bounce")
    return tags, {"rsi": r, "rsi_prev": r_prev, "high20": hi20, "ma20": ma20,
                  "run_pct": run * 100, "range5_pct": rng5 * 100}


def has_ohlcv(bars, n=21):
    tail = bars[-n:]
    return len(tail) == n and all(b["h"] is not None and b["l"] is not None and b["o"] is not None
                                  and b["v"] is not None for b in tail)


def atr(bars, n=14):
    if len(bars) < n + 1:
        return None
    trs = [max(b["h"] - b["l"], abs(b["h"] - p["c"]), abs(b["l"] - p["c"])) for p, b in zip(bars[:-1], bars[1:])]
    a = sum(trs[:n]) / n
    for x in trs[n:]:
        a = (a * (n - 1) + x) / n
    return a


def find_setups_ohlcv(bars):
    """用開高低收量的新增形態。bars 已通過 has_ohlcv。"""
    last, prev = bars[-1], bars[-2]
    prior = bars[-21:-1]
    high20 = max(b["h"] for b in prior)
    avg_vol = sum(b["v"] for b in prior) / 20.0
    rel_vol = last["v"] / avg_vol if avg_vol else None
    gap = last["o"] / prev["c"] - 1 if prev["c"] else 0.0
    ranges = [b["h"] - b["l"] for b in bars[-7:]]
    tags = []
    if last["c"] > high20:
        tags.append("breakout_20d_high")
    if rel_vol is not None and rel_vol >= 2 and last["c"] > prev["c"]:
        tags.append("volume_surge")
    if gap >= 0.03:
        tags.append("gap_up")
    if gap <= -0.03:
        tags.append("gap_down")
    if ranges[-1] > 0 and ranges[-1] < min(ranges[:-1]):
        tags.append("nr7")
    return tags, {"high20_intraday": high20, "rel_volume": rel_vol, "gap_pct": gap * 100, "atr14": atr(bars),
                  "avg_volume20": avg_vol}


def ret20(bars_or_closes):
    c = [x[1] if isinstance(x, tuple) else x for x in bars_or_closes]
    return c[-1] / c[-21] - 1 if len(c) >= 21 and c[-21] else None


def bench_returns(data, now_utc, markets):
    """{market: (基準代號, {日期: 收市價})}。"""
    out = {}
    for m in markets:
        b = MARKETS.get(m, {}).get("benchmark")
        if b and data.get(b):
            out[m] = (b, dict(daily_closes(data[b], now_utc, m)))
    return out


def rs_vs(closes_dated, bench):
    """股票與基準在相同日期的 20 日回報差（百分點）。"""
    if not bench:
        return None
    _, bc = bench
    pairs = [(d, c, bc[d]) for d, c in closes_dated if d in bc]
    if len(pairs) < 21:
        return None
    s = pairs[-1][1] / pairs[-21][1] - 1
    b = pairs[-1][2] / pairs[-21][2] - 1
    return (s - b) * 100


def _r(x, n=2):
    return None if x is None else round(x, n)


def liquidity_inputs(sym, meta, bars, now_utc, mk, hist=None):
    """-> (價, 成交量, 是否交易中)。交易中 Yahoo 的 regularMarketVolume 只是開市至今的成交，
    會令大部分股票「成交不足」；此時改用最近一個完整交易日的成交量（完整日線圖），
    其次用已記錄的成交額，兩者都沒有就回傳 None（只按股價篩選）。"""
    price = meta.get("regularMarketPrice")
    if price is None and bars:
        price = bars[-1]["c"]
    vol = meta.get("regularMarketVolume")
    t = meta.get("regularMarketTime")
    live = False
    if t:
        d = ts_to_local(t, mk).date()
        end = session_end(d, mk)
        now_l = to_local(now_utc, mk)
        live = end is not None and d == now_l.date() and now_l.time() < end
    if live:
        vol = None
        if bars and bars[-1].get("v") is not None:
            vol = bars[-1]["v"]                     # daily_bars 已剔除未完成的當日數據
        elif hist and hist.get(sym) and price:
            done = {k: v for k, v in hist[sym].items() if k < to_local(now_utc, mk).date().isoformat()}
            if done:
                vol = done[max(done)] / price
    elif vol is None and bars and bars[-1].get("v") is not None:
        vol = bars[-1]["v"]
    return price, vol, live


def scan_daily(data, symbols, now_utc, min_price, min_volume, min_turnover=0.0, detail=None, bench=None,
               floors=None, turnover_hist=None):
    """純函數。data = {代號: series}（spark 或 v8）；detail = {代號: v8 series}（有就用完整日線圖）；
    bench = {市場: (基準, {日期: 收市})}；floors = {市場: (價, 量, 額)} 覆蓋單一門檻。
    回傳 (hits, counts, last_date)。"""
    hits, dates, by_market = [], {}, {}
    FOCUS_ROWS.clear()
    focus = {f for f, _ in DEFAULT_FOCUS}
    counts = {"requested": len(symbols), "fetched": 0, "illiquid": 0, "short": 0, "scanned": 0}
    ohlcv_n = 0
    for sym in symbols:
        s = (detail or {}).get(sym) or data.get(sym)
        if not s:
            continue
        counts["fetched"] += 1
        mk = market_of(sym)
        mk = mk if mk in MARKETS else "us"
        bars = daily_bars(s, now_utc, mk)
        meta = (data.get(sym) or s).get("meta") or {}
        price, vol, live = liquidity_inputs(sym, meta, bars, now_utc, mk, (turnover_hist or {}).get(mk))
        p_min, v_min, t_min = (floors or {}).get(mk, (min_price, min_volume, min_turnover))
        turnover = (price or 0) * (vol or 0)
        if live and vol is None:
            counts["volume_unknown"] = counts.get("volume_unknown", 0) + 1
        if not is_index(sym):
            unknown = live and vol is None            # 交易中又沒有完整成交數據：只按股價篩選
            if price is None or price < p_min or (not unknown and v_min > 0 and (vol is None or vol < v_min)) \
                    or (not unknown and t_min > 0 and turnover < t_min):
                counts["illiquid"] += 1
                if sym in focus:
                    FOCUS_ROWS[sym] = {"symbol": sym, "market": mk, "skipped": "低於流動性門檻"}
                continue
        if len(bars) < MIN_DAILY_BARS:
            counts["short"] += 1
            if sym in focus:
                FOCUS_ROWS[sym] = {"symbol": sym, "market": mk, "skipped": "數據少於 %d 日" % MIN_DAILY_BARS}
            continue
        counts["scanned"] += 1
        d_last = bars[-1]["d"]
        dates[d_last] = dates.get(d_last, 0) + 1
        if not is_index(sym):
            per_mk = by_market.setdefault(mk, {})
            per_mk[d_last] = per_mk.get(d_last, 0) + 1
        closes = [b["c"] for b in bars]
        tags, nums = find_setups(closes)
        basis = "closes"
        extra = {}
        if has_ohlcv(bars):
            basis = "ohlcv"
            ohlcv_n += 1
            t2, extra = find_setups_ohlcv(bars)
            tags += t2
        rs = rs_vs([(b["d"], b["c"]) for b in bars], (bench or {}).get(mk)) if not is_index(sym) else None
        if rs is not None and rs >= 10:
            tags.append("strong_vs_market")
        if tags or sym in focus:
            order = [k for k, _ in SETUPS]
            tags = sorted(set(tags), key=order.index)
            h = {"symbol": sym, "setups": tags, "price": round(closes[-1], 2), "close_date": d_last.isoformat(),
                 "rsi": round(nums["rsi"], 1), "volume": int(vol) if vol is not None else None}
            h.update({"market": mk, "currency": MARKETS[mk]["cur"], "basis": basis,
                      "change_pct": _r((closes[-1] / closes[-2] - 1) * 100),
                      "ma20": _r(nums["ma20"]), "high20_close": _r(nums["high20"]),
                      "rs_20d": _r(rs, 1), "turnover": round(turnover) if turnover else None})
            if basis == "ohlcv":
                h.update({"high20": _r(extra["high20_intraday"]), "atr14": _r(extra["atr14"]),
                          "rel_volume": _r(extra["rel_volume"]), "gap_pct": _r(extra["gap_pct"])})
            h["spark"] = [round(c, 4) for c in closes[-SPARK_N:]]
            h["spark_from"] = bars[-min(SPARK_N, len(bars))]["d"].isoformat()
            if sym in focus:
                FOCUS_ROWS[sym] = dict(h)
            if tags:
                hits.append(h)
    hits.sort(key=lambda h: (-(h["price"] * (h["volume"] or 0)), h["symbol"]))
    last_date = max(dates, key=lambda d: (dates[d], d)) if dates else None
    counts["hits"] = len(hits)
    counts["ohlcv"] = ohlcv_n
    LAST_DATES.clear()
    LAST_DATES.update({m: max(v, key=lambda d: (v[d], d)) for m, v in by_market.items()})
    return hits, counts, last_date


# ---------------------------------------------------------------- 開市區間突破

def slot(day, k):
    """美股 5 分鐘圖第 k 個時段的開始時間（與原版相容）。"""
    return datetime.datetime.combine(day, OPEN) + datetime.timedelta(minutes=BAR_MIN * k)


def slots(day, market="us", cutoff=None):
    """當日 5 分鐘圖所有時段的開始時間（跳過午休），只計在 cutoff 前已完成的。"""
    out = []
    for a, b in session(day, market) or []:
        t = datetime.datetime.combine(day, a)
        end = datetime.datetime.combine(day, b)
        while t < end:
            if cutoff is None or t + datetime.timedelta(minutes=BAR_MIN) <= cutoff:
                out.append(t)
            t += datetime.timedelta(minutes=BAR_MIN)
    return out


def _in_session(t, day, market):
    return any(a <= t < b for a, b in (session(day, market) or MARKETS[market]["full"]))


def session_bars(series, day, cutoff, market="us"):
    """當日在 cutoff 前已完成、對準 5 分鐘格、有收市價的K線。"""
    out = {}
    hs, ls, v = series.get("h"), series.get("l"), series.get("v")
    for i, ts in enumerate(series["t"]):
        c = series["c"][i]
        if c is None:
            continue
        et = ts_to_local(ts, market)
        if et.date() != day or et.second or et.minute % BAR_MIN:
            continue
        if not _in_session(et.time(), day, market):
            continue  # 盤前、午休、收市競價
        if et + datetime.timedelta(minutes=BAR_MIN) > cutoff:
            continue
        out[et] = {"start": et, "c": float(c),
                   "h": None if not hs or hs[i] is None else float(hs[i]),
                   "l": None if not ls or ls[i] is None else float(ls[i]),
                   "v": (v[i] or 0) if v else 0}
    return [out[k] for k in sorted(out)]


def usable(bars, day, cutoff, n_range, market="us"):
    want = slots(day, market, cutoff)
    if len(want) < n_range or len(bars) != len(want):
        return False
    return all(b["start"] == w for b, w in zip(bars, want))


def orb_candidate(bars, n_range):
    top = max(b["c"] for b in bars[:n_range])
    return any(b["c"] >= top for b in bars[n_range:])


def orb_hit(bars, n_range):
    rng = bars[:n_range]
    if any(b["h"] is None or b["l"] is None for b in rng):
        return None
    oh = max(b["h"] for b in rng)
    ol = min(b["l"] for b in rng)
    for k in range(n_range, len(bars)):
        b = bars[k]
        if b["c"] > oh:
            closes_at = b["start"] + datetime.timedelta(minutes=BAR_MIN)
            return {"price": round(b["c"], 2), "at": clock_label(closes_at),
                    "bar_start": b["start"].strftime("%H:%M"), "bar_index": k,
                    "or_high": round(oh, 2), "or_low": round(ol, 2),
                    "pct_over": round((b["c"] / oh - 1) * 100, 2), "_t": closes_at}
    return None


def orb_window(now_utc, at, or_minutes, until, explicit_day=None, market="us"):
    """-> (day, cutoff 市場本地時間)，否則以中文說明 raise ScanError。"""
    now = to_local(now_utc, market)
    day = explicit_day or now.date()
    if or_minutes < BAR_MIN or or_minutes % BAR_MIN or or_minutes > 120:
        raise ScanError("--or-minutes 必須是 5 的倍數，由 5 至 120（一般用 15）")
    ok, why = trading_day(day, market)
    if not ok:
        raise ScanError("%s %s 休市（%s）。請在交易日開市區間之後再執行，或用 --offline 重播過去的交易日。"
                        % (MARKETS[market]["name"], day_label(day), why))
    sess = session(day, market)
    open_dt = datetime.datetime.combine(day, sess[0][0])
    range_end = open_dt + datetime.timedelta(minutes=or_minutes)
    if range_end > datetime.datetime.combine(day, sess[0][1]):
        raise ScanError("開市區間 %d 分鐘超出上午時段" % or_minutes)
    first_close = range_end + datetime.timedelta(minutes=BAR_MIN)
    close_dt = datetime.datetime.combine(day, sess[-1][1])
    tz = MARKETS[market]["tz"]
    if at is not None:
        cutoff = datetime.datetime.combine(day, at)
        if explicit_day is None and cutoff > now + datetime.timedelta(seconds=59):
            raise ScanError("--at %s 晚於現在（%s時間 %s）。" % (hm(at), tz, hm(now)))
        if cutoff > close_dt:
            raise ScanError("--at %s 已過 %s 的收市時間 %s。" % (hm(at), day_label(day), hm(close_dt)))
    else:
        cutoff = now.replace(second=0, microsecond=0)
        if cutoff >= close_dt:
            raise ScanError("%s %s 已於%s時間 %s 收市。可用 --at 10:15 重播當日。"
                            % (MARKETS[market]["name"], day_label(day), tz, hm(close_dt)))
    if cutoff < first_close:
        raise ScanError("現在是%s時間 %s：%d 分鐘開市區間由 %s 至 %s，之後第一個 5 分鐘時段於 %s 完成。"
                        "請在 %s 之後再執行 orb。"
                        % (tz, hm(cutoff), or_minutes, hm(open_dt), hm(range_end), hm(first_close),
                           hm(first_close)))
    if until is not None and cutoff.time() > until:
        raise ScanError("現在是%s時間 %s，已過你設定的最後入市時間 %s（no_entries_after），"
                        "現在找到的開市區間突破已經過期。可以明日 %s 後再執行，或用 --at 10:15 重播今日。"
                        % (tz, hm(cutoff), hm(until), hm(first_close)))
    return day, cutoff


def scan_orb(stage1, symbols, day, cutoff, or_minutes, min_price=0.0, min_volume=0, confirm=None,
             max_confirm=None, market="us"):
    n_range = or_minutes // BAR_MIN
    counts = {"requested": len(symbols), "fetched": 0, "unusable": 0, "illiquid": 0, "scanned": 0,
              "candidates": 0, "confirmed": 0, "unconfirmed": 0, "gappy": 0}
    hits, failed, cands = [], {}, []
    for sym in symbols:
        s = stage1.get(sym)
        if not s:
            continue
        counts["fetched"] += 1
        bars = session_bars(s, day, cutoff, market)
        # 港股：Yahoo spark 會遺漏部分K線（2026-12-10 實測 0388.HK 缺少 09:40 的K線，v8 則有），所以有第二階段時第一階段從寬：
        # 缺少K線的圖不剔除；只要開市區間後有缺口（可能正好漏了突破的那支K線），就交由第二階段用 v8 判斷。
        lenient = market == "hk" and confirm is not None
        if lenient:
            want = slots(day, market, cutoff)
            got = {b["start"] for b in bars}
            rng_bars = [b for b in bars if b["start"] in set(want[:n_range])]
            if len(want) <= n_range or not rng_bars or not bars:
                counts["unusable"] += 1
                continue
            gap_after = any(w not in got for w in want[n_range:])
            post = [b for b in bars if b["start"] >= want[n_range]]
        elif not usable(bars, day, cutoff, n_range, market):
            counts["unusable"] += 1
            continue
        vol = sum(b["v"] for b in bars) if s.get("v") else (s.get("meta") or {}).get("regularMarketVolume") or 0
        if not is_index(sym) and (bars[-1]["c"] < min_price or vol < min_volume):
            counts["illiquid"] += 1
            continue
        counts["scanned"] += 1
        if lenient:
            top = max(b["c"] for b in rng_bars)
            if gap_after or any(b["c"] >= top for b in post):
                cands.append((sym, bars, bars[-1]["c"] * vol))
        elif orb_candidate(bars, n_range):
            cands.append((sym, bars, bars[-1]["c"] * vol))
    counts["candidates"] = len(cands)
    if confirm is not None and max_confirm and len(cands) > max_confirm:
        cands.sort(key=lambda x: -x[2])
        counts["unconfirmed"] = len(cands) - max_confirm
        cands = cands[:max_confirm]
    for sym, bars, _ in cands:
        full = bars
        if confirm is not None:
            try:
                s2 = confirm(sym)
            except ScanError as e:
                failed[sym] = str(e)
                continue
            full = session_bars(s2, day, cutoff, market)
            if not usable(full, day, cutoff, n_range, market):
                counts["gappy"] += 1      # v8 也缺K線：確實停牌或沒有成交，不算讀取失敗
                continue
        counts["confirmed"] += 1
        h = orb_hit(full, n_range)
        if h:
            hits.append(dict({"symbol": sym, "setups": ["orb"]}, **h))
    hits.sort(key=lambda x: (x["_t"], x["symbol"]))
    for h in hits:
        del h["_t"]
    counts["hits"] = len(hits)
    return hits, counts, failed


# ---------------------------------------------------------------- 讀取資料

def progress(a, msg):
    if not getattr(a, "json", False) and not getattr(a, "quiet", False):
        print(msg, file=sys.stderr)


def fetch_spark(symbols, rng, interval, pause, a=None):
    data, failed = {}, {}
    batches = [symbols[i:i + SPARK_MAX] for i in range(0, len(symbols), SPARK_MAX)]
    for k, batch in enumerate(batches):
        if k and pause:
            SLEEP(pause)
        wanted = {to_yahoo(s): s for s in batch}
        try:
            got = parse_spark(yahoo_get(spark_path(batch, rng, interval)), wanted)
        except (ScanError, ValueError) as e:
            for s in batch:
                failed[s] = str(e)
            continue
        for s in batch:
            if s in got:
                data[s] = got[s]
            else:
                failed[s] = "no data from Yahoo"
        if a is not None and len(batches) > 25 and (k + 1) % 50 == 0:
            progress(a, "  批量報價：%d／%d 次請求" % (k + 1, len(batches)))
    return data, failed


def fetch_charts(symbols, rng, interval, pause, workers=WORKERS, a=None):
    """逐隻讀 v8 圖表（開高低收量），幾條線同時進行。-> ({代號: series}, {代號: 錯誤})。"""
    data, failed = {}, {}

    def one(sym):
        if pause:
            SLEEP(pause)
        return parse_chart(yahoo_get(chart_path(sym, rng, interval)), sym)
    if not symbols:
        return data, failed
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = {ex.submit(one, s): s for s in symbols}
        for k, f in enumerate(concurrent.futures.as_completed(futs)):
            s = futs[f]
            try:
                data[s] = f.result()
            except (ScanError, ValueError) as e:
                failed[s] = str(e)
            if a is not None and (k + 1) % 100 == 0:
                progress(a, "  完整K線：%d／%d 隻" % (k + 1, len(symbols)))
    return data, failed


def symbols_from_file(path):
    if not os.path.exists(path):
        raise ScanError("找不到檔案：%s" % path)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if text.lstrip().startswith(("{", "[")):
        try:
            doc = json.loads(text)
        except ValueError as e:
            raise ScanError("%s 不是有效 JSON：%s" % (path, e))
        items = doc.get("hits", []) if isinstance(doc, dict) else doc
        return [norm_symbol(str(x.get("symbol") if isinstance(x, dict) else x)) for x in items if x]
    out = []
    for ln in text.splitlines():
        ln = ln.strip()
        if ln and not ln.startswith("#"):
            out.append(norm_symbol(ln.split("|")[0]))
    return out


def read_symbols(a, offline_syms=None):
    if a.symbols:
        syms = [norm_symbol(s) for s in re.split(r"[,\s]+", a.symbols) if s.strip()]
    elif a.watchlist:
        syms = symbols_from_file(a.watchlist)
    elif offline_syms is not None and not a.universe:
        syms = sorted(offline_syms)
    else:
        path = a.universe or MARKETS[a.market or "us"]["universe"]
        if not os.path.exists(path):
            raise ScanError("未有 %s：請先執行 `scan.py universe%s`，或用 --symbols 指定代號"
                            % (path, " --market hk" if a.market == "hk" else ""))
        syms = symbols_from_file(path)
    out = []
    for s in syms:
        if s and s not in out:
            out.append(s)
    if a.limit:
        out = out[:a.limit]
    if not out:
        raise ScanError("no symbols to scan（沒有代號可以掃描）")
    other = [s for s in out if market_of(s) == "other"]
    if other:
        raise ScanError("暫時只支援美股及港股，以下代號不支援：%s" % ", ".join(other[:10]))
    return out


def resolve_market(a, symbols, mode):
    if a.market:
        return a.market
    ms = {market_of(s) for s in symbols}
    if len(ms) == 1:
        return ms.pop()
    if mode == "orb":
        raise ScanError("開市區間突破一次只可以掃一個市場（兩地開市時間不同），請用 --market us 或 --market hk")
    return "mixed"


def read_config(path):
    if not path or not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except ValueError as e:
        raise ScanError("%s 不是有效 JSON：%s" % (path, e))
    return cfg if isinstance(cfg, dict) else {}


def write_json(path, doc):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, path)


def n0(x):
    return "{:,}".format(int(x))


def money(x, cur="US$"):
    return "%s%s" % (cur, "{:,.2f}".format(x))


def _n(x):
    x = float(x)
    return str(int(x)) if x == int(x) else "%.2f" % x


def big(x):
    """成交額：12,300,000 -> 1,230 萬；3.2e9 -> 32.0 億。"""
    if x >= 1e8:
        return "%.1f 億" % (x / 1e8)
    if x >= 1e4:
        return "%s 萬" % "{:,.0f}".format(x / 1e4)
    return "{:,.0f}".format(x)


def load_names(a, markets):
    """代號 -> 名稱：先用中文顯示名稱，再用名單檔（代號|名稱）。"""
    names = {}
    paths = [getattr(a, "universe", None)] + [MARKETS[m]["universe"] for m in markets if m in MARKETS]
    for p in paths:
        if p and os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                for ln in fh:
                    if "|" in ln and not ln.startswith("#"):
                        k, v = ln.rstrip("\n").split("|", 1)
                        names.setdefault(norm_symbol(k), clean_name(v.strip()))
    names.update(DISPLAY_NAMES)
    return names


NAME_TAIL = re.compile(r"\s*[-–,]?\s*(Class [A-Z] )?(Common Stock|Common Shares|Ordinary Shares|Subordinate Voting Shares"
                       r"|American Depositary Shares?|ADS)\b.*$", re.I)


def clean_name(name):
    """'Cisco Systems, Inc. - Common Stock' -> 'Cisco Systems, Inc.'"""
    out = NAME_TAIL.sub("", name or "").strip(" -–,")
    return out or (name or "")


def floor_text(m, f):
    cur = MARKETS[m]["cur"]
    t = "股價 ≥ %s%s" % (cur, _n(f[0]))
    if f[1]:
        t += "、成交量 ≥ %s 股" % n0(f[1])
    if f[2]:
        t += "、成交額 ≥ %s%s" % (cur, big(f[2]))
    return t


def scan_status(requested, fetched):
    if fetched == 0:
        return "failed"
    return "ok" if fetched >= requested else "partial"


def print_failure(requested, fetched, failed, symbols, out_path, wrote):
    print("掃描失敗：要求 %s 隻，取得 %s 隻圖表。" % (n0(requested), n0(fetched)), file=sys.stderr)
    reasons = summarize_failures(failed, symbols)
    if reasons:
        print("主要原因：" + "；".join("%s（%s 隻）" % (r, n0(n)) for r, n in reasons), file=sys.stderr)
    print("這個結果不代表「沒有訊號」，只代表沒有數據可以判斷。", file=sys.stderr)
    if not wrote:
        print("觀察名單沒有更新，%s 保留上一次的內容。" % out_path, file=sys.stderr)
    print("請檢查網絡後重試，或用 --offline 讀取已儲存的數據。", file=sys.stderr)


def status_line(status, requested, fetched, nfailed, reasons):
    if status == "ok":
        return "狀態：完整｜取得 %s／%s 隻圖表" % (n0(fetched), n0(requested))
    line = "狀態：部分完成｜取得 %s／%s 隻圖表（%s 隻失敗或沒有數據" % (n0(fetched), n0(requested), n0(nfailed))
    if reasons:
        line += "，主要原因：" + "；".join("%s %s 隻" % (r, n0(n)) for r, n in reasons)
    line += "）"
    if fetched < 0.8 * requested:
        line += "\n⚠️ 覆蓋率低於八成，結果不可以當成全市場。"
    return line


# ---------------------------------------------------------------- 指令

def cmd_universe(a):
    t0 = time.time()
    if (a.market or "us") == "hk":
        return cmd_universe_hk(a, t0)
    out = a.out or MARKETS["us"]["universe"]
    texts = {}
    for k, fname in enumerate(NASDAQ_FILES):
        if a.offline:
            p = os.path.join(a.offline, fname)
            if not os.path.exists(p):
                raise ScanError("%s 內沒有 %s" % (a.offline, fname))
            with open(p, encoding="utf-8", errors="replace") as fh:
                texts[fname] = fh.read()
        else:
            if k and a.pause:
                SLEEP(a.pause)
            try:
                texts[fname] = http_get(NASDAQ_URL + fname, timeout=60)
            except urllib.error.HTTPError as e:
                raise ScanError("nasdaqtrader.com 回覆 HTTP %d（%s）" % (e.code, fname))
            except (urllib.error.URLError, OSError) as e:
                raise ScanError("無法連接 nasdaqtrader.com：%s" % getattr(e, "reason", e))
    kept, counts, created = build_universe(texts)
    if not a.no_write and kept:
        write_lines(out, kept)
    dropped = {k: v for k, v in counts.items() if k not in ("keep", "rows")}
    if a.json:
        print(json.dumps({"market": "us", "count": len(kept), "rows": counts.get("rows", 0),
                          "files_created": created, "dropped": dropped, "out": None if a.no_write else out,
                          "seconds": round(time.time() - t0, 1)}, indent=2, ensure_ascii=False))
    else:
        print("美股名單｜Nasdaq Trader 代號檔%s，共 %s 行。" % (
            ("（檔案時間：美東 %s）" % created) if created else "", n0(counts.get("rows", 0))))
        print("保留 %s 隻美國上市普通股、普通股份及 ADR。" % n0(len(kept)))
        print("剔除：" + "、".join("%s %s" % (k, n0(v)) for k, v in sorted(dropped.items(), key=lambda kv: -kv[1]))
              + "。")
        if not a.no_write:
            print("已寫入 %s（每行一個 代號|名稱）。" % out)
    return 0 if kept else 2


def write_lines(path, kept):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for sym, name in kept:
            fh.write("%s|%s\n" % (sym, name))


def cmd_universe_hk(a, t0):
    out = a.out or MARKETS["hk"]["universe"]
    if a.offline:
        p = os.path.join(a.offline, HKEX_FILE) if os.path.isdir(a.offline) else a.offline
        if not os.path.exists(p):
            raise ScanError("找不到 %s" % p)
        with open(p, "rb") as fh:
            blob = fh.read()
    else:
        try:
            blob = http_get(HKEX_URL, timeout=120, binary=True)
        except urllib.error.HTTPError as e:
            raise ScanError("hkex.com.hk 回覆 HTTP %d" % e.code)
        except (urllib.error.URLError, OSError) as e:
            raise ScanError("無法連接 hkex.com.hk：%s" % getattr(e, "reason", e))
    kept, counts, updated = build_universe_hk(blob)
    if not a.no_write and kept:
        write_lines(out, kept)
    dropped = {k: v for k, v in counts.items() if k not in ("keep", "rows")}
    if a.json:
        print(json.dumps({"market": "hk", "count": len(kept), "rows": counts.get("rows", 0), "updated": updated,
                          "dropped": dropped, "out": None if a.no_write else out,
                          "seconds": round(time.time() - t0, 1)}, indent=2, ensure_ascii=False))
    else:
        print("港股名單｜港交所證券名單%s，共 %s 隻證券。" % (("（更新至 %s）" % updated) if updated else "",
                                               n0(counts.get("rows", 0))))
        print("保留 %s 隻港元櫃台股本證券（主板及 GEM）。" % n0(len(kept)))
        top = sorted(dropped.items(), key=lambda kv: -kv[1])[:6]
        if top:
            print("剔除：" + "、".join("%s %s" % (k, n0(v)) for k, v in top) + "。")
        if not a.no_write:
            print("已寫入 %s（每行一個 代號|名稱）。" % out)
    return 0 if kept else 2


def cmd_daily(a):
    t0 = time.time()
    offline_syms = None
    data, failed, detail = {}, {}, {}
    if a.offline:
        data, failed = load_offline(a.offline)
        offline_syms = sorted(set(data) | set(failed))
    symbols = read_symbols(a, offline_syms)
    market = resolve_market(a, symbols, "daily")
    markets = sorted({market_of(s) for s in symbols})
    now = parse_now(a.now, market if market in MARKETS else "us")
    floors = {}
    for m in markets:
        p, v, t = DEFAULT_FLOORS[(m, "daily")]
        floors[m] = (p if a.min_price is None else a.min_price, v if a.min_volume is None else a.min_volume,
                     t if a.min_turnover is None else a.min_turnover)
    benches = [MARKETS[m]["benchmark"] for m in markets]
    hists = {} if a.offline else {m: _load_json(turnover_path(m), {}) for m in markets if m in MARKETS}
    if not a.offline:
        fetch_list = symbols + [b for b in benches if b not in symbols]
        progress(a, "第一階段：%s 隻的日線收市價（%d 次批量請求）..."
                 % (n0(len(fetch_list)), (len(fetch_list) + SPARK_MAX - 1) // SPARK_MAX))
        cached = {x: SPARK_CACHE[x] for x in fetch_list if x in SPARK_CACHE}
        need = [x for x in fetch_list if x not in cached]
        if cached:
            progress(a, "  沿用排名時讀到的 %s 隻日線，只需另外讀取 %s 隻。" % (n0(len(cached)), n0(len(need))))
        data, failed = fetch_spark(need, DAILY_RANGE, "1d", a.pause, a) if need else ({}, {})
        data.update(cached)
        if not getattr(a, "no_write", False):
            try:
                record_turnover(data, now)
            except OSError:
                pass
        # 第二階段：流動性合格的，按成交額排序，逐隻讀完整日線圖
        liquid = []
        for s in symbols:
            sd = data.get(s)
            if not sd:
                continue
            mk_s = market_of(s)
            price, vol, live = liquidity_inputs(s, sd.get("meta") or {}, daily_bars(sd, now, mk_s), now, mk_s,
                                                hists.get(mk_s))
            price = price or 0
            p, v, t = floors[mk_s]
            if vol is None:                          # 交易中又沒有完整成交數據：以股價過門檻，排序放後
                if is_index(s) or price >= p:
                    liquid.append((s, -1))
                continue
            if is_index(s) or (price >= p and (v <= 0 or vol >= v) and (t <= 0 or price * vol >= t)):
                liquid.append((s, price * vol))
        liquid.sort(key=lambda x: -x[1])
        cap = a.max_detail if a.max_detail else len(liquid)
        want = [s for s, _ in liquid[:cap]]
        if want:
            progress(a, "第二階段：%s 隻的完整日線圖（開高低收量）..." % n0(len(want)))
            detail, _dfail = fetch_charts(want, DAILY_RANGE, "1d", a.pause, a.workers, a)
    bench = bench_returns(dict(data, **detail), now, markets)
    hits, counts, last_date = scan_daily(data, symbols, now, 0, 0, 0, detail=detail, bench=bench, floors=floors,
                                         turnover_hist=hists)
    nfailed = len(symbols) - counts["fetched"]
    status = scan_status(len(symbols), counts["fetched"])
    as_of = ("%s close" % last_date.isoformat()) if last_date else None
    as_of_mk = {m: "%s close" % d.isoformat() for m, d in LAST_DATES.items()}
    mname = "＋".join(MARKETS[m]["name"] for m in markets)
    doc = {"created_by": "trader-scanner", "created_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "mode": "daily",
           "market": market, "status": status, "as_of": as_of, "as_of_by_market": as_of_mk,
           "universe": len(symbols), "scanned": counts["scanned"], "failed": nfailed, "ohlcv": counts["ohlcv"], "source": "yahoo",
           "filters": {m: {"min_price": f[0], "min_volume": f[1], "min_turnover": f[2]} for m, f in floors.items()},
           "benchmarks": {m: b for m, (b, _) in bench.items()}, "note": NOTE, "note_zh": NOTE_ZH, "hits": hits}
    names = load_names(a, markets)
    for h in hits:
        h["name"] = names.get(h["symbol"], "")
    doc["focus"] = []
    for f, fname in DEFAULT_FOCUS:
        if f in symbols:
            row = dict(FOCUS_ROWS.get(f) or {"symbol": f, "market": market_of(f), "skipped": "未能取得數據"})
            row["name"] = fname
            doc["focus"].append(row)
    doc["floors_text"] = {m: floor_text(m, f) for m, f in floors.items()}
    doc["generated_user_time"] = (now + datetime.timedelta(hours=USER_OFFSET)).strftime("%Y-%m-%d %H:%M")
    doc["fail_reasons"] = summarize_failures(failed, symbols)
    if getattr(a, "scope", None):
        doc["scope"] = a.scope
    if a.offline:
        doc["offline"] = os.path.basename(a.offline.rstrip("/"))
    wrote = False
    if status != "failed" and not a.no_write:
        write_json(a.out, doc)
        wrote = True
    if getattr(a, "report", None):
        doc["fail_reasons"] = doc.get("fail_reasons") or summarize_failures(failed, symbols)
        progress(a, "已產生報告：%s" % make_report([doc], {}, a.report))
    if a.json:
        print(json.dumps(dict(doc, counts=counts, seconds=round(time.time() - t0, 1)), indent=2, ensure_ascii=False))
        return 2 if status == "failed" else (0 if hits else 1)
    if status == "failed":
        print_failure(len(symbols), counts["fetched"], failed, symbols, a.out, wrote)
        return 2
    lm = market if market in MARKETS else "us"
    if len(LAST_DATES) > 1:
        upto = "、".join("%s %s" % (MARKETS[m]["name"], d.isoformat()) for m, d in sorted(LAST_DATES.items()))
    else:
        upto = last_date.isoformat() if last_date else "—"
    print("每日形態掃描｜%s｜收市數據截至 %s" % (mname, upto))
    print("執行時間：%s" % dual_clock(to_local(now, lm), lm, with_date=True))
    print(status_line(status, len(symbols), counts["fetched"], nfailed, summarize_failures(failed, symbols)))
    fl = "；".join("%s 股價 ≥ %s%s%s%s" % (MARKETS[m]["name"], MARKETS[m]["cur"], _n(f[0]),
                                       ("、成交量 ≥ %s 股" % n0(f[1])) if f[1] else "",
                                       ("、成交額 ≥ %s%s" % (MARKETS[m]["cur"], big(f[2]))) if f[2] else "")
                  for m, f in floors.items())
    print("流動性門檻：%s（指數不設門檻）" % fl)
    basis = ("全部用完整日線圖（開高低收量）" if counts["ohlcv"] == counts["scanned"] else
             "%s 隻用完整日線圖，%s 隻只有收市價（只計原版五個形態）"
             % (n0(counts["ohlcv"]), n0(counts["scanned"] - counts["ohlcv"])))
    print("通過門檻 %s 隻%s；實際掃描 %s 隻，%s。" % (
        n0(counts["fetched"] - counts["illiquid"]),
        ("，%d 隻數據少於 %d 日" % (counts["short"], MIN_DAILY_BARS)) if counts["short"] else "",
        n0(counts["scanned"]), basis))
    if not a.offline and counts["scanned"] > counts["ohlcv"] and a.max_detail:
        print("（只有成交額最高的 %s 隻讀完整日線圖；--max-detail 0 可全部讀取，但較慢）" % n0(a.max_detail))
    if bench:
        print("相對大市基準：%s" % "、".join(MARKETS[m]["bench_name"] for m in bench))
    if hits:
        per = [(k, sum(1 for h in hits if k in h["setups"])) for k, _ in SETUPS]
        print("\n%d 隻符合規則：%s" % (len(hits), "、".join("%s %d" % (LABEL[k], n) for k, n in per if n)))
        print("按成交額排序：")
        print("  %-8s %13s %8s %6s %8s  %s" % ("代號", "收市", "變動", "RSI", "相對大市", "符合規則"))
        for h in hits[:a.show]:
            rs = "—" if h.get("rs_20d") is None else "%+.1f" % h["rs_20d"]
            chg = "—" if h.get("change_pct") is None else "%+.1f%%" % h["change_pct"]
            print("  %-8s %13s %8s %6.1f %8s  %s" % (h["symbol"], money(h["price"], h["currency"]), chg, h["rsi"],
                                                    rs, "、".join(LABEL[t] for t in h["setups"])))
        if len(hits) > a.show:
            print("  ……另有 %d 隻已寫入觀察名單（--show N 顯示更多）。" % (len(hits) - a.show))
    else:
        print("\n沒有圖表符合任何規則（數據完整，這是真正的「沒有結果」）。" if status == "ok"
              else "\n已取得的圖表沒有符合任何規則；但部分圖表未能取得，不代表全市場都沒有。")
    if wrote:
        print("已寫入 %s（mode daily，%d 隻）。" % (a.out, len(hits)))
    print(NOTE_ZH + " 如已安裝新聞監察 skill，可選定一隻後查看相關新聞。")
    return 0 if hits else 1


def cmd_orb(a):
    t0 = time.time()
    at = parse_hhmm(a.at) if a.at else None
    cfg = read_config(a.config)
    until = parse_hhmm(a.until or cfg.get("no_entries_after") or "15:30", "--until")
    data = failed = None
    explicit_day = None
    offline_syms = None
    if a.offline:
        data, failed = load_offline(a.offline)
        offline_syms = sorted(set(data) | set(failed))
    symbols = read_symbols(a, offline_syms)
    market = resolve_market(a, symbols, "orb")
    mk = MARKETS[market]
    now = parse_now(a.now, market)
    if a.offline and not a.now:
        days = [ts_to_local(s["t"][-1], market).date() for s in data.values() if s["t"]]
        if days:
            explicit_day = max(days)
            if at is None:
                raise ScanError("離線重播：請加 --at HH:MM 或 --now \"YYYY-MM-DD HH:MM\"")
    day, cutoff = orb_window(now, at, a.or_minutes, until, explicit_day, market)
    p_def, v_def, _ = DEFAULT_FLOORS[(market, "orb")]
    min_price = p_def if a.min_price is None else a.min_price
    min_volume = v_def if a.min_volume is None else a.min_volume
    confirm = None
    if not a.offline:
        today = to_local(parse_now(None), market).date()
        if (today - day).days > 6:
            raise ScanError("Yahoo 免費 5 分鐘數據只有幾日：%s 請用 --offline 重播" % day.isoformat())
        rng = "1d" if day == today else "5d"
        progress(a, "第一階段：%s 隻的 5 分鐘收市價（%d 次批量請求）..."
                 % (n0(len(symbols)), (len(symbols) + SPARK_MAX - 1) // SPARK_MAX))
        data, failed = fetch_spark(symbols, rng, "%dm" % BAR_MIN, a.pause, a)
        done = []

        def confirm(sym):
            if a.pause:
                SLEEP(a.pause)
            done.append(sym)
            if len(done) % 50 == 0:
                progress(a, "  第二階段：已讀 %d 張圖" % len(done))
            return parse_chart(yahoo_get(chart_path(sym, rng, "%dm" % BAR_MIN)), sym)
    hits, counts, failed2 = scan_orb(data, symbols, day, cutoff, a.or_minutes, min_price, min_volume, confirm,
                                     a.max_confirm, market)
    failed = dict(failed or {})
    failed.update(failed2)
    nfailed = len([s for s in symbols if s in failed])
    status = scan_status(len(symbols), counts["fetched"])
    if status == "ok" and (counts["unconfirmed"] or failed2):
        status = "partial"
    as_of = "%s %s %s" % (day.isoformat(), cutoff.strftime("%H:%M"), "ET" if market == "us" else "HKT")
    doc = {"created_by": "trader-scanner", "created_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "mode": "orb",
           "market": market, "status": status, "as_of": as_of, "universe": len(symbols),
           "scanned": counts["scanned"], "failed": nfailed, "unconfirmed": counts["unconfirmed"], "source": "yahoo",
           "or_minutes": a.or_minutes, "interval": "%dm" % BAR_MIN,
           "filters": {"min_price": min_price, "min_volume": min_volume}, "note": NOTE, "note_zh": NOTE_ZH,
           "hits": hits}
    if a.offline:
        doc["offline"] = os.path.basename(a.offline.rstrip("/"))
    wrote = False
    if status != "failed" and not a.no_write:
        write_json(a.out, doc)
        wrote = True
    if getattr(a, "report", None):
        doc["fail_reasons"] = doc.get("fail_reasons") or summarize_failures(failed, symbols)
        progress(a, "已產生報告：%s" % make_report([doc], {}, a.report))
    if a.json:
        print(json.dumps(dict(doc, counts=counts, seconds=round(time.time() - t0, 1)), indent=2, ensure_ascii=False))
        return 2 if status == "failed" else (0 if hits else 1)
    if status == "failed":
        print_failure(len(symbols), counts["fetched"], failed, symbols, a.out, wrote)
        return 2
    open_dt = datetime.datetime.combine(day, session(day, market)[0][0])
    range_end = open_dt + datetime.timedelta(minutes=a.or_minutes)
    print("開市區間突破掃描｜%s｜%s" % (mk["name"], day_label(day)))
    print("數據截至：%s" % dual_clock(cutoff, market))
    print("開市區間：首 %d 分鐘（%s 至 %s），5 分鐘圖，Yahoo 數據（有延遲，非即時）"
          % (a.or_minutes, hm(open_dt), hm(range_end)))
    print(status_line(scan_status(len(symbols), counts["fetched"]), len(symbols), counts["fetched"], nfailed,
                      summarize_failures(failed, symbols)))
    print("可掃描 %s 隻%s%s；初步符合 %s 隻，已用最高／最低價確認 %s 隻。" % (
        n0(counts["scanned"]),
        ("（%s 隻缺少K線，可能停牌或交投疏落）" % n0(counts["unusable"])) if counts["unusable"] else "",
        ("，%s 隻低於股價／成交量門檻" % n0(counts["illiquid"])) if counts["illiquid"] else "",
        n0(counts["candidates"]), n0(counts["confirmed"])))
    if counts["gappy"]:
        print("另有 %s 隻初步符合，但完整數據也缺少K線（交投疏落或停牌），不計算在內。" % n0(counts["gappy"]))
    if counts["unconfirmed"]:
        print("⚠️ 部分完成：另有 %s 隻初步符合但未確認（只確認成交額最高的 %s 隻；--max-confirm 0 可全部確認）。"
              % (n0(counts["unconfirmed"]), n0(a.max_confirm)))
    if hits:
        base = ("已確認的 %s 隻" % n0(counts["confirmed"])) if (counts["unconfirmed"] or counts["gappy"]) \
            else ("%s 隻" % n0(counts["scanned"]))
        print("\n%s 中有 %d 隻於 %s 前收市價升穿開市區間高位：" % (base, len(hits), hm(cutoff)))
        user_col = market == "us"
        print("  %8s %s %-8s %13s  %-19s %8s" % ("突破時間", ("%-8s" % "新加坡時間") if user_col else "", "代號",
                                               "價格", "開市區間（低 – 高）", "高於區間"))
        for h in hits[:a.show]:
            t = datetime.datetime.combine(day, parse_hhmm(h["bar_start"])) + datetime.timedelta(minutes=BAR_MIN)
            uc = ("%-10s" % hm(user_time(t, market))) if user_col else ""
            print("  %8s %s %-8s %13s  %-19s %+7.2f%%" % (
                hm(t), uc, h["symbol"], money(h["price"], mk["cur"]),
                "%s – %s" % (_p(h["or_low"]), _p(h["or_high"])), h["pct_over"]))
        if len(hits) > a.show:
            print("  ……另有 %d 隻已寫入觀察名單（--show N 顯示更多）。" % (len(hits) - a.show))
        print("越遲突破的，價位越接近現價；舊的突破可能已經走遠。")
    else:
        print("\n截至 %s，沒有圖表收市價升穿開市區間高位。" % hm(cutoff))
    if wrote:
        print("已寫入 %s（mode orb，%d 隻）。" % (a.out, len(hits)))
    print(NOTE_ZH + " 如已安裝新聞監察或入市時機 skill，可選定一隻後交給它們。")
    return 0 if hits else 1


# ---------------------------------------------------------------- 成交額排名（--top-us／--top-hk）

RANK_DAYS = 20       # 平均成交額最多用多少個交易日
RANK_MAX_AGE = 7     # 排名超過多少日便以全市場重新排名


def turnover_path(m):
    return os.path.join("trader", "turnover-%s.json" % m)


def rank_path(m):
    return os.path.join("trader", "rank-%s.json" % m)


def _load_json(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def record_turnover(data, now_utc, markets=None):
    """把 spark 回覆中每隻股票最近一個完整交易日的成交額記入 trader/turnover-<市場>.json。
    市場交易中（當日成交未完）不記錄，免得低估；但該股完全沒有記錄時，先記錄當日已有的成交額，
    令首次在交易時段執行的用家也有初步排名。"""
    by_mk = {}
    hists = {}
    for sym, s in data.items():
        mk = market_of(sym)
        if mk not in MARKETS or is_index(sym) or (markets and mk not in markets):
            continue
        meta = s.get("meta") or {}
        p, v, t = meta.get("regularMarketPrice"), meta.get("regularMarketVolume"), meta.get("regularMarketTime")
        if not p or v is None or not t:
            continue
        local = ts_to_local(t, mk)
        end = session_end(local.date(), mk)
        if end is not None and to_local(now_utc, mk).date() == local.date() and to_local(now_utc, mk).time() < end:
            if mk not in hists:
                hists[mk] = _load_json(turnover_path(mk), {})
            if hists[mk].get(sym):
                continue
        by_mk.setdefault(mk, {})[sym] = (local.date().isoformat(), round(p * v))
    for mk, rows in by_mk.items():
        path = turnover_path(mk)
        hist = _load_json(path, {})
        for sym, (d, tv) in rows.items():
            h = hist.setdefault(sym, {})
            h[d] = tv
            if len(h) > RANK_DAYS:
                for k in sorted(h)[:-RANK_DAYS]:
                    del h[k]
        write_json(path, hist)


def ranked_symbols(m):
    """按平均成交額由高至低排列的代號，及排名資料。"""
    hist = _load_json(turnover_path(m), {})
    avg = {s: sum(h.values()) / len(h) for s, h in hist.items() if h}
    order = sorted(avg, key=lambda s: -avg[s])
    days = collections.Counter(len(hist[s]) for s in order[:500])
    typical = days.most_common(1)[0][0] if days else 0
    return order, typical


def ensure_rank(m, uni_syms, now_utc, pause=PAUSE, force=False):
    """排名不存在或超過 RANK_MAX_AGE 日：以全市場 spark（最近 5 日）重新記錄成交額。"""
    info = _load_json(rank_path(m), {})
    fresh = info.get("created") and \
        (now_utc - datetime.datetime.strptime(info["created"], "%Y-%m-%dT%H:%M:%SZ")).days < RANK_MAX_AGE
    if fresh and not force:
        return False, ""
    print("更新%s成交額排名：讀取全市場 %s 隻日線（每星期一次；數據會直接用於今次日線掃描）..."
          % (MARKETS[m]["name"], n0(len(uni_syms))), file=sys.stderr)
    data, failed = fetch_spark(uni_syms, DAILY_RANGE, "1d", pause)
    SPARK_CACHE.update(data)
    if not data:
        return False, "成交額排名未能更新（%s）" % ("；".join(r for r, _ in summarize_failures(failed, uni_syms))
                                             or "原因不明")
    record_turnover(data, now_utc, [m])
    write_json(rank_path(m), {"created": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"), "universe": len(uni_syms),
                              "fetched": len(data)})
    return True, ""


# ---------------------------------------------------------------- 自動模式（用家沒有指定股票）

def market_phase(market, now_utc, or_minutes=15, until=T(15, 30)):
    """-> (階段, 說明)。階段：open（可做 ORB）、pre、early、late、closed。"""
    m = MARKETS[market]
    local = to_local(now_utc, market)
    d = local.date()
    ok, why = trading_day(d, market)
    if not ok:
        return "closed", "%s今日（%s）休市：%s。" % (m["name"], day_label(d), why)
    sess = session(d, market)
    open_dt = datetime.datetime.combine(d, sess[0][0])
    close_dt = datetime.datetime.combine(d, sess[-1][1])
    first = open_dt + datetime.timedelta(minutes=or_minutes + BAR_MIN)
    if local < open_dt:
        return "pre", "%s尚未開市：%s 開市。" % (m["name"], dual_clock(open_dt, market, with_date=True))
    if local < first:
        return "early", "%s開市未滿 %d 分鐘：%s 後才可掃描。" % (m["name"], or_minutes + BAR_MIN,
                                                     dual_clock(first, market))
    if local >= close_dt:
        return "closed", "%s今日已於%s 收市。" % (m["name"], dual_clock(close_dt, market))
    if local.time() > until:
        return "late", "已過最後入市時間（%s時間 %s），開市區間突破已過期。" % (m["tz"], hm(until))
    return "open", ""


def _run_json(argv):
    """在同一程序內執行 daily／orb（--json），回傳 (exit code, doc 或 None, stderr 文字)。"""
    out, err = io.StringIO(), io.StringIO()
    import contextlib
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv + ["--json"])
    try:
        doc = json.loads(out.getvalue())
    except ValueError:
        doc = None
    return code, doc, err.getvalue().strip()


def ensure_universe(market, max_age_days=7):
    path = MARKETS[market]["universe"]
    fresh = os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age_days * 86400
    if fresh:
        return path, ""
    print("更新%s名單..." % MARKETS[market]["name"], file=sys.stderr)
    code, _, err = _run_json(["universe", "--market", market])
    if code == 0:
        return path, ""
    if os.path.exists(path):
        return path, "名單未能更新（%s），沿用舊名單。" % err.splitlines()[-1] if err else "名單未能更新，沿用舊名單。"
    return None, "未能下載%s名單：%s" % (MARKETS[market]["name"], err.splitlines()[-1] if err else "原因不明")


def make_report(docs, notes, path=None):
    import report  # 同一資料夾的 report.py
    if not path:
        stamp = (datetime.datetime.utcnow() + datetime.timedelta(hours=USER_OFFSET)).strftime("%Y%m%d-%H%M")
        path = os.path.join(REPORT_DIR, "scan-%s.html" % stamp)
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(report.build(docs, notes))
    return path


def cmd_auto(a):
    t0 = time.time()
    now = parse_now(a.now)
    markets = [a.market] if a.market else ["us", "hk"]
    docs, notes, lines = [], {}, []
    merged = []
    timing = []
    for m in markets:
        uni, warn = ensure_universe(m)
        if warn:
            lines.append(warn)
        if not uni:
            notes[m] = warn
            continue
        t_m = time.time()
        all_syms = symbols_from_file(uni)
        top = a.top_us if m == "us" else a.top_hk
        scope = "全市場 %s 隻" % n0(len(all_syms))
        syms = all_syms
        if top and top < len(all_syms):
            t_r = time.time()
            did, warn = ensure_rank(m, all_syms, now, PAUSE, force=a.rerank)
            if did:
                timing.append("%s成交額排名（每星期一次）：%d 秒" % (MARKETS[m]["name"], time.time() - t_r))
            if warn:
                lines.append(warn)
            order, ndays = ranked_symbols(m)
            listed = set(all_syms)
            order = [x for x in order if x in listed]
            if len(order) >= min(top, len(all_syms)) * 0.5:
                syms = order[:top]
                scope = "平均成交額最高的 %s 隻（全市場 %s 隻；以最近 %d 個交易日的成交額排名）" % (
                    n0(len(syms)), n0(len(all_syms)), ndays)
            else:
                lines.append("%s成交額排名資料不足，今次改為掃描全市場。" % MARKETS[m]["name"])
        focus = [f for f, _ in DEFAULT_FOCUS if market_of(f) == m]
        syms = focus + [x for x in syms if x not in focus]
        print("掃描%s日線：%s 隻..." % (MARKETS[m]["name"], n0(len(syms))), file=sys.stderr)
        t_d = time.time()
        argv = ["daily", "--market", m, "--symbols", ",".join(syms), "--universe", uni, "--scope", scope,
                "--out", "trader/scan-daily-%s.json" % m, "--max-detail", str(a.max_detail)]
        if a.now:
            argv += ["--now", a.now]
        code, doc, err = _run_json(argv)
        if doc:
            docs.append(doc)
            merged += doc.get("hits", [])
            lines.append("%s日線：%s，符合規則 %d 隻。" % (MARKETS[m]["name"],
                                                    {"ok": "完整", "partial": "部分完成", "failed": "掃描失敗"}[doc["status"]],
                                                    len(doc.get("hits", []))))
        else:
            lines.append("%s日線未能執行：%s" % (MARKETS[m]["name"], err.splitlines()[-1] if err else "原因不明"))
        timing.append("%s日線掃描（%s 隻）：%d 秒" % (MARKETS[m]["name"], n0(len(syms)), time.time() - t_d))
        phase, why = market_phase(m, now)
        if phase == "open" and not a.no_orb:
            print("掃描%s開市區間突破..." % MARKETS[m]["name"], file=sys.stderr)
            t_o = time.time()
            argv = ["orb", "--market", m, "--symbols", ",".join(syms), "--universe", uni,
                    "--out", "trader/scan-orb-%s.json" % m]
            if a.now:
                argv += ["--now", a.now]
            code, odoc, err = _run_json(argv)
            if odoc:
                docs.append(odoc)
                lines.append("%s開市區間突破：%d 隻。" % (MARKETS[m]["name"], len(odoc.get("hits", []))))
                timing.append("%s開市區間突破：%d 秒" % (MARKETS[m]["name"], time.time() - t_o))
            else:
                notes[m] = "開市區間突破未能執行：" + (err.splitlines()[-1] if err else "原因不明")
        else:
            notes[m] = why or "已按要求略過開市區間突破。"
    ok_docs = [d for d in docs if d.get("mode") == "daily" and d.get("status") != "failed"]
    if ok_docs and not a.no_write:
        wl = dict(ok_docs[0])
        wl.update({"market": ok_docs[0]["market"] if len(ok_docs) == 1 else "mixed", "hits": merged,
                   "universe": sum(d["universe"] for d in ok_docs), "scanned": sum(d["scanned"] for d in ok_docs),
                   "failed": sum(d["failed"] for d in ok_docs),
                   "as_of_by_market": {d["market"]: d["as_of"] for d in ok_docs},
                   "focus": sum((d.get("focus", []) for d in ok_docs), [])})
        wl.pop("counts", None)
        wl.pop("seconds", None)
        write_json(a.out, wl)
    path = make_report(docs, notes, a.report)
    for ln in lines:
        print(ln)
    for m, n in notes.items():
        print("開市區間突破（%s）：%s" % (MARKETS[m]["name"], n))
    for ln in timing:
        print("用時｜" + ln)
    print("報告：%s（總用時 %d 秒）" % (path, time.time() - t0))
    if not docs or all(d.get("status") == "failed" for d in docs):
        return 2
    return 0 if merged or any(d.get("hits") for d in docs) else 1


def _p(x):
    return "{:,.2f}".format(x)


def main(argv=None):
    ap = argparse.ArgumentParser(description="hkiei-stock-scanner：美股及港股日線形態、開市區間突破掃描（投創教育 HKIEI）。")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("universe", help="下載代號名單（美股：Nasdaq Trader；港股：港交所）")
    p.add_argument("--market", choices=("us", "hk"))
    p.add_argument("--out")
    p.add_argument("--offline", metavar="PATH", help="美股：含 nasdaqlisted.txt 的資料夾；港股：ListOfSecurities.xlsx")
    p.add_argument("--no-write", action="store_true")
    p.add_argument("--pause", type=float, default=PAUSE)
    p.add_argument("--json", action="store_true")

    def common(p):
        g = p.add_mutually_exclusive_group()
        g.add_argument("--symbols", help="以逗號分隔的代號，例如 TSLA,0700.HK,9988,^HSI")
        g.add_argument("--watchlist", metavar="FILE", help="watchlist.json 或每行一個代號的文字檔")
        p.add_argument("--market", choices=("us", "hk"), help="市場（預設按代號判斷；名單預設美股）")
        p.add_argument("--universe", help="代號名單，每行 代號|名稱")
        p.add_argument("--limit", type=int, help="只掃首 N 隻")
        p.add_argument("--min-price", type=float, help="最低股價（美股 5、港股 1）")
        p.add_argument("--min-volume", type=int, help="最低成交量（股）")
        p.add_argument("--offline", metavar="PATH", help="用已儲存的檔案代替網絡")
        p.add_argument("--now", help='假設現在是這個市場時間，例如 "2026-10-19 10:15"，或 ...Z（UTC）')
        p.add_argument("--out", default="trader/watchlist.json")
        p.add_argument("--no-write", action="store_true")
        p.add_argument("--pause", type=float, default=PAUSE, help="請求之間停頓秒數（%.1f）" % PAUSE)
        p.add_argument("--show", type=int, default=50, help="顯示多少隻（全部都會寫入）")
        p.add_argument("--quiet", action="store_true")
        p.add_argument("--json", action="store_true")

    p = sub.add_parser("daily", help="日線形態（收市後或開市前執行）")
    common(p)
    p.add_argument("--min-turnover", type=float, help="最低成交額（港股預設 2,000 萬港元）")
    p.add_argument("--max-detail", type=int, default=MAX_DETAIL,
                   help="第二階段讀完整日線圖的上限，按成交額（%d；0 = 全部）" % MAX_DETAIL)
    p.add_argument("--workers", type=int, default=WORKERS, help="同時讀取多少張圖（%d）" % WORKERS)
    p = sub.add_parser("orb", help="今日開市區間突破")
    common(p)
    p.add_argument("--or-minutes", type=int, default=15)
    p.add_argument("--max-confirm", type=int, default=MAX_CONFIRM,
                   help="第二階段確認上限，按成交額（%d；0 = 全部）" % MAX_CONFIRM)
    p.add_argument("--at", help="截至市場時間 HH:MM")
    p.add_argument("--until", help="HH:MM 之後不再入市（預設 config 的 no_entries_after，15:30）")
    p.add_argument("--config", default="trader/config.json")
    for q in (sub.choices["daily"], sub.choices["orb"]):
        q.add_argument("--report", metavar="HTML", help="同時產生互動 HTML 報告")
        q.add_argument("--scope", help=argparse.SUPPRESS)
    p = sub.add_parser("auto", help="用家沒有指定股票時：掃描全市場，市場開市中則加做 ORB，並產生 HTML 報告")
    p.add_argument("--market", choices=("us", "hk"), help="只掃一個市場（預設美股及港股）")
    p.add_argument("--now", help="假設現在的時間（美東時間，或 ...Z 為 UTC）")
    p.add_argument("--max-detail", type=int, default=MAX_DETAIL)
    p.add_argument("--no-orb", action="store_true", help="不做開市區間突破")
    p.add_argument("--top-us", type=int, default=2500, help="美股只掃平均成交額最高的 N 隻（2500；0 = 全市場）")
    p.add_argument("--top-hk", type=int, default=1000, help="港股只掃平均成交額最高的 N 隻（1000；0 = 全市場）")
    p.add_argument("--rerank", action="store_true", help="不論排名是否過期，都以全市場重新排名")
    p.add_argument("--out", default="trader/watchlist.json")
    p.add_argument("--report", metavar="HTML", help="報告路徑（預設 hkiei-stock-scanner-reports/scan-日期-時間.html）")
    p.add_argument("--no-write", action="store_true")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 2
    try:
        return {"universe": cmd_universe, "daily": cmd_daily, "orb": cmd_orb, "auto": cmd_auto}[a.cmd](a)
    except ScanError as e:
        print("scan.py：%s" % e, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("scan.py：已停止", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
