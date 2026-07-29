# 00631L 均線策略回測系統

把一個金融策略，設計成**可維護、可擴充、可驗證**的回測系統。
資料取得 → 清洗還原 → 指標 → 訊號 → 回測 → 績效 → 視覺化，運算全程在 **Spark**，輸出 CSV / JSON / 互動儀表板。

- **標的**：00631L（元大台灣50正2）
- **策略**：每月定期買 1 張；當月收盤 ≥ 12 月移動平均 → **隔月開盤**買入，< 均線 → 隔月開盤全數出清
- **引擎**：Python + PySpark（原生運算式 + Window，無 UDF、無 Python 迴圈）

---

## 目錄

1. [快速開始](#快速開始)
2. [目錄結構](#目錄結構)
3. [為什麼分七層架構](#為什麼分七層架構)
4. [各檔案用途](#各檔案用途)
5. [操作 SOP](#操作-sop)
6. [指令速查](#指令速查)
7. [設計原則](#設計原則為何拆這麼多檔模組function)
8. [環境需求](#環境需求)

---

## 快速開始

```bash
cd cfd_test
export JAVA_HOME=/opt/homebrew/opt/openjdk@17     # 或見「環境需求」
pip install -r requirements.txt
./run.sh                                          # 跑一次完整回測 → output/
```

產出：`output/00631L_backtest.csv`、`output/performance.json`、`output/dashboard.html`（用瀏覽器開）。

---

## 目錄結構

```
cfd_test/
├── run.sh                         # ★ 一鍵入口：設 JAVA_HOME → python3 src/main.py
├── requirements.txt               # 相依套件
├── README.md                      # 本檔
│
├── config/                        # 設定（不改程式即可調整行為）
│   ├── settings.yaml              #   股號、均線窗格、資料源、路徑、績效參數
│   └── corporate_actions.csv      #   分割事件：symbol, ex_date, ratio（如 00631L,2026-03-15,22）
│
├── src/                           # ★ 七層架構程式碼
│   ├── config.py                  #   [基礎] 讀 settings.yaml → AppConfig
│   ├── spark_session.py           #   [基礎] 建 SparkSession（Arrow、log 層級）
│   ├── io_utils.py                #   [基礎] 原子寫入（暫存檔→os.replace，防壞檔/原子發布）
│   ├── timing.py                  #   [基礎] 各環節計時 Timer
│   │
│   ├── data/loader.py             #   [L1 DataLoader]  多來源取得原始月K（FinMind/CSV/TWSE/Parquet）
│   ├── processing/cleaner.py      #   [L2 DataCleaner] 型別整理 + 分割還原（原生運算式）
│   ├── processing/indicators.py   #   [L3 Indicator]   技術指標（12月均線，Window）
│   ├── strategy/base.py           #   [L4 Strategy]    策略抽象介面
│   ├── strategy/ma_threshold.py   #   [L4 Strategy]    均線門檻策略實作
│   ├── engine/signal_generator.py #   [L4 Signal]      訊號→隔月動作
│   ├── engine/backtester.py       #   [L5 Backtester]  向量化回測（分組累積和）
│   ├── analytics/performance.py   #   [L6 Performance] ROI/IRR/MDD/勝率/Sharpe + 每次賣出明細
│   ├── viz/dashboard.py           #   [L7 Visualizer]  自包含互動儀表板（inline SVG）
│   │
│   ├── pipeline.py                #   [編排] 串接 L1~L6、增量合併、各階段落地
│   └── main.py                    #   [編排] 入口：pipeline → 寫 CSV/JSON/儀表板 + 計時彙總
│
├── scripts/                       # 獨立小工具（不屬於管線）
│   ├── fetch_twse_monthly.py      #   TWSE 月K爬蟲 → parquet（--append 合併）
│   ├── test_raw_cache.py          #   raw_monthly.parquet 讀寫 + 增量爬蟲實測（--crawl）
│   └── demo_multi_stock.py        #   多檔平行示範（同一 Spark job 跑多檔 ETF）
│
├── data/                          # 資料快取（程式產生）
│   ├── 00631L_K.parquet           # ★ 輸入：本地月K原始資料（權威來源，data_source=local_parquet）
│   └── raw_monthly.parquet        #   原始月K快取（stage00，增量累積、原子寫入）
│
├── output/                        # 產出（每次執行覆寫，原子發布）
│   ├── 00631L_backtest.csv        #   最終 13 欄回測明細
│   ├── performance.json           #   績效指標 + 每次賣出明細
│   ├── dashboard.html             #   互動儀表板（瀏覽器開）
│   └── stages/                    #   各階段落地（供檢視正確性）
│       ├── 00_raw.{parquet,csv}         # 原始月K
│       ├── 01_adjusted.{parquet,csv}    # +還原因子、還原價
│       ├── 02_indicator_signal.{...}    # +均線、訊號、動作
│       └── 03_backtest.{parquet,csv}    # +持倉、成本、損益、累積損益
│
├── tests/                         # pytest（10 個測試）
│   ├── conftest.py                #   共用 Spark session fixture（依賴注入）
│   ├── test_signal_lookahead.py   #   ★避免 look-ahead（最重）
│   ├── test_cleaner_split.py      #   分割還原正確性
│   ├── test_backtester.py         #   向量化==參考、分割前買22/後買1
│   ├── test_performance.py        #   IRR / 最大回撤數學
│   └── test_io_atomic.py          #   原子寫入安全性
│
└── docs/                          # 說明文檔
    ├── 流程說明文檔.md            #   架構/流程/資料結構/效能
    ├── 設計說明_面試版.md         #   「為什麼這樣設計」的設計理由
    └── 執行時序說明.md            #   從 run.sh 起的時序性說明
```

> 根目錄的 `.numbers` / `.xlsx` 是使用者的原始/對照檔，非程式相依。

---

## 為什麼分七層架構

回測系統若全寫在一支 `main.py`，換個指標或多加一檔股票就得整段重改，也難測試。
本專案依「**單一職責 + 以介面解耦**」拆成七層，每層可獨立理解、替換、測試：

```
L1 DataLoader → L2 DataCleaner → L3 Indicator → L4 Strategy/Signal
            → L5 Backtester → L6 Performance → L7 Visualizer
```

| 層 | 為什麼獨立成一層（它是一個會**單獨變動**的關注點） |
|----|--------------------------------------------------|
| **L1 DataLoader** | 資料**來源**會換（CSV↔FinMind↔TWSE）；抽象成介面 → 換來源不動下游 |
| **L2 DataCleaner** | 清洗/**分割還原**規則會變（新分割只加一列 CSV） |
| **L3 IndicatorEngine** | **指標**會加（MA→RSI/MACD）；註冊表 → 加指標只加一個函式 |
| **L4 Strategy / Signal** | **策略**會換；且 look-ahead 防護必須集中一處才守得住（配分最重 25%） |
| **L5 Backtester** | 部位/損益邏輯與策略**解耦**——Backtester 只認「訊號」，不認「均線」，換策略不動它 |
| **L6 Performance** | **績效指標**會增（ROI/IRR/MDD/Sharpe…） |
| **L7 Visualizer** | **呈現方式**會變（圖表增減） |

**判斷邊界切對的標準**：能不能不看內部就說出「它做什麼、怎麼用、依賴什麼」；改內部會不會弄壞使用者。七層都通過。

**這帶來的好處**：
- **可擴充**：換策略/指標/資料源，只實作對應的一個抽象，其餘層完全不動（對修改封閉、對擴充開放）。
- **可測試**：每層可單獨測；最重的 look-ahead 由專屬測試釘死。
- **可擴大**：全程 `partitionBy(symbol)`，1 檔 → 多檔只是資料變多，程式不變（見 `scripts/demo_multi_stock.py`）。

---

## 各檔案用途

### 基礎設施（跨層共用）

| 檔案 | 用途 | 關鍵 |
|------|------|------|
| `src/config.py` | 讀 `settings.yaml` 成結構化 `AppConfig` | `load_config()`、`cfg.symbol/ma_window/path()` |
| `src/spark_session.py` | 建 SparkSession | `get_spark()`（Arrow、log 降噪） |
| `src/io_utils.py` | **原子寫入**：暫存檔→`os.replace` | `write_parquet_atomic/csv_atomic/text_atomic` |
| `src/timing.py` | 各環節計時、印彙總 | `Timer.phase()`、`summary()` |

### 七層

| 檔案 | 層 | 做什麼 | 關鍵函式/類別 |
|------|----|--------|--------------|
| `src/data/loader.py` | L1 | 多來源取得統一 schema 月K；TWSE 支援**增量**（只抓缺月） | `DataLoader`(ABC)、`FinMind/LocalParquet/LocalCsv/Twse Loader`、`get_loader()` |
| `src/processing/cleaner.py` | L2 | 分割還原（`factor` 原生運算式，依交易日判定） | `DataCleaner.transform()`、`_factor_expr()` |
| `src/processing/indicators.py` | L3 | 12 月移動平均（Window）；指標可註冊 | `IndicatorEngine.transform()`、`@register` |
| `src/strategy/base.py` | L4 | 策略抽象介面 | `Strategy.generate_signal()` |
| `src/strategy/ma_threshold.py` | L4 | 收盤≥均線→訊號 | `MAThresholdStrategy`、`get_strategy()` |
| `src/engine/signal_generator.py` | L4 | **`action=lag(signal)`：當月訊號→隔月成交**（防 look-ahead） | `SignalGenerator.transform()` |
| `src/engine/backtester.py` | L5 | 向量化回測：分組累積和→持倉/成本/損益/現金流 | `Backtester.transform()` |
| `src/analytics/performance.py` | L6 | 績效指標 + 每次賣出明細（真實基準） | `PerformanceAnalyzer.analyze()`、`irr_monthly()` |
| `src/viz/dashboard.py` | L7 | 自包含互動儀表板 | `build_dashboard()` |

### 編排

| 檔案 | 用途 |
|------|------|
| `src/pipeline.py` | `Pipeline.run()`：①增量取得→②Spark→③~⑤轉換→⑥落地→⑦績效；SparkSession 可注入（測試） |
| `src/main.py` | 入口：跑 pipeline、格式化寫 CSV、寫 JSON、產儀表板、印計時與摘要 |

### 獨立工具（scripts/）

| 檔案 | 用途 |
|------|------|
| `fetch_twse_monthly.py` | TWSE 月K爬蟲，存 parquet（`--stock/--start/--end/--append`） |
| `test_raw_cache.py` | 實測 `raw_monthly.parquet`：`--show/--delete/--crawl`（增量爬蟲驗證） |
| `view_parquet.py` | 快速看 parquet：表格 / `--info` / `--head` / `--csv` |
| `demo_multi_stock.py` | 多檔 ETF 在同一 Spark job 平行回測（示範擴充性） |

---

## 操作 SOP

### 一、首次設定
```bash
brew install openjdk@17                 # 安裝 Java（Spark 需要）
cd cfd_test
pip install -r requirements.txt         # pyspark, pandas, requests, pyyaml, pyarrow...
```

### 二、跑一次回測（最常用）
```bash
./run.sh                    # 完整輸出 + 計時 log
./run.sh 2>/dev/null        # 只看乾淨的計時 log（濾掉 Spark 啟動訊息）
```

### 三、看結果
```bash
open output/dashboard.html                          # 互動儀表板
python3 scripts/view_parquet.py output/stages/03_backtest.parquet        # 看某階段
python3 scripts/view_parquet.py output/stages/01_adjusted.parquet --info # 看 schema
```

### 四、切換資料源 / 增量爬蟲
```bash
# 編輯 config/settings.yaml： data_source: twse   （預設 local_csv）
./run.sh                    # 第①步會增量抓取：「跳過已快取 N 個月，僅抓 M 個月」

# 或用工具實測增量爬蟲：
python3 scripts/test_raw_cache.py --show
python3 scripts/test_raw_cache.py --delete 2025-06     # 刪一個月
python3 scripts/test_raw_cache.py --crawl              # 只補回那一個月
```

### 五、跑測試
```bash
python3 -m pytest -q        # 10 個測試
```

### 六、多檔平行示範
```bash
python3 scripts/demo_multi_stock.py    # 3 檔 ETF 於單一 Spark job
```

### 七、每月自動排程（macOS launchd / cron）
```cron
0 9 1 * * /path/to/cfd_test/run.sh >> /tmp/cfd_backtest.log 2>&1   # 每月1號09:00
```

---

## 指令速查

| 目的 | 指令 |
|------|------|
| 跑回測 | `./run.sh` |
| 看儀表板 | `open output/dashboard.html` |
| 看 parquet | `python3 scripts/view_parquet.py <path>` |
| parquet 轉 csv | `python3 scripts/view_parquet.py <path> --csv out.csv` |
| 增量爬蟲實測 | `python3 scripts/test_raw_cache.py --delete-june --crawl` |
| 抓 TWSE 存檔 | `python3 scripts/fetch_twse_monthly.py --stock 00631L --append` |
| 測試 | `python3 -m pytest -q` |
| 多檔示範 | `python3 scripts/demo_multi_stock.py` |

---

## 設計原則（為何拆這麼多檔/模組/function）

1. **單一職責**：一個檔/類只做一件事——好懂、好測、改一處不牽動全局。
2. **以介面解耦**：`DataLoader`/`Strategy`/`IndicatorEngine` 都是抽象；換實作不動使用者（OCP）。
3. **關注點分離**：每一層對應一個「會單獨變動」的關注點（來源/清洗/指標/策略/部位/績效/呈現）。變動點不同 → 該分開。
4. **正確性集中**：最致命的 look-ahead 濃縮成 `SignalGenerator` 一行，並有專屬測試守住。
5. **可測試性**：`Pipeline` 支援注入 SparkSession，測試共用同一 session；向量化回測與獨立 Python 迴圈交叉驗證。
6. **生產健全**：增量更新（只抓缺月）、安全覆跑（決定性重算，兩次結果一致）、原子發布（暫存檔→`os.replace`，中斷不壞檔）。
7. **誠實的效能取捨**：此規模純 pandas 其實比 Spark 快；用 Spark 是為企業慣例與多檔擴充。詳見 `docs/流程說明文檔.md` §8。

---

## 環境需求

| 需求 | 版本 | 安裝 |
|------|------|------|
| Python | 3.10+ | 系統既有 |
| Java（Spark 依賴 JVM） | OpenJDK 17 | `brew install openjdk@17` |
| PySpark | 4.2 | `pip install -r requirements.txt` |
| pandas / numpy / pyarrow / pyyaml / requests | — | 同上 |
| pytest | — | 測試 |

`run.sh` 會自動設定 `JAVA_HOME=/opt/homebrew/opt/openjdk@17`。

---

## 延伸閱讀

- `docs/流程說明文檔.md` — 架構、資料結構、效能分析
- `docs/設計說明_面試版.md` — 每個設計決策的「為什麼」
- `docs/執行時序說明.md` — 從 run.sh 起的逐步時序
