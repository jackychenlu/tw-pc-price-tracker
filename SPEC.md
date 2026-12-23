# SPEC — tw-pc-price-tracker 實作規格

本文件是給實作者（本地 Claude 或人類貢獻者）的完整規格。目標：照本文件即可分階段實作出 MVP → v1，不需再猜需求。與 README.md 衝突時，以本文件為準，並同步修正 README。


## 實作時的修正

和下面原規格不同的地方，以這一節為準。

**不自動抓取任何網站**

第 6.4 節的查證結果是兩家都不能啟用（依據見 [docs/sources.md](docs/sources.md)），所以：

- 沒有抓取層（第 5 節）、沒有 `check` 指令，也沒有 `request_interval_seconds`、`max_requests_per_source`、`sources` 這些設定。程式唯一會連的是使用者自己設定的 webhook。
- 新增 `import-page`：使用者自己用瀏覽器另存原價屋的估價頁，程式在本機讀取檔案、比對品名。
- 新增 `links`：列出兩家的網頁，由使用者自己開。
- 找到允許自動存取的來源時，再依第 5 節實作抓取層。

**比對**

- 估價頁依分類比對：類別是 `gpu` 只看顯示卡區，不會挑到筆電。
- 數字要完整才算符合（`32G` 不符合 `132G`），空格、全形和 `GB`／`G` 的差異都忽略。
- 固定排除的字另外加上展示品、二手、整新、拆封、加購、搭購、套裝、限搭機。

**價格**

- 目前價格是「各來源最新一筆」中最低的；有近期價格時，過期的不參與比較。某來源最新是缺貨或找不到，它的舊價就不再採用。
- 組合中的多選一，近期價格優先於過期的低價。

**通知**

- 降價和補貨的比較基準只用這次匯入之前的資料；補登的舊價格不觸發通知。
- 整機達標要求每個價格都沒過期。
- webhook 不跟隨轉址。用 `http://` 送到其他電腦時，在 stderr 警告但仍然送出，因為家用網路裡的接收端常常沒有 https。

**其他**

- 相依只剩 PyYAML；HTML 解析和 webhook 用標準函式庫。
- `add-price` 和 `import-csv` 需要設定檔，用來檢查項目是否存在並判斷規則。CSV 檔案是位置參數。
- 同一來源、同一時間的同一項目只記一次，重複匯入不會增加。
- 時間不能在未來。
- 測試用的估價頁是手寫的合成頁面，不放真實頁面。

## 0. 原則（不可違反）

1. 只讀公開價格：不登入、不下單、不繞過登入牆/驗證碼/存取控制、不偽裝 User-Agent、不換 IP 繞道。
2. 低頻：預設每來源請求間隔 ≥ 2 秒（設定只能調高）、單次執行每來源請求上限（預設 30）、同一來源不平行請求。建議排程每天 1–2 次，文件須明示。
3. 尊重來源條款：adapter 啟用前必須查證該站 robots.txt 與服務條款（見第 6.4 節查證清單）；查證未通過的來源，adapter 預設停用，只能產生人工查詢連結（若連連結形式都未查證，則連連結都不產生）。
4. 測試不打真站：所有解析測試用本機 fixture；CI 必須能完全離線通過。任何測試若需連網，標記為手動執行且預設 skip。
5. 不編造價格：查無、缺貨、解析失敗一律記錄為對應狀態，絕不用 0、舊價或推估值冒充新觀測值。報表必須能分辨「最新價」與「過期價」（stale）。
6. 本機優先、零帳號：資料只存本機 SQLite；不收集遙測；webhook 是使用者自己設定的目的地，工具不內建任何第三方 endpoint。
7. 密鑰不進設定檔：webhook URL/密鑰只讀環境變數；範例與文件不得出現真實 token。

## 1. 技術棧建議

| 項目 | 建議 | 理由 / 備註 |
|---|---|---|
| 語言 | Python 3.11+ | 標準函式庫即有 sqlite3、argparse、dataclasses；跨平台好裝。 |
| HTTP | httpx | timeout、redirect 控制清楚；只用同步 API（低頻不需要 async）。 |
| HTML 解析 | beautifulsoup4 + 標準 html.parser | 不強制 lxml，降低安裝門檻；解析器可抽換。 |
| 設定格式 | YAML（PyYAML，用 safe_load） | 人好讀寫、可加註解；範例見 examples/watchlist.example.yaml。 |
| 資料庫 | SQLite（標準函式庫 sqlite3） | 單檔、零設定、使用者可自行備份/查詢。 |
| CLI | 標準 argparse（子指令） | 避免額外相依；指令清單見第 7 節。 |
| 測試 | pytest | fixture 測試 + tmp SQLite 整合測試；不引入需連網的測試外掛。 |
| 打包 | pyproject.toml（PEP 621），console script tw-pc-price | 開發期 pip install -e .；v1 再上 PyPI。 |
| Lint/格式 | ruff（check + format） | 設定寫進 pyproject.toml，CI 跑同一套。 |

相依上限：runtime 相依只允許 httpx、beautifulsoup4、PyYAML 三個；新增相依須在 PR 說明理由。Python 版本下限 3.11，CI 矩陣至少 3.11 / 3.12。

## 2. 目錄結構（實作後）

```text
tw-pc-price-tracker/
├── README.md
├── SPEC.md
├── LICENSE
├── pyproject.toml
├── .gitignore
├── examples/
│   └── watchlist.example.yaml
├── src/
│   └── tw_pc_price_tracker/
│       ├── __init__.py          # __version__
│       ├── cli.py               # argparse 子指令、exit code 對應
│       ├── config.py            # YAML 載入、驗證、dataclass 轉換
│       ├── models.py            # WatchItem / Build / Observation / AlertEvent 等
│       ├── storage.py           # SQLite schema、migration、查詢
│       ├── fetcher.py           # HTTP 低頻抓取、robots 檢查、退避
│       ├── pricing.py           # 價格文字解析、整機總價估算
│       ├── rules.py             # 達標/跌幅/補貨判斷、冷卻期
│       ├── report.py            # table / markdown / csv / json 輸出
│       ├── sources/
│       │   ├── __init__.py      # adapter 註冊表
│       │   ├── base.py          # SourceAdapter 介面、SourceResult
│       │   ├── manual.py        # 手動/CSV 匯入
│       │   ├── coolpc.py        # 原價屋 adapter（查證後啟用）
│       │   └── sinya.py         # 欣亞 adapter（查證後啟用）
│       └── notifiers/
│           ├── __init__.py
│           ├── base.py          # Notifier 介面
│           ├── console.py
│           ├── file.py          # JSON Lines 追加寫入
│           └── webhook.py       # JSON POST，URL/密鑰讀環境變數
└── tests/
    ├── conftest.py              # tmp db、fixture 載入 helper、禁連網守衛
    ├── fixtures/
    │   ├── coolpc/              # 查證後存檔的公開頁面樣本（去個人資訊）
    │   └── sinya/
    ├── test_config.py
    ├── test_storage.py
    ├── test_pricing.py
    ├── test_rules.py
    ├── test_report.py
    ├── test_sources_manual.py
    ├── test_sources_coolpc.py   # 只讀 fixture
    ├── test_sources_sinya.py    # 只讀 fixture
    └── test_cli.py
```

## 3. 設定檔規格（watchlist.yaml）

### 3.1 結構

```yaml
version: 1                      # 設定格式版本，必填，目前只接受 1
settings:
  currency: TWD                 # 目前只支援 TWD，其他值驗證失敗
  stale_after_hours: 72         # 超過此時數的最新價標記為 stale（預設 72）
  request_interval_seconds: 3   # 每來源請求間隔，必須 >= 2，否則驗證失敗
  max_requests_per_source: 30   # 單次執行每來源請求上限，1..100
sources:
  manual:
    enabled: true
  coolpc:
    enabled: false              # 查證通過前預設 false
  sinya:
    enabled: false
items:
  - id: gpu-rtx5060ti-16g       # 全域唯一，[a-z0-9-]，必填
    name: "顯示卡 RTX 5060 Ti 16GB"
    category: gpu               # 自由字串，建議值見 3.3
    keywords: ["RTX 5060 Ti", "16GB"]        # 品名須全部命中（不分大小寫）
    exclude_keywords: ["8GB", "筆電"]         # 任一命中即排除
    target_price: 20000         # NT$ 整數 > 0，可省略（省略=不判達標）
    quantity: 1                 # 預設 1，>= 1
    sources: [coolpc, sinya]    # 要查的來源；省略=所有 enabled 來源（manual 除外）
    note: "範例目標價，依行情調整"
builds:
  - id: ddr5-route
    name: "DDR5 路線（預算 NT$50,000）"
    budget: 50000               # 可省略；有填才判「整機達標」
    item_ids: [cpu-8core, motherboard-ddr5, ram-ddr5-32g, gpu-rtx5060ti-16g,
               ssd-1tb, psu-750w, case-atx, cooler-tower]
    # alternatives：同組多選一，估算時取該組最新有效價最低者
    alternatives:
      - group: motherboard
        item_ids: [motherboard-ddr5-a, motherboard-ddr5-b]
alerts:
  target_reached: true
  drop_percent: 5               # 相對基準跌幅門檻（%），0 或省略=停用
  drop_baseline: previous       # previous | median_7d | median_30d
  back_in_stock: true
  cooldown_hours: 24            # 同 item+rule 冷卻期
notifiers:
  console: { enabled: true }
  file: { enabled: false, path: "alerts.jsonl" }
  webhook:
    enabled: false
    url_env: "TW_PC_PRICE_WEBHOOK_URL"      # 只存環境變數名稱，不存 URL 本身
    secret_env: "TW_PC_PRICE_WEBHOOK_SECRET" # 可省略；有設定才加簽章 header
```

### 3.2 驗證規則（validate 與所有指令載入時都跑）

- version 必填且為 1；未知頂層鍵 → 警告（不失敗），未知巢狀鍵 → 警告並列出路徑。
- items[].id 唯一、符合 ^[a-z0-9][a-z0-9-]*$；builds[].id 同規則且與 item id 不可重複使用同一命名空間衝突檢查（build id 之間唯一即可）。
- target_price、budget 為正整數（拒絕浮點與字串數字）；quantity 為 1..16 整數。
- keywords 至少一個非空字串；exclude_keywords 可省略。
- builds[].item_ids 與 alternatives[].item_ids 引用的 id 必須存在；同一 item 不可同時出現在同一 build 的 item_ids 與任一 alternative 組。
- request_interval_seconds >= 2；小於 2 直接驗證失敗並說明原因（合規下限，不提供繞過旗標）。
- sources 引用的來源名稱必須是已知 adapter（manual/coolpc/sinya，未來新增者同步更新）。
- webhook enabled: true 但環境變數未設定 → 執行期錯誤（exit 2），錯誤訊息只提變數名稱，不印值。
- 驗證錯誤一次列出全部（不要修一個報一個），每條含路徑，如 items[2].target_price: 必須為正整數。

### 3.3 分類建議值

cpu、motherboard、ram、gpu、ssd、hdd、psu、case、cooler、monitor、other。分類僅供報表分組，不做相容性判斷；文件須明示本工具不驗證相容性。

## 4. 資料模型

### 4.1 領域物件（models.py，dataclass）

```python
@dataclass(frozen=True)
class WatchItem:
    id: str
    name: str
    category: str
    keywords: tuple[str, ...]
    exclude_keywords: tuple[str, ...] = ()
    target_price: int | None = None      # NT$ 整數
    quantity: int = 1
    sources: tuple[str, ...] = ()
    note: str = ""
```

```python
@dataclass(frozen=True)
class Observation:
    item_id: str
    source: str                          # manual / coolpc / sinya / ...
    status: str                          # ok / not_found / out_of_stock / parse_error / fetch_error / blocked
    price_twd: int | None                # status=ok 時必填且 > 0；其餘狀態必須為 None
    product_name: str | None = None      # 來源頁面上的品名原文
    url: str | None = None
    observed_at: datetime                # UTC，timezone-aware
    raw_price_text: str | None = None    # 解析前的價格文字，方便除錯
    note: str = ""
```

不變量（建構時檢查，違反 raise ValueError）：status == "ok" ⇔ price_twd 為正整數；observed_at 必須 timezone-aware。

### 4.2 SQLite schema（storage.py，PRAGMA user_version 做 migration）

```sql
CREATE TABLE fetch_runs (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL,          -- ISO 8601 UTC
    finished_at TEXT,
    trigger TEXT NOT NULL DEFAULT 'cli',  -- cli / import / manual
    config_path TEXT
);

CREATE TABLE observations (
    id INTEGER PRIMARY KEY,
    run_id INTEGER REFERENCES fetch_runs(id),
    item_id TEXT NOT NULL,
    source TEXT NOT NULL,
    status TEXT NOT NULL,              -- 見 4.1
    price_twd INTEGER,                 -- status=ok 時非空
    product_name TEXT,
    url TEXT,
    raw_price_text TEXT,
    note TEXT NOT NULL DEFAULT '',
    observed_at TEXT NOT NULL,         -- ISO 8601 UTC
    CHECK ((status = 'ok') = (price_twd IS NOT NULL AND price_twd > 0))
);
CREATE INDEX idx_obs_item_time ON observations(item_id, observed_at DESC);
CREATE INDEX idx_obs_item_source_time ON observations(item_id, source, observed_at DESC);

CREATE TABLE alert_events (
    id INTEGER PRIMARY KEY,
    item_id TEXT,                      -- build 層級事件為 NULL
    build_id TEXT,
    rule TEXT NOT NULL,                -- target_reached / price_drop / back_in_stock / build_under_budget
    message TEXT NOT NULL,
    payload_json TEXT NOT NULL,        -- 通知 payload 全文（除錯與重送用）
    created_at TEXT NOT NULL,
    delivered INTEGER NOT NULL DEFAULT 0  -- 是否已成功送出至少一個 notifier
);
CREATE INDEX idx_alert_item_rule_time ON alert_events(item_id, rule, created_at DESC);
```

設計決定：

- 價格以 NT$ 整數儲存（台灣零售價無小數）；不存浮點，避免捨入爭議。
- 觀測值只追加不覆寫；「最新價」用查詢取得（status='ok' 且 observed_at 最大者；同時間多來源取最低價並標示來源）。
- 去重：同一 run_id + item_id + source 只寫一筆（adapter 回傳多筆候選時由 adapter 先依第 6.3 節挑一筆）。
- 時間一律 UTC ISO 8601 存檔，顯示時轉 Asia/Taipei。
- migration：user_version 從 1 起；開啟舊版 DB 自動升級、開啟新版 DB（版本高於程式支援）明確報錯不硬讀。

## 5. 抓取層（fetcher.py）

職責：唯一能發 HTTP 請求的模組。adapter 不直接用 httpx，只能透過 fetcher。

- User-Agent：tw-pc-price-tracker/<version> (+https://github.com/jackychenlu/tw-pc-price-tracker)（repo 建立後確認 URL；建立前用不含個人資訊的佔位字串並在 TODO 註記）。
- 每來源一個節流器：兩次請求間隔 ≥ request_interval_seconds（且硬下限 2 秒）；單次執行請求計數達 max_requests_per_source 後，後續項目記 fetch_error（原因 request_budget_exhausted）並停止該來源。
- robots.txt：每來源每執行最多抓一次並快取於記憶體；用標準函式庫 urllib.robotparser 判斷目標 URL 是否允許；不允許 → 該項目記 blocked（原因 robots_disallow），不發請求。robots 抓取失敗（網路錯誤）→ 保守處理：該來源本次停用並記錄，不假設允許。
- Timeout：連線 5 秒、讀取 15 秒；只重試連線層錯誤最多 1 次（間隔 ≥ 5 秒）；HTTP 429/403 → 立即停止該來源本次執行，剩餘項目記 blocked，不重試、不換 UA。
- 回應大小上限 5 MB，超過截斷並記 parse_error；編碼依 HTTP header，缺失時用偵測結果並在 fixture 測試中固定行為。
- 只允許 https（來源若只有 http，須在查證紀錄中說明並經維護者同意才例外）。

## 6. 來源 adapter

### 6.1 介面（sources/base.py）

```python
class SourceAdapter(Protocol):
    name: str                     # "coolpc" / "sinya" / "manual"
    display_name: str             # "原價屋 CoolPC" 等
    requires_network: bool

    def fetch(self, item: WatchItem, fetcher: Fetcher) -> Observation:
        """查單一項目，回傳一筆 Observation；查無/失敗也回傳對應 status，不 raise 網路例外。"""
        ...
```

- adapter 對外只回 Observation；網路/解析例外在 adapter 內轉成 status，不往上拋（程式錯誤除外）。
- 純解析函式與抓取分離：parse_<source>_html(html: str, item: WatchItem) -> Observation（或候選清單），fixture 測試只呼叫解析函式。

### 6.2 manual adapter（MVP 先行）

- add-price 指令手動寫一筆 status=ok（或 --out-of-stock 寫缺貨）。
- import-csv：CSV 欄位 item_id,price_twd,observed_at,note（observed_at 可省略=現在；接受 Asia/Taipei 本地時間並轉 UTC）。逐列驗證，錯誤列列出行號與原因、整批不寫入（all-or-nothing），除非 --skip-invalid。
- manual 不經 fetcher、不受請求預算限制。

### 6.3 候選挑選規則（公開來源 adapter 共用）

來源頁面通常回傳多筆商品，挑選邏輯統一如下（各 adapter 只負責把頁面轉成候選清單）：

1. 品名須命中全部 keywords、不命中任一 exclude_keywords（不分大小寫、全形/半形空白正規化）。
2. 排除明顯非整機零件的品項關鍵字（如「訂金」「預購」「福利品」「展示機」）——清單寫在程式常數並可由設定 exclude_keywords 追加；預設排除清單須在文件列出。
3. 有貨候選優先於缺貨；同組取價格最低者；價格相同取品名最短者（通常最接近原規格）。
4. 無候選 → not_found；有候選但全缺貨 → out_of_stock（price_twd=None，可把最低標價放 raw_price_text 供參考但不得當價格用）。
5. 挑選結果須附 product_name 與 url，報表顯示，讓使用者能人工核對是否挑錯。

### 6.4 公開來源查證清單（coolpc / sinya 啟用前必做）

本規劃未查證以下任何一項，實作者不得假設頁面結構、URL 形式或 selector；逐項查證後把結果（日期、結論、依據連結）寫回本節或 docs/sources.md，才可把該 adapter 預設改為啟用：

- [ ] 官方網站網域與公開查詢頁面形式（搜尋參數、分類頁、商品頁）
- [ ] robots.txt 對目標路徑的允許/禁止規則
- [ ] 服務條款是否禁止自動化存取或價格擷取；禁止 → adapter 不啟用，改提供人工查詢連結或直接移除
- [ ] 頁面編碼、價格文字格式（千分位、幣別符號、區間價、缺貨標示方式）
- [ ] 是否需要 JavaScript 渲染（需要 → 本工具不引入瀏覽器自動化，該來源降級為人工連結）
- [ ] 存檔 2–3 份代表性 fixture（有貨/缺貨/查無），去除個人資訊，註明存檔日期與來源 URL

查證狀態彙總（規劃當下）：

| 來源 | 狀態 | 備註 |
|---|---|---|
| 原價屋 CoolPC | 2026-12-23 查證，不自動抓取 | 沒有明確允許；可匯入自己存的頁面 |
| 欣亞 Sinya | 2026-12-23 查證，不自動抓取 | 服務條款禁止；只提供連結 |
| manual / CSV | 已確認 | 自有功能，無第三方條款問題 |

## 7. CLI 指令

| 指令 | 行為 | 連網 |
|---|---|---|
| tw-pc-price init [--output watchlist.yaml] [--force] | 寫出範例設定（內容同 examples/watchlist.example.yaml）；檔案存在且無 --force → 失敗 | 否 |
| tw-pc-price validate --config <path> | 只驗證設定，列出全部錯誤/警告 | 否 |
| tw-pc-price check --config <path> --db <path> [--source <name>] [--item <id>] [--dry-run] | 對啟用來源逐項查詢、寫入觀測、評估規則、發通知；--dry-run 只印將查詢的項目與預估請求數，不連網不寫入 | 是 |
| tw-pc-price report --config <path> --db <path> [--build <id>] [--format table\|markdown\|csv\|json] | 顯示各項目最新價/目標價/狀態與整機總價 | 否 |
| tw-pc-price history --db <path> --item <id> [--days 30] [--format ...] | 單項歷史（時間、來源、狀態、價格） | 否 |
| tw-pc-price add-price --db <path> --item <id> --price <int> [--out-of-stock] [--note ...] [--at <ISO8601>] | 手動寫一筆 manual 觀測 | 否 |
| tw-pc-price import-csv --db <path> --file <csv> [--skip-invalid] | 批次匯入 manual 觀測 | 否 |
| tw-pc-price alerts --db <path> [--days 7] | 列出近期通知事件與送出狀態 | 否 |

Exit codes：0 成功；1 部分來源失敗但已完成其餘工作（如單一來源 blocked）；2 設定/參數錯誤；3 資料庫錯誤。check 即使部分失敗也要把成功部分寫入並在結尾摘要（成功/查無/缺貨/失敗各幾項）。

預設路徑：--config 預設 ./watchlist.yaml，--db 預設 ./prices.db；文件須提醒使用者 DB 與個人設定不要提交到公開 repo（.gitignore 已涵蓋）。

## 8. 整機總價估算（pricing.py）

- 每個 item 取「最新有效價」：status='ok' 中 observed_at 最新者；若最新觀測距今 > stale_after_hours，標記 stale 但仍計入，並在報表註明「價格可能過期」。
- item 小計 = 最新價 × quantity；alternative 組取組內最新價最低的 item（整組缺價 → 該組缺價）。
- 任一 item/組缺價 → 總價標示 incomplete，並列出缺價清單；不以目標價或舊價填補。
- 有 budget 時輸出：總價、與預算差額（正=還差多少、負=已低於預算）、完整度（有價項目數/總項目數）。
- 價格文字解析 parse_price_text(text) -> int | None：處理千分位逗號、NT$/$ 前綴、尾隨「元」；區間價（如 1,000~1,200）取低值並在 raw_price_text 保留原文；無法解析回 None（由呼叫端記 parse_error），絕不回 0。

## 9. 規則與通知（rules.py、notifiers/）

### 9.1 規則

| 規則 | 觸發條件 | 備註 |
|---|---|---|
| target_reached | 最新價 ≤ target_price，且前一次評估時未達標（或已過冷卻期） | 無目標價的 item 不適用 |
| price_drop | 最新價相對基準跌幅 ≥ drop_percent | 基準：previous（上一筆 ok 價）/ median_7d / median_30d（期間內 ok 價中位數，樣本 < 3 不觸發） |
| back_in_stock | 前一筆觀測為 out_of_stock/not_found，最新為 ok |  |
| build_under_budget | build 總價完整且 ≤ budget，且前次未達標或已過冷卻期 | 總價 incomplete 不觸發 |

- 冷卻期：同 item_id（或 build_id）+ 同 rule 在 cooldown_hours 內只發一次；事件仍寫入 alert_events 但標記 suppressed（delivered=0 且 payload 含 "suppressed": true），方便除錯。
- 規則評估在每次 check 與 add-price/import-csv 後執行；report 不觸發通知。

### 9.2 Notifier 介面與 webhook payload

```python
class Notifier(Protocol):
    name: str
    def send(self, event: AlertEvent) -> bool: ...  # 成功回 True；失敗不 raise，回 False 並 log
```

webhook：POST JSON，timeout 10 秒，不重試（失敗記 delivered=0，下次執行不自動重送，避免重複通知；使用者可用 alerts 指令查看）。若設定 secret_env，加 header X-Tw-Pc-Price-Signature: sha256=<HMAC-SHA256(body, secret)>。

Payload 範例（欄位凍結於 v1，新增欄位須向後相容）：

```json
{
  "event": "target_reached",
  "item_id": "gpu-rtx5060ti-16g",
  "item_name": "顯示卡 RTX 5060 Ti 16GB",
  "source": "manual",
  "price_twd": 19800,
  "target_price_twd": 20000,
  "product_name": "範例品名（來源頁面原文）",
  "url": null,
  "observed_at": "2026-12-23T04:00:00Z",
  "message": "顯示卡 RTX 5060 Ti 16GB 已達目標價：NT$19,800（目標 NT$20,000）"
}
```

build 事件以 build_id、total_twd、budget_twd 取代 item 欄位，其餘相同。

## 10. 分階段里程碑

### M0 — 骨架與設定（無連網）

- pyproject.toml、套件骨架、init / validate 指令、設定驗證全規則（3.2）。
- 驗收：範例設定通過驗證；至少 10 個驗證失敗案例測試（重複 id、負目標價、間隔 < 2、引用不存在 id 等）。

### M1 — 歷史與整機估算（manual 來源）

- SQLite schema + migration、add-price / import-csv、report（四格式）、history、整機總價（含 alternatives、incomplete、stale 標示）。
- 驗收：用範例清單匯入一組假價格，DDR5/DDR4 兩 build 總價與手算一致；缺價時正確標 incomplete；CSV 錯誤列行為符合 6.2。

### M2 — 第一個公開來源 adapter（MVP 完成點）

- 先完成 6.4 查證清單（任一來源），把查證紀錄寫回文件；通過才實作該 adapter + fetcher（robots、節流、429/403 停止、請求預算）。
- fixture 測試覆蓋：有貨多候選挑選、缺貨、查無、價格格式異常。
- 驗收：check --dry-run 預估請求數正確；離線測試全綠；手動實跑一次（低頻）結果與人工開頁核對一致，並把核對紀錄寫進 PR。

### M3 — 規則與通知（v0.2）

- 四種規則 + 冷卻期、console/file/webhook notifier、alerts 指令。
- 驗收：規則邊界測試（剛好等於目標價、跌幅剛好等於門檻、樣本不足不觸發、冷卻期內不重發）；webhook 用本機假 server 測試 payload 與簽章，不打外部服務。

### M4 — 第二來源與體驗（v0.3）

- 第二個公開來源 adapter（同樣先查證）；報表加歷史 sparkline 或 CSV 匯出強化；錯誤訊息與文件補齊（疑難排解、排程範例 cron/工作排程器）。

### v1.0

- 設定格式與 webhook payload 凍結、migration 路徑測試（舊 DB 升級）、PyPI 發布、README 快速開始與實際指令一致性檢查、CHANGELOG。

每個里程碑一個 PR（或一組小 PR），PR 描述須含：做了什麼、測試證據（指令與結果）、未驗證項目。涉及連網行為的 PR 額外附查證紀錄連結。

## 11. 錯誤處理總表

| 情境 | 行為 | exit |
|---|---|---|
| 設定檔不存在/ YAML 語法錯誤 | 印路徑與錯誤位置，不建立 DB | 2 |
| 設定驗證失敗 | 一次列出全部錯誤 | 2 |
| 單一來源 429/403/robots 禁止 | 停止該來源、其餘來源繼續、摘要標示 | 1 |
| 單一項目解析失敗 | 記 parse_error 觀測（含 raw_price_text）、繼續下一項 | 0（摘要計入失敗數；全部項目皆失敗則 1） |
| DB 被鎖/損壞/版本過新 | 明確錯誤訊息與建議（備份後重建/升級程式），不自動刪檔 | 3 |
| webhook 送出失敗 | 事件保留 delivered=0、log 原因、不重試 | 不影響主流程 exit |
| CSV 有錯誤列 | 列出行號、整批不寫入（除非 --skip-invalid） | 2 |

所有錯誤訊息繁體中文、含「發生什麼 + 使用者下一步能做什麼」；log 不得印出 webhook URL/密鑰或完整環境變數。

## 12. 測試要求

- 離線原則：tests/conftest.py 安裝連網守衛（如 monkeypatch socket.create_connection 使其 raise），確保任何測試誤打真站會直接失敗。
- Fixture：公開來源解析只測 fixture；fixture 檔頭註解或同目錄 README 註明來源、存檔日期、是否去個人資訊。合成 fixture（手寫最小 HTML）須標明為合成，不得冒充真實頁面。
- 覆蓋重點：設定驗證、價格文字解析、候選挑選、整機估算（含 alternatives/incomplete/stale）、規則邊界與冷卻期、SQLite migration、CLI exit codes、webhook payload/簽章（本機假 server 或 mock transport）。
- 覆蓋率目標：核心模組（config/pricing/rules/storage）≥ 85%，整體 ≥ 75%；覆蓋率是下限不是目標，不為湊數寫無意義測試。
- 時間處理：測試用固定時間注入（clock 可注入），不依賴執行當下時間；時區轉換（UTC ↔ Asia/Taipei）至少各一案例。

## 13. 驗收標準（v1 總表）

- [ ] 範例設定 init → validate → 匯入假價格 → report 全流程離線可跑，兩條路線總價正確。
- [ ] 至少一個公開來源完成查證並啟用（或查證結論為不可抓取，文件明載且工具以 manual 模式完整可用）。
- [ ] check 行為符合低頻/robots/429 停止/請求預算，且有測試證明（以假 fetcher 驗證節流與停止邏輯，不打真站）。
- [ ] 歷史、達標、跌幅、補貨、整機達標五類判斷皆有邊界測試。
- [ ] webhook payload 與簽章有測試；密鑰不進設定檔、log 不外洩。
- [ ] README 快速開始指令與實作一致；來源查證狀態表更新為實況。
- [ ] CI 離線全綠（lint + 測試，Python 3.11/3.12）。

## 14. 未決事項（實作時決定並回寫本文件）

- 第一個啟用的公開來源是哪一家（取決於 6.4 查證結果）。
- User-Agent 中的專案 URL（repo 建立後填入）。
- 是否提供 Docker 映像（v1 後評估；預設不提供，避免鼓勵高頻排程）。
- 歷史走勢呈現形式（終端 sparkline vs 匯出給外部工具）。
