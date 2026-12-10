#!/usr/bin/env python3
"""hkiei-stock-scanner 的互動 HTML 報告（投創教育 HKIEI）。單一檔案、離線可開、不載入任何外部程式庫。

    python3 report.py trader/scan-daily-us.json -o hkiei-stock-scanner-reports/scan-20261210-2213.html

輸入：scan.py daily／orb 寫出的 JSON（可多個）；auto 指令會自動呼叫本程式。
版面：白色版面、青色頂線、深藍主色；分頁為各市場及「判定方法」；頂部有投創教育標誌及簡短聲明，
底部有課程報名、官網連結及完整的重要聲明。聲明不可刪除。
所有股票名稱及文字都以 textContent 寫入，不會執行資料內的 HTML。

Copyright (c) 2026 投創教育 HKIEI。以 PolyForm Noncommercial License 1.0.0 授權（見 LICENSE）。
"""

import argparse
import base64
import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import scan  # noqa: E402


# 報告頂部的簡短聲明及頁底的完整聲明（同一份文字亦用於 README 及 SKILL.md）
NOTICE = ("<b>重要聲明</b>本報告內容由人工智能（AI）自動生成，未經人手審核，並不代表投創教育及相關人士的立場。"
          "本報告只列出符合機械規則的圖表，只供教育及資訊參考，不構成任何投資建議，"
          "亦非任何證券或金融產品的買賣要約、要約邀請或招攬（並非投資邀約）。詳見頁底聲明。")
DISCLAIMER = [
    "<b>本報告內容由人工智能（AI）自動生成，未經人手審核，並不代表投創教育及相關人士的立場。</b>",
    "本報告及本工具只供教育及資訊參考用途，<b>不構成任何投資建議、財務建議、推薦或意見</b>。",
    "本報告內容<b>並非任何證券、期貨或其他金融產品的買賣要約、要約邀請或招攬（並非投資邀約）</b>，"
    "亦不應被視為作出任何投資決定的依據。",
    "「符合規則」只表示圖表符合一般技術分析的機械條件，<b>不代表股價會上升，亦不代表任何勝率或回報</b>。",
    "本報告沒有考慮任何人的投資目標、財務狀況或特定需要。閣下應自行獨立判斷，"
    "如有需要，請諮詢持牌專業顧問。",
    "股價及成交資料來自 Yahoo Finance 等第三方免費來源，可能有延遲、缺漏或錯誤，並非即時報價。"
    "投創教育不保證內容準確、完整或及時。",
    "<b>投資涉及風險，證券價格可升可跌，甚至變成毫無價值。</b>過往表現不代表將來表現。",
    "投創教育及其相關人士對任何人因使用本報告、本工具或依賴其內容而引致的任何直接或間接損失，<b>概不負責</b>。",
    "報告內的課程資料屬教育推廣，並非投資建議。",
]

# 每份報告底部的課程報名及官網連結
CTA_TEXT = "報名炒房交易員訓練導師Ringo的【環球市場短炒策略線上教學】"
CTA_URL = "https://signup.hkiei.com/ringo_webinar_tradernews_aiskill"
SITE_URL = "https://hkiei.com"
SITE_LABEL = "hkiei.com"
LOGO = os.path.join(HERE, "assets", "logo-hkiei.png")


def _logo_uri():
    try:
        with open(LOGO, "rb") as fh:
            return "data:image/png;base64," + base64.b64encode(fh.read()).decode("ascii")
    except OSError:
        return ""

MARKET_ORDER = ("us", "hk")

RULES = [
    ("突破", "breakout_20d", "收市價創 20 日新高", "最新收市價高於之前 20 個交易日的每一個收市價。", "收市價"),
    ("突破", "breakout_20d_high", "收市升穿 20 日最高價", "最新收市價高於之前 20 個交易日的最高價，比收市價新高嚴格。", "完整日線圖"),
    ("突破", "orb", "開市區間突破", "開市後首 15 分鐘的最高價為區間頂；之後 5 分鐘圖上首次出現收市價高於區間頂。", "5 分鐘圖"),
    ("趨勢", "bull_flag", "牛旗整固", "最後 5 日之前的 10 日累升逾 10%，最後 5 個收市價的波幅少於 5%。", "收市價"),
    ("趨勢", "reclaim_ma20", "重上 20 天平均線", "前一日收市價低於 20 天平均線，最新收市價高於 20 天平均線。", "收市價"),
    ("趨勢", "strong_vs_market", "20 日跑贏大市", "20 日回報比基準（美股 SPY、港股恒指）高 10 個百分點或以上。", "收市價＋基準"),
    ("量價", "volume_surge", "放量上升", "成交量達之前 20 日平均的 2 倍或以上，而且收市價上升。", "完整日線圖"),
    ("量價", "gap_up", "裂口高開", "開市價比前一日收市價高 3% 或以上。", "完整日線圖"),
    ("量價", "nr7", "7 日最窄波幅（NR7）", "最新一日的最高價與最低價差距，是 7 日內最窄。常被視為波動收窄。", "完整日線圖"),
    ("反彈", "oversold", "超賣", "14 日 RSI（Wilder 計法）低於 30。", "收市價"),
    ("反彈", "oversold_bounce", "超賣後回升", "前一日 RSI 低於 30，最新收市價上升。", "收市價"),
    ("警示", "gap_down", "裂口低開", "開市價比前一日收市價低 3% 或以上。列出作風險提示，不屬看好形態。", "完整日線圖"),
]

TEMPLATE = r"""<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>圖表掃描｜__TITLE__</title>
<style>
:root{
  color-scheme:light;font-size:106%;
  --navy:#131c47;--indigo:#0c0380;--cyan:#04d9dc;--pale-cyan:#7ff4f1;--teal:#00676c;
  --muted:#455669;--line:#c8d9e2;--tint:#f0f9fa;--sheet:#fff;--field:#f7fafc;
  --up:#00676c;--down:#b3261e;--warn:#8a5a00;--warn-bg:#fbf1dc;
  --display:"Songti TC","Noto Serif CJK HK","Noto Serif TC","PMingLiU",Georgia,serif;
  --measure:"Helvetica Neue","Inter",Arial,sans-serif;
}
*{box-sizing:border-box}
body{margin:0;background:#f3f6f9;color:var(--navy);
  font:1rem/1.8 "PingFang HK","PingFang TC","Noto Sans CJK TC","Microsoft JhengHei",system-ui,sans-serif}
main{width:min(1080px,100%);margin:0 auto;padding:34px 36px 46px;background:var(--sheet);min-height:100vh}
h1,h2,h3,p,ul,dl,dd{margin:0}
.num,td.n,th.n{font-family:var(--measure);font-variant-numeric:tabular-nums}
button{font:inherit}
a{color:var(--indigo)}
:focus-visible{outline:3px solid var(--teal);outline-offset:2px}
.top-rule{border-top:3px solid var(--cyan)}
.mast{display:flex;justify-content:space-between;gap:24px;padding:22px 0 18px;flex-wrap:wrap}
.kicker{color:var(--teal);font-size:.875rem;font-weight:600;letter-spacing:.06em}
.title{font:700 clamp(1.7rem,4vw,2.4rem)/1.35 var(--display);margin:6px 0 6px}
.when{font-size:.95rem;color:var(--muted)}
.when b{color:var(--navy);font-weight:600}
.notice{font-size:.85rem;color:var(--muted);border-top:1px solid var(--line);padding:9px 0;line-height:1.75}
.notice b{color:var(--navy);margin-right:6px}
.brand-logo{display:block;width:178px;max-width:42vw;height:auto}
.mast-side{display:flex;flex-direction:column;align-items:flex-end;justify-content:center}
.cta{margin:40px 0 0;padding:24px clamp(18px,3vw,30px);background:var(--tint);border:1px solid var(--line);border-top:3px solid var(--cyan);border-radius:5px;
  display:flex;align-items:center;justify-content:space-between;gap:20px;flex-wrap:wrap}
.cta-text{min-width:0;flex:1 1 360px}
.cta-kicker{font-size:.85rem;font-weight:650;color:var(--teal);letter-spacing:.05em}
.cta-title{font:700 1.25rem/1.6 var(--display);margin-top:4px}
.cta-site{font-size:.9rem;color:var(--muted);margin-top:6px}
.cta-site a{color:var(--indigo);font-weight:600}
.cta-btn{display:inline-block;background:var(--navy);color:#fff;text-decoration:none;font-weight:650;font-size:1rem;padding:11px 26px;border-radius:4px;white-space:nowrap}
.cta-btn:hover{background:var(--indigo);color:#fff}
.disclaimer{margin-top:26px;padding:20px 22px;border:1px solid var(--line);border-left:3px solid var(--navy);border-radius:5px;background:#fbfcfd}
.disclaimer h2{font-size:1rem;font-weight:700;margin-bottom:8px}
.disclaimer ol{margin:0;padding-left:1.4em;display:grid;gap:6px}
.disclaimer li{font-size:.85rem;line-height:1.75;color:var(--muted)}
.disclaimer li b{color:var(--navy)}
.copyright{font-size:.8rem;color:var(--muted);margin-top:14px;text-align:center}
@media print{.cta-btn{border:1px solid var(--navy)}}
.tabs{display:flex;gap:4px;border-bottom:1px solid var(--line);margin-top:6px;overflow-x:auto}
.tab{appearance:none;background:none;border:0;border-bottom:3px solid transparent;margin-bottom:-1px;
  padding:10px 16px 8px;font-size:1.04rem;font-weight:650;color:var(--muted);cursor:pointer;white-space:nowrap}
.tab[aria-selected="true"]{color:var(--navy);border-bottom-color:var(--cyan)}
.tab .cnt{font:600 .78rem var(--measure);margin-left:6px;padding:1px 8px;border-radius:10px;background:var(--tint);color:var(--teal)}
.panel{padding-top:24px}.panel[hidden]{display:none}
h2.sec{font:700 1.3rem/1.5 var(--display);margin:30px 0 4px;padding-top:12px;border-top:3px solid var(--cyan)}
.sec-note{font-size:.88rem;color:var(--muted);margin-bottom:12px}
.banner{border-radius:5px;padding:12px 16px;margin-bottom:16px;font-size:.95rem;border:1px solid var(--line);background:var(--tint)}
.banner.partial{background:var(--warn-bg);border-color:#ecd39a;color:var(--warn)}
.banner.failed{background:#fdecea;border-color:#f3b8b2;color:var(--down)}
.banner b{margin-right:8px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px}
.kpi{border:1px solid var(--line);border-top:3px solid var(--teal);border-radius:5px;padding:10px 14px}
.kpi dt{font-size:.8rem;color:var(--muted)}
.kpi dd{font:650 1.45rem/1.3 var(--measure);margin-top:2px}
.kpi dd small{font:500 .8rem "PingFang HK",sans-serif;color:var(--muted);margin-left:4px}
.meta-line{font-size:.85rem;color:var(--muted);margin-top:10px}
.bars{display:grid;gap:6px;margin-top:6px}
.bar{display:grid;grid-template-columns:12em minmax(0,1fr) 3.5em;gap:10px;align-items:center;cursor:pointer;
  background:none;border:0;padding:3px 4px;text-align:left;border-radius:4px;color:var(--navy)}
.bar:hover,.bar[aria-pressed="true"]{background:var(--tint)}
.bar .lb{font-size:.9rem}
.bar .track{height:12px;background:var(--field);border:1px solid var(--line);border-radius:3px;overflow:hidden}
.bar .fill{height:100%;background:var(--teal)}
.bar.cat-警示 .fill{background:var(--down)} .bar.cat-反彈 .fill{background:#4b6cb7} .bar.cat-量價 .fill{background:#04a7b0}
.bar .v{font:600 .9rem var(--measure);text-align:right}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(235px,1fr));gap:12px}
.card{border:1px solid var(--line);border-radius:6px;padding:12px 14px;background:#fff;cursor:pointer;text-align:left;color:var(--navy);display:flex;flex-direction:column;justify-content:flex-start;align-items:stretch}
.card:hover{border-color:var(--teal);box-shadow:0 2px 8px rgba(19,28,71,.08)}
.card .hd{display:flex;justify-content:space-between;gap:8px;align-items:baseline}
.card .hd>div:first-child{min-width:0;flex:1 1 auto}
.card .px{flex:0 0 auto}
.card .sym{font:700 1.02rem var(--measure)}
.card .nm{font-size:.82rem;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.card .px{font:600 1rem var(--measure);text-align:right}
.card .chg{font:600 .85rem var(--measure)}
.card.skip{cursor:default;background:var(--field)}
.up{color:var(--up)}.down{color:var(--down)}.flat{color:var(--muted)}
.chips{display:flex;flex-wrap:wrap;gap:4px;margin-top:6px}
.chip{font-size:.74rem;font-weight:600;padding:1px 7px;border-radius:3px;background:#e2f6f5;color:var(--teal);white-space:nowrap}
.chip.c-反彈{background:#e6ecfa;color:#2f4a8a}.chip.c-量價{background:#dff6f7;color:#03707a}
.chip.c-警示{background:#fdecea;color:var(--down)}.chip.c-趨勢{background:#eef5e6;color:#3d6b12}
.chip.none{background:#eef1f5;color:var(--muted)}
svg.spark{display:block;width:100%;height:56px;margin-top:6px}
svg.big{height:150px;background:var(--field);border:1px solid var(--line);border-radius:4px}
.spark .px-line{fill:none;stroke:var(--navy);stroke-width:1.6;vector-effect:non-scaling-stroke}
.spark .ma{stroke:var(--teal);stroke-dasharray:5 4;stroke-width:1.2;vector-effect:non-scaling-stroke}
.spark .hi{stroke:#d08a00;stroke-dasharray:2 3;stroke-width:1.2;vector-effect:non-scaling-stroke}
.legend{font-size:.78rem;color:var(--muted);display:flex;gap:14px;flex-wrap:wrap;margin-top:4px}
.legend i{display:inline-block;width:16px;border-top:2px dashed var(--teal);vertical-align:middle;margin-right:4px}
.legend i.h{border-top:2px dotted #d08a00}.legend i.p{border-top:2px solid var(--navy)}
.tools{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:8px 0 10px}
.tools input[type=search]{flex:1 1 220px;padding:7px 10px;border:1px solid var(--line);border-radius:4px;font:inherit}
.fbtn{border:1px solid var(--line);background:#fff;border-radius:14px;padding:3px 12px;font-size:.85rem;cursor:pointer;color:var(--navy)}
.fbtn[aria-pressed="true"]{background:var(--navy);border-color:var(--navy);color:#fff}
.clear{font-size:.85rem;color:var(--indigo);background:none;border:0;cursor:pointer;text-decoration:underline}
.tbl-wrap{overflow-x:auto;border:1px solid var(--line);border-radius:5px}
table{border-collapse:collapse;width:100%;font-size:.9rem}
th{background:var(--tint);text-align:left;font-weight:650;padding:8px 10px;white-space:nowrap;cursor:pointer;user-select:none;position:sticky;top:0}
th.n,td.n{text-align:right}
th[aria-sort="descending"]::after{content:" ▼";font-size:.7em}
th[aria-sort="ascending"]::after{content:" ▲";font-size:.7em}
td{padding:7px 10px;border-top:1px solid #e3ecf1;vertical-align:top}
tr.row{cursor:pointer}tr.row:hover{background:#fafcfd}
tr.detail td{background:var(--field);padding:12px 16px}
td .nm{display:block;font-size:.78rem;color:var(--muted);max-width:16em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.det{display:grid;grid-template-columns:minmax(0,1.4fr) minmax(0,1fr);gap:18px}
.det dl{display:grid;grid-template-columns:auto 1fr;gap:3px 12px;font-size:.88rem}
.det dt{color:var(--muted)}.det dd{font-family:var(--measure)}
.more{display:block;margin:12px auto 0;padding:7px 18px;border:1px solid var(--teal);color:var(--teal);background:#fff;border-radius:4px;cursor:pointer}
.empty{color:var(--muted);padding:14px 0}
.rules{width:100%}.rules td:first-child{white-space:nowrap}
.howto{font-size:.95rem;line-height:1.9}.howto li{margin:4px 0}
@media (max-width:640px){main{padding:22px 14px}.det{grid-template-columns:1fr}.bar{grid-template-columns:8.5em minmax(0,1fr) 3em}}
</style>
</head>
<body>
<main>
<div class="top-rule"></div>
<header class="mast">
  <div>
    <p class="kicker">股票形態掃描<span>｜</span><b>hkiei-stock-scanner</b></p>
    <h1 class="title" id="title"></h1>
    <p class="when" id="when"></p>
  </div>
  <div class="mast-side"><a href="__SITE_URL__" target="_blank" rel="noopener"><img class="brand-logo" src="__LOGO__" width="720" height="246" alt="投創教育 HKIEI"></a></div>
</header>
<p class="notice">__NOTICE__</p>
<nav class="tabs" role="tablist" id="tabs"></nav>
<div id="panels"></div>
<section class="cta" aria-label="課程報名">
  <div class="cta-text">
    <p class="cta-kicker">投創教育 HKIEI</p>
    <p class="cta-title">__CTA_TEXT__</p>
    <p class="cta-site">投創教育官網：<a href="__SITE_URL__" target="_blank" rel="noopener">__SITE_LABEL__</a></p>
  </div>
  <a class="cta-btn" href="__CTA_URL__" target="_blank" rel="noopener">立即報名</a>
</section>
<footer>
  <section class="disclaimer" aria-labelledby="disclaimer-title">
    <h2 id="disclaimer-title">重要聲明</h2>
    <ol>__DISCLAIMER__</ol>
  </section>
  <p class="copyright">© 2026 投創教育 HKIEI｜本工具以 PolyForm Noncommercial 1.0.0 授權，可免費使用及修改自用，不可作商業用途。</p>
</footer>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
(function(){
"use strict";
var D=JSON.parse(document.getElementById("data").textContent);
var SVGNS="http://www.w3.org/2000/svg";
function el(t,c,txt){var e=document.createElement(t);if(c)e.className=c;if(txt!=null)e.textContent=txt;return e;}
function sv(t,a){var e=document.createElementNS(SVGNS,t);for(var k in a)e.setAttribute(k,a[k]);return e;}
function fmt(x,d){if(x==null||isNaN(x))return "—";return Number(x).toLocaleString("en-US",{minimumFractionDigits:d==null?2:d,maximumFractionDigits:d==null?2:d});}
function pct(x){if(x==null)return "—";return (x>0?"+":"")+fmt(x,1)+"%";}
function cls(x){return x==null?"flat":(x>0?"up":(x<0?"down":"flat"));}
function cur(h){return h.symbol&&h.symbol.charAt(0)==="^"?"":(h.currency||"");}
function big(x){if(!x)return "—";if(x>=1e8)return fmt(x/1e8,1)+" 億";if(x>=1e4)return fmt(x/1e4,0)+" 萬";return fmt(x,0);}
function chips(setups){var w=el("div","chips");if(!setups||!setups.length){w.appendChild(el("span","chip none","未符合任何規則"));return w;}
  setups.forEach(function(s){w.appendChild(el("span","chip c-"+(D.cat[s]||""),D.label[s]||s));});return w;}
function spark(h,bigOne){
  var vals=h.spark||[];var W=300,H=bigOne?150:56,P=4;
  var svg=sv("svg",{"class":"spark"+(bigOne?" big":""),viewBox:"0 0 "+W+" "+H,preserveAspectRatio:"none",role:"img","aria-label":h.symbol+" 近期收市價走勢"});
  if(vals.length<2)return svg;
  var lines=[];if(h.ma20!=null)lines.push(["ma",h.ma20]);var hi=h.high20!=null?h.high20:h.high20_close;if(hi!=null)lines.push(["hi",hi]);
  var all=vals.concat(lines.map(function(l){return l[1];}));
  var lo=Math.min.apply(null,all),hiV=Math.max.apply(null,all);if(hiV===lo){hiV+=1;lo-=1;}
  function X(i){return P+(W-2*P)*i/(vals.length-1);}function Y(v){return H-P-(H-2*P)*(v-lo)/(hiV-lo);}
  lines.forEach(function(l){svg.appendChild(sv("line",{"class":l[0],x1:0,x2:W,y1:Y(l[1]),y2:Y(l[1])}));});
  svg.appendChild(sv("path",{"class":"px-line",d:vals.map(function(v,i){return (i?"L":"M")+X(i).toFixed(1)+","+Y(v).toFixed(1);}).join("")}));
  return svg;}
function legend(){var l=el("div","legend");
  [["p","收市價（約 60 個交易日）"],["","20 天平均線"],["h","20 日最高價"]].forEach(function(x){var s=el("span");var i=el("i",x[0]);s.appendChild(i);s.appendChild(document.createTextNode(x[1]));l.appendChild(s);});return l;}

document.getElementById("title").textContent=D.title;
var when=document.getElementById("when");
when.appendChild(document.createTextNode("報告產生時間："));when.appendChild(el("b",null,D.generated+"（新加坡／香港時間）"));

var tabs=document.getElementById("tabs"),panels=document.getElementById("panels");
function addTab(id,label,count){
  var b=el("button","tab",label);b.setAttribute("role","tab");b.id="tab-"+id;b.setAttribute("aria-controls","panel-"+id);
  if(count!=null){var c=el("span","cnt",String(count));b.appendChild(c);}
  var p=el("section","panel");p.id="panel-"+id;p.setAttribute("role","tabpanel");p.setAttribute("aria-labelledby",b.id);
  b.addEventListener("click",function(){select(id);});tabs.appendChild(b);panels.appendChild(p);return p;}
function select(id){if(history.replaceState)history.replaceState(null,"","#"+id);Array.prototype.forEach.call(tabs.children,function(b){var on=b.id==="tab-"+id;b.setAttribute("aria-selected",on?"true":"false");b.tabIndex=on?0:-1;});
  Array.prototype.forEach.call(panels.children,function(p){p.hidden=p.id!=="panel-"+id;});}
tabs.addEventListener("keydown",function(e){var t=Array.prototype.slice.call(tabs.children);var i=t.indexOf(document.activeElement);
  if(e.key==="ArrowRight"&&i>=0){t[(i+1)%t.length].click();t[(i+1)%t.length].focus();}
  if(e.key==="ArrowLeft"&&i>=0){t[(i-1+t.length)%t.length].click();t[(i-1+t.length)%t.length].focus();}});

D.markets.forEach(function(M){
  var daily=M.daily,hits=daily&&daily.status!=="failed"?daily.hits:[];
  var p=addTab(M.id,M.name,daily&&daily.status!=="failed"?hits.length:null);
  // 狀態
  if(daily){
    var b=el("div","banner "+daily.status);
    var st={ok:"掃描完整",partial:"部分完成",failed:"掃描失敗"}[daily.status]||daily.status;
    b.appendChild(el("b",null,st));
    var txt="取得 "+fmt(daily.universe-daily.failed,0)+"／"+fmt(daily.universe,0)+" 隻圖表。";
    if(daily.status==="partial")txt+="結果不可視為全市場。";
    if(daily.status==="failed")txt+="這不代表沒有訊號，只代表沒有數據可以判斷；觀察名單沒有更新。";
    if(daily.fail_reasons&&daily.fail_reasons.length)txt+=" 主要原因："+daily.fail_reasons.map(function(r){return r[0]+"（"+r[1]+" 隻）";}).join("；");
    b.appendChild(document.createTextNode(txt));p.appendChild(b);
  }else{p.appendChild(el("div","banner partial","本次沒有執行這個市場的日線掃描。"));}
  if(daily&&daily.status!=="failed"){
    var k=el("dl","kpis");
    [["掃描股票",daily.universe,"隻"],["通過流動性門檻",daily.scanned,"隻"],["使用完整日線圖",daily.ohlcv,"隻"],["符合規則",hits.length,"隻"],["多重規則（3 條以上）",M.multi.length,"隻"]].forEach(function(x){
      var d=el("div","kpi");d.appendChild(el("dt",null,x[0]));var dd=el("dd",null,fmt(x[1],0));dd.appendChild(el("small",null,x[2]));d.appendChild(dd);k.appendChild(d);});
    p.appendChild(k);
    p.appendChild(el("p","meta-line","收市數據截至 "+(M.as_of||"—")+"（"+M.tz_note+"）｜流動性門檻："+(M.floor||"—")+"｜相對大市基準："+M.bench));
    if(daily.scope)p.appendChild(el("p","meta-line","掃描範圍："+daily.scope+"。不在範圍內的股票沒有檢查。"));
    if(daily.ohlcv<daily.scanned)p.appendChild(el("p","meta-line","只有成交額最高的 "+fmt(daily.ohlcv,0)+" 隻讀取了完整日線圖；其餘只計算收市價形態（突破 20 日新高、牛旗、重上 20 天線、超賣、超賣後回升、跑贏大市）。"));
  }
  // 重點關注
  if(M.focus.length){
    p.appendChild(el("h2","sec","重點關注"));
    p.appendChild(el("p","sec-note","預設關注名單內的指數及大型股，不論有否符合規則都會列出。點擊卡片可查看詳細數據。"));
    var fc=el("div","cards");M.focus.forEach(function(f){fc.appendChild(card(f));});p.appendChild(fc);
  }
  // 多重規則
  if(daily&&daily.status!=="failed"){
    p.appendChild(el("h2","sec","同時符合多條規則"));
    p.appendChild(el("p","sec-note","同時符合 3 條或以上看好方向規則（不計「裂口低開」）的股票，按符合數目及成交額排列。符合數目多只代表多項條件同時出現，不代表勝率較高。"));
    if(M.multi.length){var mc=el("div","cards");M.multi.slice(0,18).forEach(function(h){mc.appendChild(card(h));});p.appendChild(mc);}
    else p.appendChild(el("p","empty","沒有股票同時符合 3 條或以上規則。"));
    // 形態分佈
    p.appendChild(el("h2","sec","各規則符合數目"));
    p.appendChild(el("p","sec-note","點擊任何一條，下方的完整列表會只顯示符合該規則的股票。"));
    var bars=el("div","bars");var mx=Math.max.apply(null,M.counts.map(function(c){return c[1];}).concat([1]));
    M.counts.forEach(function(c){var bt=el("button","bar cat-"+(D.cat[c[0]]||""));bt.type="button";bt.setAttribute("aria-pressed","false");bt.dataset.setup=c[0];
      bt.appendChild(el("span","lb",D.label[c[0]]));var tr=el("span","track");var fl=el("span","fill");fl.style.display="block";fl.style.width=(100*c[1]/mx)+"%";tr.appendChild(fl);bt.appendChild(tr);bt.appendChild(el("span","v",String(c[1])));bars.appendChild(bt);});
    p.appendChild(bars);
  }
  // ORB
  p.appendChild(el("h2","sec","開市區間突破（盤中）"));
  if(M.orb&&M.orb.status!=="failed"){
    p.appendChild(el("p","sec-note","數據截至 "+M.orb.as_of+"；開市區間為首 "+M.orb.or_minutes+" 分鐘。越遲突破的，價位越接近現價。"));
    if(M.orb.hits.length){var tw=el("div","tbl-wrap"),t=el("table");var th=el("tr");["突破時間（市場）","新加坡時間","代號","價格","開市區間（低至高）","高於區間頂"].forEach(function(x,i){var c=el("th",i>=3&&i!==4?"n":null,x);th.appendChild(c);});
      var thd=el("thead");thd.appendChild(th);t.appendChild(thd);var tb=el("tbody");
      M.orb.hits.forEach(function(h){var r=el("tr");[h.local_at,h.user_at,h.symbol,fmt(h.price),fmt(h.or_low)+" 至 "+fmt(h.or_high),pct(h.pct_over)].forEach(function(x,i){r.appendChild(el("td",i>=3&&i!==4?"n":null,x));});tb.appendChild(r);});
      t.appendChild(tb);tw.appendChild(t);p.appendChild(tw);}
    else p.appendChild(el("p","empty","截至數據時間，沒有圖表的收市價升穿開市區間頂。"));
  }else p.appendChild(el("p","empty",M.orb_note||"本次沒有執行開市區間突破掃描。"));
  // 全部結果
  if(daily&&daily.status!=="failed"){
    p.appendChild(el("h2","sec","全部符合規則的股票"));
    p.appendChild(el("p","sec-note","可搜尋代號或名稱、按類別篩選，或點擊欄位標題排序。點擊任何一行可展開走勢圖。"));
    p.appendChild(table(M,hits,p));
  }
});

// 判定方法
var rp=addTab("rules","判定方法",null);
rp.appendChild(el("h2","sec","這個 skill 如何找出股票"));
var ol=el("ol","howto");
["先按流動性門檻剔除股價太低或成交太少的股票（美股：股價 US$5 或以上、成交量 100 萬股或以上；港股：股價 HK$1 或以上、成交額 HK$2,000 萬或以上；指數不設門檻）。",
 "預設只掃描平均成交額最高的美股 2,500 隻及港股 1,000 隻（可改為全市場）；排名每星期按全市場成交額更新一次。",
 "以 Yahoo 批量報價讀取約 3 個月的日線收市價；再按成交額由高至低，為最多 300 隻股票讀取完整日線圖（開市價、最高價、最低價、收市價、成交量）。市場交易中，流動性以最近一個完整交易日的成交量判斷。",
 "逐隻檢查下表 12 條機械規則，符合任何一條就列出。只有收市價數據的股票，只檢查標明「收市價」的規則。",
 "結果按成交額排序；報告另外把同時符合 3 條或以上看好方向規則的股票排在前面，方便優先查看。",
 "盤中（開市 20 分鐘後）可另外執行開市區間突破掃描，以 5 分鐘圖判斷。"].forEach(function(x){ol.appendChild(el("li",null,x));});
rp.appendChild(ol);
var tw=el("div","tbl-wrap"),t=el("table","rules");var hr=el("tr");["類別","規則","條件","所需數據"].forEach(function(x){hr.appendChild(el("th",null,x));});
var thd=el("thead");thd.appendChild(hr);t.appendChild(thd);var tb=el("tbody");
D.rules.forEach(function(r){var tr=el("tr");var c0=el("td");c0.appendChild(el("span","chip c-"+r[0],r[0]));tr.appendChild(c0);[r[2],r[3],r[4]].forEach(function(x){tr.appendChild(el("td",null,x));});tb.appendChild(tr);});
t.appendChild(tb);tw.appendChild(t);rp.appendChild(tw);
rp.appendChild(el("h2","sec","用家沒有指定股票時"));
var ul=el("ul","howto");
["只說市場（例如「美股」）：掃描該市場平均成交額最高的股票（美股 2,500 隻、港股 1,000 隻）。","連市場也沒有說：美股及港股都掃描。",
 "如當時其中一個市場已開市超過 20 分鐘，而且未過最後入市時間（預設市場時間 15:30），會加做該市場的開市區間突破掃描。",
 "報告頂部固定列出重點關注名單：恒生指數、阿里巴巴、騰訊、小米、美團、京東、標普 500、道指、納指，以及蘋果、微軟、Alphabet、亞馬遜、Meta、輝達、Tesla。"].forEach(function(x){ul.appendChild(el("li",null,x));});
rp.appendChild(ul);
rp.appendChild(el("h2","sec","限制"));
var ul2=el("ul","howto");
["所有規則都是一般技術分析的機械條件，門檻（例如放量 2 倍、裂口 3%、跑贏 10 個百分點）是預設值，可以調整。",
 "「符合規則」不等於「會上升」；報告不提供勝率、回報或買賣建議。",
 "Yahoo 免費數據有延遲，亦可能缺漏；報告會標示部分完成或失敗，失敗不代表沒有訊號。",
 "股價走遠後結果便會過時，需要重新掃描。"].forEach(function(x){ul2.appendChild(el("li",null,x));});
rp.appendChild(ul2);

var want=(location.hash||"").replace("#","");
select(document.getElementById("panel-"+want)?want:(D.markets.length?D.markets[0].id:"rules"));

function card(h){
  var skip=!!h.skipped;var c=el(skip?"div":"button","card"+(skip?" skip":""));if(!skip)c.type="button";
  var hd=el("div","hd");var left=el("div");left.appendChild(el("div","sym",h.symbol));left.appendChild(el("div","nm",h.name||""));hd.appendChild(left);
  if(!skip){var right=el("div","px");right.appendChild(el("div",null,cur(h)+fmt(h.price)));right.appendChild(el("div","chg "+cls(h.change_pct),pct(h.change_pct)));hd.appendChild(right);}
  c.appendChild(hd);
  if(skip){c.appendChild(el("p","sec-note",h.skipped));return c;}
  c.appendChild(spark(h,false));c.appendChild(chips(h.setups));
  c.addEventListener("click",function(){openDetail(h);});return c;}
function openDetail(h){
  var panel=document.getElementById("panel-"+h.market);var input=panel&&panel.querySelector("input[type=search]");
  if(input){input.value=h.symbol;input.dispatchEvent(new Event("input"));var row=panel.querySelector("tr.row");if(row){row.click();row.scrollIntoView({behavior:"smooth",block:"center"});}}
}
function detailCell(h,colspan){
  var td=el("td");td.colSpan=colspan;var g=el("div","det");var l=el("div");l.appendChild(spark(h,true));l.appendChild(legend());g.appendChild(l);
  var dl=el("dl");[["收市日",h.close_date],["收市價",cur(h)+fmt(h.price)],["當日變動",pct(h.change_pct)],["RSI（14 日）",fmt(h.rsi,1)],
   ["20 天平均線",fmt(h.ma20)],["20 日最高價",h.high20!=null?fmt(h.high20):"—（只有收市價）"],["ATR（14 日）",fmt(h.atr14)],
   ["成交量／20 日均量",h.rel_volume!=null?fmt(h.rel_volume,1)+" 倍":"—"],["開市裂口",h.gap_pct!=null?pct(h.gap_pct):"—"],
   ["20 日相對大市",h.rs_20d!=null?(h.rs_20d>0?"+":"")+fmt(h.rs_20d,1)+" 個百分點":"—"],["成交額",(h.currency||"")+big(h.turnover)],
   ["數據基礎",h.basis==="ohlcv"?"完整日線圖":"只有收市價"]].forEach(function(x){dl.appendChild(el("dt",null,x[0]));dl.appendChild(el("dd",null,x[1]));});
  g.appendChild(dl);td.appendChild(g);var r=el("tr","detail");r.appendChild(td);return r;}
function table(M,hits,panel){
  var box=el("div");var tools=el("div","tools");var q=el("input");q.type="search";q.placeholder="搜尋代號或名稱";q.setAttribute("aria-label","搜尋代號或名稱");tools.appendChild(q);
  var cats=["突破","趨勢","量價","反彈","警示"],on={};
  cats.forEach(function(c){var b=el("button","fbtn",c);b.type="button";b.setAttribute("aria-pressed","false");b.addEventListener("click",function(){on[c]=!on[c];b.setAttribute("aria-pressed",on[c]?"true":"false");render(true);});tools.appendChild(b);});
  var setupOnly=null;var clr=el("button","clear","清除篩選");clr.type="button";tools.appendChild(clr);box.appendChild(tools);
  var info=el("p","sec-note");box.appendChild(info);
  var cols=[["代號","symbol",false],["收市價","price",true],["變動","change_pct",true],["RSI","rsi",true],["相對大市","rs_20d",true],["成交額","turnover",true],["規則數","n",true],["符合規則",null,false]];
  var sortKey="n",dir=-1,limit=50;
  var tw=el("div","tbl-wrap"),t=el("table"),thd=el("thead"),hr=el("tr");
  cols.forEach(function(c){var th=el("th",c[2]?"n":null,c[0]);if(c[1]){th.tabIndex=0;th.addEventListener("click",function(){if(sortKey===c[1])dir=-dir;else{sortKey=c[1];dir=c[1]==="symbol"?1:-1;}render(false);});
    th.addEventListener("keydown",function(e){if(e.key==="Enter")th.click();});}th.dataset.key=c[1]||"";hr.appendChild(th);});
  thd.appendChild(hr);t.appendChild(thd);var tb=el("tbody");t.appendChild(tb);tw.appendChild(t);box.appendChild(tw);
  var more=el("button","more","顯示更多");more.type="button";more.addEventListener("click",function(){limit+=50;render(false);});box.appendChild(more);
  hits.forEach(function(h){h.n=h.setups.filter(function(s){return s!=="gap_down";}).length;});
  panel.querySelectorAll(".bar").forEach(function(b){b.addEventListener("click",function(){var s=b.dataset.setup;setupOnly=setupOnly===s?null:s;
    panel.querySelectorAll(".bar").forEach(function(x){x.setAttribute("aria-pressed",x.dataset.setup===setupOnly?"true":"false");});render(true);tw.scrollIntoView({behavior:"smooth",block:"start"});});});
  clr.addEventListener("click",function(){q.value="";on={};setupOnly=null;tools.querySelectorAll(".fbtn").forEach(function(b){b.setAttribute("aria-pressed","false");});
    panel.querySelectorAll(".bar").forEach(function(x){x.setAttribute("aria-pressed","false");});render(true);});
  q.addEventListener("input",function(){render(true);});
  function render(reset){if(reset)limit=50;
    var s=q.value.trim().toUpperCase();var act=cats.filter(function(c){return on[c];});
    var rows=hits.filter(function(h){if(s&&h.symbol.toUpperCase().indexOf(s)<0&&(h.name||"").toUpperCase().indexOf(s)<0)return false;
      if(setupOnly&&h.setups.indexOf(setupOnly)<0)return false;
      if(act.length&&!h.setups.some(function(x){return act.indexOf(D.cat[x])>=0;}))return false;return true;});
    rows.sort(function(a,b){var x=a[sortKey],y=b[sortKey];if(x==null)return 1;if(y==null)return -1;
      if(x<y)return -dir;if(x>y)return dir;return (b.turnover||0)-(a.turnover||0);});
    hr.querySelectorAll("th").forEach(function(th){if(th.dataset.key===sortKey)th.setAttribute("aria-sort",dir>0?"ascending":"descending");else th.removeAttribute("aria-sort");});
    tb.textContent="";
    rows.slice(0,limit).forEach(function(h){var r=el("tr","row");r.tabIndex=0;
      var c0=el("td");c0.appendChild(el("b",null,h.symbol));c0.appendChild(el("span","nm",h.name||""));r.appendChild(c0);
      r.appendChild(el("td","n",cur(h)+fmt(h.price)));r.appendChild(el("td","n "+cls(h.change_pct),pct(h.change_pct)));
      r.appendChild(el("td","n",fmt(h.rsi,1)));r.appendChild(el("td","n "+cls(h.rs_20d),h.rs_20d!=null?(h.rs_20d>0?"+":"")+fmt(h.rs_20d,1):"—"));
      r.appendChild(el("td","n",big(h.turnover)));r.appendChild(el("td","n",String(h.n)));var c7=el("td");c7.appendChild(chips(h.setups));r.appendChild(c7);
      var open=null;function tog(){if(open){open.remove();open=null;}else{open=detailCell(h,cols.length);r.after(open);}}
      r.addEventListener("click",tog);r.addEventListener("keydown",function(e){if(e.key==="Enter"||e.key===" "){e.preventDefault();tog();}});tb.appendChild(r);});
    if(!rows.length){var r=el("tr");var c=el("td","empty","沒有符合篩選條件的股票。");c.colSpan=cols.length;r.appendChild(c);tb.appendChild(r);}
    info.textContent="顯示 "+Math.min(limit,rows.length)+"／"+rows.length+" 隻"+(setupOnly?"（只顯示："+D.label[setupOnly]+"）":"");
    more.hidden=rows.length<=limit;}
  render(true);return box;}
})();
</script>
</body>
</html>
"""


def _bull_count(h):
    return len([s for s in h.get("setups", []) if s != "gap_down"])


def _orb_rows(doc, market):
    day = doc["as_of"][:10]
    out = []
    for h in doc.get("hits", []):
        hh, mm = h["bar_start"].split(":")
        local = datetime.datetime.strptime(day, "%Y-%m-%d").replace(hour=int(hh), minute=int(mm)) + \
            datetime.timedelta(minutes=scan.BAR_MIN)
        user = scan.user_time(local, market)
        r = dict(h)
        r["local_at"] = scan.hm(local)
        r["user_at"] = scan.hm(user) if user.date() == local.date() else "%d月%d日 %s" % (user.month, user.day,
                                                                                         scan.hm(user))
        out.append(r)
    return out


def _split(doc, mk):
    """把混合市場的日線結果按市場拆開。"""
    d = dict(doc)
    d["hits"] = [h for h in doc.get("hits", []) if h.get("market", scan.market_of(h["symbol"])) == mk]
    d["focus"] = [f for f in doc.get("focus", []) if f.get("market", scan.market_of(f["symbol"])) == mk]
    return d


def build(docs, orb_notes=None):
    markets = {}
    for doc in docs:
        mk_field = doc.get("market") or "us"
        mks = sorted({h.get("market", scan.market_of(h["symbol"])) for h in doc.get("hits", [])} |
                     {f.get("market") for f in doc.get("focus", []) if f.get("market")}) \
            if mk_field == "mixed" else [mk_field]
        for mk in mks:
            m = markets.setdefault(mk, {})
            if doc.get("mode") == "orb":
                m["orb"] = doc
            else:
                m["daily"] = _split(doc, mk) if mk_field == "mixed" else doc
    for doc in docs:
        for h in doc.get("hits", []) + doc.get("focus", []):
            if h.get("name"):
                h["name"] = scan.clean_name(h["name"])
    out = []
    for mk in MARKET_ORDER:
        if mk not in markets and mk not in (orb_notes or {}):
            continue
        m = markets.get(mk, {})
        daily, orb = m.get("daily"), m.get("orb")
        hits = (daily or {}).get("hits", [])
        counts = []
        for k, _ in scan.SETUPS:
            n = sum(1 for h in hits if k in h["setups"])
            if n:
                counts.append([k, n])
        multi = sorted([h for h in hits if _bull_count(h) >= 3],
                       key=lambda h: (-_bull_count(h), -(h.get("turnover") or 0)))
        as_of = None
        if daily:
            as_of = (daily.get("as_of_by_market") or {}).get(mk) or daily.get("as_of")
            as_of = as_of.replace(" close", " 收市") if as_of else None
        tz_note = "美東時間收市，約為新加坡／香港時間翌日 05:00（冬令）或 04:00（夏令）" if mk == "us" \
            else "香港時間 16:00 收市，新加坡時間相同"
        orb_out = None
        if orb:
            orb_out = dict(orb)
            orb_out["hits"] = _orb_rows(orb, mk)
            orb_out["as_of"] = scan.dual_clock(datetime.datetime.strptime(orb["as_of"][:16], "%Y-%m-%d %H:%M"), mk,
                                               with_date=True)
        out.append({"id": mk, "name": scan.MARKETS[mk]["name"], "daily": daily, "orb": orb_out,
                    "orb_note": (orb_notes or {}).get(mk), "focus": (daily or {}).get("focus", []),
                    "multi": multi, "counts": counts, "as_of": as_of, "tz_note": tz_note,
                    "floor": ((daily or {}).get("floors_text") or {}).get(mk),
                    "bench": scan.MARKETS[mk]["bench_name"]})
    now_user = datetime.datetime.utcnow() + datetime.timedelta(hours=scan.USER_OFFSET)
    title = "、".join(m["name"] for m in out) + "掃描結果" if out else "掃描結果"
    data = {"title": title, "generated": now_user.strftime("%Y-%m-%d %H:%M"), "markets": out,
            "label": scan.LABEL, "cat": scan.CATEGORY, "rules": RULES}
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    page = TEMPLATE.replace("__TITLE__", title).replace("__LOGO__", _logo_uri()).replace("__NOTICE__", NOTICE)
    page = page.replace("__DISCLAIMER__", "".join("<li>%s</li>" % d for d in DISCLAIMER))
    page = (page.replace("__CTA_TEXT__", CTA_TEXT).replace("__CTA_URL__", CTA_URL)
            .replace("__SITE_URL__", SITE_URL).replace("__SITE_LABEL__", SITE_LABEL))
    return page.replace("__DATA__", blob)


def main(argv=None):
    ap = argparse.ArgumentParser(description="hkiei-stock-scanner 互動 HTML 報告（投創教育 HKIEI）")
    ap.add_argument("files", nargs="+", help="scan.py 寫出的 JSON（daily／orb）")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--orb-note", action="append", default=[], help="市場=未執行 ORB 的原因，例如 us=美股尚未開市")
    a = ap.parse_args(argv)
    docs = []
    for f in a.files:
        with open(f, encoding="utf-8") as fh:
            docs.append(json.load(fh))
    notes = dict(x.split("=", 1) for x in a.orb_note if "=" in x)
    html = build(docs, notes)
    d = os.path.dirname(a.out)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        fh.write(html)
    print("已產生報告：%s" % a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
