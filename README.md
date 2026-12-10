
<p align="center">
  <a href="https://hkiei.com"><img src="skills/hkiei-stock-scanner/assets/logo-hkiei.png" width="280" alt="投創教育 HKIEI"></a>
</p>

<h1 align="center">hkiei-stock-scanner 股票形態掃描 Skill</h1>

<p align="center">
  一句話叫 AI 助手掃描美股及港股，按 12 條技術規則找出值得留意的圖表，輸出一份互動報告。<br>
  支援 Claude Code、OpenAI Codex、Google Antigravity、Gemini CLI。<br>
  由 <a href="https://hkiei.com">投創教育 HKIEI</a> 免費提供。
</p>

<p align="center">
  <a href="https://signup.hkiei.com/ringo_webinar_tradernews_aiskill"><b>報名炒房交易員訓練導師Ringo的【環球市場短炒策略線上教學】</b></a>
  ｜ 投創教育官網：<a href="https://hkiei.com">hkiei.com</a>
</p>

---

## 目錄

1. [這個 Skill 做甚麼](#這個-skill-做甚麼)
2. [報告示意](#報告示意)
3. [支援的 AI 工具及裝置](#支援的-ai-工具及裝置)
4. [安裝前準備](#安裝前準備)
5. [安裝方法](#安裝方法)
6. [使用方法](#使用方法)
7. [判定規則](#判定規則)
8. [修改自用](#修改自用)
9. [常見問題](#常見問題)
10. [授權](#授權)
11. [免責聲明](#免責聲明)

---

## 這個 Skill 做甚麼

`hkiei-stock-scanner` 是一個採用通用 SKILL.md 格式的 AI Skill。安裝後，你只要用中文或英文問 AI 助手
「美股今天有甚麼形態」「幫我掃描港股」，它就會：

1. **選定範圍**：預設按平均成交額，掃描最活躍的**美股 2,500 隻**及**港股 1,000 隻**（可改為全市場）。
   股票名單來自 Nasdaq Trader 代號檔及港交所證券名單，每星期自動更新。
2. **讀取股價**：從 Yahoo Finance 讀取約 3 個月的日線；成交額最高的 300 隻另外讀取完整日線圖
   （開市價、最高價、最低價、收市價、成交量）。
3. **套用 12 條規則**：突破、趨勢、量價、反彈、警示五類機械規則（見[判定規則](#判定規則)），
   符合任何一條就列出。
4. **盤中突破**：市場開市 20 分鐘後，加做「開市區間突破」掃描（5 分鐘圖）。
5. **輸出互動報告**：單一 HTML 檔案，分市場分頁，可搜尋、篩選、排序、展開走勢圖，
   電腦及手機都能閱讀，不需網絡亦可開啟。

**沒有指明股票時**，報告頂部固定列出重點關注名單：

| 市場 | 重點關注 |
| --- | --- |
| 港股 | 恒生指數、阿里巴巴、騰訊控股、小米集團、美團、京東集團 |
| 美股 | 標普 500、道瓊斯、納斯達克綜合指數，以及 Mag 7（蘋果、微軟、Alphabet、亞馬遜、Meta、輝達、Tesla） |

**其他特點**

- 港股代號寫 `700`、`00700`、`0700.HK` 都可以；支援恒指、美股指數。
- 內置美國及香港 2026、2027 年交易日曆，處理港股午休及半日市、美國夏令時間。
- 時間同時顯示市場時間及新加坡／香港時間。
- 掃描失敗會清楚標示「掃描失敗，不代表沒有訊號」，並保留上一次的觀察名單。
- 只用 Python 標準庫，不需 API key，亦不需安裝任何套件。

---

## 報告示意

| 美股分頁：重點關注及多重規則 | 判定方法分頁 |
| --- | --- |
| <img src="docs/images/report-overview.png" width="420" alt="美股分頁"> | <img src="docs/images/report-rules.png" width="420" alt="判定方法"> |

報告頂部附簡短聲明；底部附課程報名、投創教育官網連結及完整的重要聲明：

<img src="docs/images/report-cta.png" width="640" alt="報告底部">

---

## 支援的 AI 工具及裝置

這個 Skill 需要 AI 助手在**你自己的電腦**上執行 Python 程式，並連接 Yahoo Finance、Nasdaq Trader 及港交所網站。

### AI 工具

| AI 工具 | 是否支援 | 測試結果（2026 年 12 月） |
| --- | --- | --- |
| **Claude Code**（終端機、桌面 App、VS Code／JetBrains 擴充） | ✅ 支援 | 已完整實測：掃描美股及港股、產生報告 |
| **OpenAI Codex**（CLI、IDE 擴充、Codex App） | ✅ 支援 | 採用相同格式的姊妹 skill 已實測；**須開啟網絡權限**（見安裝方法） |
| **Google Antigravity**（App 及 `agy` CLI） | ✅ 支援 | 採用相同格式的姊妹 skill 已實測 |
| **Gemini CLI** | ✅ 支援 | 採用相同格式的姊妹 skill 已實測安裝及識別 |
| **Meta Muse Code** | ⚠️ 未測試 | 據報支援 SKILL.md 格式，可試用 `.agents/skills/` 資料夾 |
| ChatGPT、Claude.ai、Gemini 等聊天 App（上載 skill） | ❌ 不支援 | 聊天 App 的程式沙盒限制對外連線，無法讀取股價 |
| Claude Code 網頁版、Codex 雲端任務 | ⚠️ 未測試 | 雲端環境的網絡限制可能令部分數據無法讀取 |

「姊妹 skill」指同樣由投創教育發布、採用相同結構的
[hkiei-stock-news-monitor](https://github.com/hkiei/hkiei-stock-news-monitor)。本 skill 在 Codex、Antigravity、
Gemini CLI 未個別實測，如遇問題歡迎回報。

### 電腦及手機

| 裝置 | 是否支援 | 說明 |
| --- | --- | --- |
| macOS | ✅ 支援 | 已實測（Python 3.9） |
| Windows 10／11 | ✅ 支援 | 只用 Python 標準庫，時區自行計算，不依賴系統設定；尚未在 Windows 實機測試 |
| Linux | ✅ 支援 | 尚未實機測試 |
| iPhone／iPad／Android | ❌ 不能執行 | 不過產生出來的 HTML 報告可以傳到手機閱讀 |

---

## 安裝前準備

1. **一個支援的 AI 工具**（見上表），並已登入。
2. **Python 3.9 或以上**：
   - macOS：在終端機輸入 `python3 --version` 檢查；如沒有，可從 [python.org](https://www.python.org/downloads/) 下載。
   - Windows：從 [python.org](https://www.python.org/downloads/) 下載安裝，安裝時剔選
     **Add python.exe to PATH**。之後在 PowerShell 輸入 `python --version` 檢查。
   - Linux：大部分發行版已內置，輸入 `python3 --version` 檢查。
3. **網絡連線**：執行時需要連接 Yahoo Finance、nasdaqtrader.com 及 hkex.com.hk。
4. 不需要任何 API key，亦不需要另外安裝 Python 套件。

---

## 安裝方法

先下載本倉庫（除 Claude Code 外掛市集及 Gemini CLI 外，其他方法都需要）：

- 在 GitHub 頁面按綠色的 **Code → Download ZIP** 並解壓；或
- 使用 git：`git clone https://github.com/hkiei/hkiei-stock-scanner.git`

Skill 本體是倉庫內的 `skills/hkiei-stock-scanner` 資料夾。各 AI 工具只需要把這個資料夾放到它讀取 skills 的位置。
以下 macOS／Linux 指令在終端機執行；Windows 指令在 PowerShell 執行。

### Claude Code

**方法一：外掛市集（推薦）**。在 Claude Code 對話框逐行輸入：

```
/plugin marketplace add hkiei/hkiei-stock-scanner
/plugin install hkiei-stock-scanner@hkiei-stock-scanner
```

**方法二：手動複製**

```bash
# macOS／Linux
mkdir -p ~/.claude/skills
cp -R hkiei-stock-scanner/skills/hkiei-stock-scanner ~/.claude/skills/
```

```powershell
# Windows
New-Item -ItemType Directory -Force "$env:USERPROFILE\.claude\skills" | Out-Null
Copy-Item -Recurse hkiei-stock-scanner\skills\hkiei-stock-scanner "$env:USERPROFILE\.claude\skills\hkiei-stock-scanner"
```

完成後重新啟動 Claude Code。

### OpenAI Codex

```bash
# macOS／Linux
mkdir -p ~/.codex/skills
cp -R hkiei-stock-scanner/skills/hkiei-stock-scanner ~/.codex/skills/
```

```powershell
# Windows
New-Item -ItemType Directory -Force "$env:USERPROFILE\.codex\skills" | Out-Null
Copy-Item -Recurse hkiei-stock-scanner\skills\hkiei-stock-scanner "$env:USERPROFILE\.codex\skills\hkiei-stock-scanner"
```

**必須開啟網絡權限**：Codex 預設禁止程式連接網絡，skill 會讀取不到股價。在 `~/.codex/config.toml`
（Windows：`%USERPROFILE%\.codex\config.toml`）加入：

```toml
[sandbox_workspace_write]
network_access = true
```

或在 Codex 要求批准網絡存取時選擇允許。完成後重新啟動 Codex。

### Google Antigravity

複製到 Antigravity 的全域 skills 資料夾：

```bash
# macOS／Linux
mkdir -p ~/.gemini/config/skills
cp -R hkiei-stock-scanner/skills/hkiei-stock-scanner ~/.gemini/config/skills/
```

```powershell
# Windows
New-Item -ItemType Directory -Force "$env:USERPROFILE\.gemini\config\skills" | Out-Null
Copy-Item -Recurse hkiei-stock-scanner\skills\hkiei-stock-scanner "$env:USERPROFILE\.gemini\config\skills\hkiei-stock-scanner"
```

> Antigravity 不同版本的全域資料夾位置可能不同，請以 [官方文件](https://antigravity.google/docs/skills) 為準。
> 只想在某個專案使用，可改為複製到該專案的 `.agents/skills/hkiei-stock-scanner`。

### Gemini CLI

一行指令直接從 GitHub 安裝：

```bash
gemini skills install https://github.com/hkiei/hkiei-stock-scanner.git --path skills/hkiei-stock-scanner
```

如出現 `Failed to clone Git repository` 錯誤（部分 Gemini CLI 版本的已知問題），改為先下載再從本機安裝：

```bash
git clone https://github.com/hkiei/hkiei-stock-scanner.git
gemini skills install ./hkiei-stock-scanner/skills/hkiei-stock-scanner --consent
```

安裝後輸入 `gemini skills list`，應見到 `hkiei-stock-scanner [Enabled]`。

### 只在某一個專案使用（各工具通用）

把 `skills/hkiei-stock-scanner` 資料夾複製到專案內的 `.agents/skills/hkiei-stock-scanner`。Codex、Antigravity、
Gemini CLI 及 Muse Code 都會讀取這個位置；Claude Code 則使用 `.claude/skills/`。

### 確認安裝成功

問你的 AI 助手：「你有甚麼 skills？」回覆中應見到 `hkiei-stock-scanner`。

也可以執行內置測試（以 Claude Code 手動安裝的位置為例）：

```bash
cd ~/.claude/skills/hkiei-stock-scanner/tests
python3 -m unittest test_scanner test_scanner_v21 test_report_auto
```

最後一行顯示 `OK` 即表示正常（Windows 把 `python3` 改為 `python`）。

### 更新及移除

- **更新**：Claude Code 外掛市集輸入 `/plugin marketplace update hkiei-stock-scanner`；Gemini CLI 先移除再重新安裝；
  其他方法重新下載並覆蓋資料夾。
- **移除**：Claude Code 外掛市集輸入 `/plugin uninstall hkiei-stock-scanner@hkiei-stock-scanner`；Gemini CLI 輸入
  `gemini skills uninstall hkiei-stock-scanner`；其他方法直接刪除該資料夾。

---

## 使用方法

安裝後，直接用自然語言問你的 AI 助手即可，不需記任何指令。例如：

| 你可以這樣問 | AI 助手會做甚麼 |
| --- | --- |
| 「今天股市有甚麼形態？」 | 掃描美股 2,500 隻及港股 1,000 隻，產生報告 |
| 「美股有甚麼機會？」 | 只掃描美股 |
| 「港股有甚麼突破？」 | 只掃描港股；如港股交易中，加做開市區間突破 |
| 「看看 TSLA、NVDA 和騰訊」 | 只檢查這三隻股票 |
| 「美股開市後有甚麼突破？」 | 美東 09:50（新加坡時間約 22:50）後掃描開市區間突破 |
| 「掃描全部美股」 | 不限頭 2,500 隻，掃描約 5,900 隻 |

**所需時間**（2026 年 12 月在 macOS 實測，港美股一併掃描）：

| 情況 | 時間 |
| --- | --- |
| 平日 | 約 3 分 30 秒 |
| 每星期重新排名的一次 | 約 6 分 20 秒（排名時讀到的數據直接用於掃描） |
| 美股交易中加做開市區間突破（2,500 隻） | 再多約 3 分鐘 |

完成後，報告會在瀏覽器開啟，檔案存於你當前工作資料夾的 `hkiei-stock-scanner-reports/` 內；
數據檔存於 `trader/`。

### 報告怎樣看

- **頂部**：報告產生時間、掃描狀態（完整／部分完成／失敗）、數字摘要、掃描範圍及數據時間。
- **重點關注**：預設名單內的指數及大型股，附約 60 日走勢、20 天平均線（青色虛線）及 20 日最高價（橙色點線）。
- **同時符合多條規則**：同時符合 3 條或以上看好方向規則的股票。
- **各規則符合數目**：點擊任何一條，下方列表只顯示符合該規則的股票。
- **完整列表**：可搜尋代號或名稱、按類別篩選、點擊欄位標題排序；點擊一行可展開走勢圖及詳細數據
  （RSI、ATR、相對大市、成交量倍數等）。
- **判定方法**分頁：所有規則的定義及限制。
- **頁底**：課程報名、投創教育官網、重要聲明。

---

## 判定規則

先剔除流動性不足的股票（美股：股價 US$5 或以上、成交量 100 萬股或以上；港股：股價 HK$1 或以上、
成交額 HK$2,000 萬或以上），再逐隻檢查以下規則：

| 類別 | 規則 | 條件 |
| --- | --- | --- |
| 突破 | 收市價創 20 日新高 | 最新收市價高於之前 20 個交易日的每一個收市價 |
| 突破 | 收市升穿 20 日最高價 | 最新收市價高於之前 20 個交易日的最高價 |
| 突破 | 開市區間突破（盤中） | 首 15 分鐘最高價為區間頂；之後 5 分鐘圖上首次出現收市價高於區間頂 |
| 趨勢 | 牛旗整固 | 最後 5 日之前的 10 日累升逾 10%，最後 5 個收市價波幅少於 5% |
| 趨勢 | 重上 20 天平均線 | 前一日收市價低於 20 天平均線，最新收市價高於 |
| 趨勢 | 20 日跑贏大市 | 20 日回報比基準（美股 SPY、港股恒指）高 10 個百分點或以上 |
| 量價 | 放量上升 | 成交量達之前 20 日平均的 2 倍或以上，而且收市價上升 |
| 量價 | 裂口高開 | 開市價比前一日收市價高 3% 或以上 |
| 量價 | 7 日最窄波幅（NR7） | 最新一日的高低波幅是 7 日內最窄 |
| 反彈 | 超賣 | 14 日 RSI 低於 30 |
| 反彈 | 超賣後回升 | 前一日 RSI 低於 30，最新收市價上升 |
| 警示 | 裂口低開 | 開市價比前一日收市價低 3% 或以上（風險提示） |

這些都是一般技術分析的機械條件，門檻為預設值，未經回測驗證。「符合規則」不代表股價會上升。

---

## 修改自用

歡迎按個人需要修改（只限非商業用途，見[授權](#授權)）。主要檔案：

| 檔案 | 內容 | 常見修改 |
| --- | --- | --- |
| `skills/hkiei-stock-scanner/SKILL.md` | AI 助手的工作指引：何時使用、步驟、回覆要求 | 改回覆風格、預設做法 |
| `skills/hkiei-stock-scanner/scan.py` | 讀取數據、套用規則 | `find_setups`、`find_setups_ohlcv` 改規則及門檻；`DEFAULT_FOCUS` 改重點關注名單；`DEFAULT_FLOORS` 改流動性門檻；`--top-us`／`--top-hk` 預設值 |
| `skills/hkiei-stock-scanner/report.py` | HTML 報告版面 | 改顏色、版面 |
| `skills/hkiei-stock-scanner/tests/` | 自動測試 | 修改後執行測試，確保沒有改壞 |

修改後請執行測試：`cd skills/hkiei-stock-scanner/tests && python3 -m unittest test_scanner test_scanner_v21 test_report_auto`

報告內的聲明、課程連結及官網連結不可刪除（見[授權](#授權)及 `NOTICE`）。

---

## 常見問題

**問：Windows 顯示找不到 `python3`？**
答：Windows 一般用 `python` 或 `py -3`。AI 助手會自動改用可用的指令；手動執行時請自行替換。

**問：報告顯示「部分完成」？**
答：少數股票在 Yahoo 沒有數據（例如剛除牌或代號更改），屬正常情況；報告會列出主要原因。
如大量失敗，多數是網絡問題或 Yahoo 暫時限制請求次數，稍後再試即可。

**問：報告顯示「掃描失敗」？**
答：表示完全讀取不到數據（例如沒有網絡，或 Codex 未開啟網絡權限），**不代表市場沒有訊號**。
上一次的觀察名單會保留不變。

**問：為甚麼只掃描 2,500 隻美股及 1,000 隻港股？**
答：成交疏落的細價股容易出現假訊號，而且掃描全市場較慢。按平均成交額只掃描最活躍的股票，
時間約減半。如想掃描全市場，可以說「掃描全部美股」，或執行 `auto --top-us 0 --top-hk 0`。

**問：股價是即時的嗎？**
答：不是。數據來自 Yahoo Finance 的免費公開接口，有延遲，只供參考。

**問：可以掃描日本、台灣或新加坡股票嗎？**
答：暫時只支援美股及港股，因為需要對應的交易日曆及股票名單。

**問：如何更新到最新版本？**
答：Claude Code 外掛市集安裝的用戶輸入 `/plugin marketplace update hkiei-stock-scanner`；Gemini CLI 用戶重新執行安裝指令；
其他用戶重新下載並覆蓋資料夾。

---

## 授權

本 Skill 以 **[PolyForm Noncommercial License 1.0.0](LICENSE)** 授權，版權屬投創教育 HKIEI：

- ✅ 可以免費下載、使用
- ✅ 可以修改，供個人或非商業用途使用
- ✅ 可以分享原版或修改版，但須附上本授權及版權聲明
- ❌ **不可作任何商業用途**（例如出售、收費服務、用於商業產品或公司營運）

如需商業授權，請透過 [hkiei.com](https://hkiei.com) 聯絡投創教育。

投創教育標誌不屬軟件授權範圍。部分程式源自 MIT 授權的
[day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill)（Jake Schincariol），原授權聲明見 [NOTICE](NOTICE)。

---

## 免責聲明

1. **本 Skill 產生的內容由人工智能（AI）自動生成，未經人手審核，並不代表投創教育及相關人士的立場。**
2. 本 Skill 及其產生的報告只供教育及資訊參考用途，**不構成任何投資建議、財務建議、推薦或意見**。
3. 本 Skill 及其報告的內容**並非任何證券、期貨或其他金融產品的買賣要約、要約邀請或招攬（並非投資邀約）**，
   亦不應被視為作出任何投資決定的依據。
4. 「符合規則」只表示圖表符合一般技術分析的機械條件，**不代表股價會上升，亦不代表任何勝率或回報**。
5. 內容沒有考慮任何人的投資目標、財務狀況或特定需要。使用者應自行獨立判斷，如有需要，請諮詢持牌專業顧問。
6. 股價及成交資料來自 Yahoo Finance 等第三方免費來源，可能有延遲、缺漏或錯誤，並非即時報價。
   投創教育不保證內容準確、完整或及時。
7. **投資涉及風險，證券價格可升可跌，甚至變成毫無價值。**過往表現不代表將來表現。
8. 投創教育及其相關人士對任何人因使用本 Skill、其報告或依賴其內容而引致的任何直接或間接損失，**概不負責**。
9. 課程資料屬教育推廣，並非投資建議。

每份報告頂部都有簡短聲明，頁底附上述完整聲明；AI 助手在對話中報告結果時，亦會按 SKILL.md 的要求附上聲明，
並且不會提供任何買賣建議。

---

<p align="center">
  <a href="https://signup.hkiei.com/ringo_webinar_tradernews_aiskill"><b>報名炒房交易員訓練導師Ringo的【環球市場短炒策略線上教學】</b></a><br>
  投創教育官網：<a href="https://hkiei.com">hkiei.com</a>
</p>
