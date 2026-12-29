<div align="center">

<h1>tw-pc-price-tracker 🖥️💰</h1>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.11%2B-3776ab?style=for-the-badge" alt="python: 3.11+">
  <img src="https://img.shields.io/badge/%E8%87%AA%E5%8B%95%E6%8A%93%E5%83%B9%E6%A0%BC-%E4%B8%8D%E6%9C%83-d97706?style=for-the-badge" alt="自動抓價格: 不會">
  <img src="https://img.shields.io/badge/%E8%B3%87%E6%96%99-%E6%9C%AC%E6%A9%9F%20SQLite-2c7a4b?style=for-the-badge" alt="資料: 本機 SQLite">
  <img src="https://img.shields.io/badge/%E6%8E%88%E6%AC%8A-MIT-30363d?style=for-the-badge" alt="授權: MIT">
</p>

記錄電腦零件的價格，和你的<b>目標價、整機預算</b>比較，<b>到價時通知你</b>。

<br>

![價格報告：每個零件的價格、目標價和差多少，下面是整機總價和剩下的預算](docs/images/report.png)

<i>圖裡的價格都是虛構的。</i>

</div>

> **English:** Tracks PC part prices in Taiwan against your own targets and build budgets, and alerts you when a price
> is right. It does not scrape shops: you type prices in, import a CSV, or import a price page you saved with your own
> browser. History stays in a local SQLite file. Output is in Traditional Chinese.

> [!IMPORTANT]
> **它不會自己連到商店網站抓價格。** 查過原價屋和欣亞的條款後，兩家都沒有允許自動抓取（[查證紀錄](docs/sources.md)）。

## 功能特色 🎯

- [x] **每個零件都有目標價**，還差多少一眼看得到
- [x] **整機預算**：同一種零件可以多選一，只算最便宜的
- [x] **到價、降價、補貨、整機在預算內**都會通知，24 小時內不重複
- [x] **歷史價格**，附最低和最高
- [x] **通知**可以印在畫面上、寫進檔案，或送到你自己的 webhook
- [x] **輸出** Markdown、CSV 或 JSON
- [x] **資料都在本機**

價格有三種來源：

- **匯入原價屋估價頁**：自己用瀏覽器開[估價頁](https://www.coolpc.com.tw/evaluate.php)另存新檔，工具一次比對清單上的全部零件。
- **CSV**：從試算表匯入。
- **手動**：看到價格就記一筆。

## 環境需求 📦

| 需要 | 用途 |
| :-- | :-- |
| Python 3.11 以上 | 執行 |
| [pipx](https://pipx.pypa.io/) | 安裝，還沒有上架 PyPI |
| 瀏覽器 | 自己存下估價頁 |

## 快速開始 🚀

需要 Python 3.11 以上。還沒有上架 PyPI，直接從 GitHub 安裝：

```bash
pipx install git+https://github.com/jackychenlu/tw-pc-price-tracker

tw-pc-price init          # 產生 watchlist.yaml，改成你要的零件和目標價
tw-pc-price validate      # 檢查有沒有寫錯
```

用瀏覽器開[原價屋估價頁](https://www.coolpc.com.tw/evaluate.php)，選「另存新檔」，格式選「網頁，僅 HTML」，然後：

```bash
tw-pc-price import-page 原價屋.html
tw-pc-price report
```

```text
顯示卡 RTX 5060 Ti 16GB：NT$20,500  ｛虛構 PRIME-RTX5060TI-O16G｝
★ 處理器 已達目標價：NT$8,800（目標 NT$9,000）

DDR5 主機
  總價 NT$39,300，6 項中有 6 項有價格
  預算 NT$40,000，剩下 NT$700
```

（虛構範例）

**每次都請核對品名。** 工具挑的是符合關鍵字的最便宜商品，關鍵字太寬就會挑錯；先加 `--dry-run` 可以試查而不記錄。

## 運作方式 🧭

```mermaid
flowchart LR
    W["watchlist.yaml<br>零件、目標價、預算"] --> M["比對"]
    P["你存的估價頁"] --> M
    C["CSV"] --> M
    H["手動記一筆"] --> M
    M --> D["prices.db<br>歷史價格"]
    D --> R["report<br>價格和整機總價"]
    D --> A{"到價？降價？<br>補貨？在預算內？"}
    A -->|"是"| N["通知<br>畫面、檔案、webhook"]
```

## 指令 🎮

| 指令 | 作用 |
|---|---|
| `init` | 產生範例設定檔 |
| `validate` | 檢查設定檔，一次列出全部錯誤 |
| `import-page 檔案` | 從自己存的原價屋估價頁找價格 |
| `import-csv 檔案` | 匯入 CSV |
| `add-price --item cpu-8core --price 8500` | 記一筆價格；缺貨用 `--out-of-stock` |
| `links` | 列出可以自己開來看價格的網頁 |
| `report` | 目前價格和整機總價，`--build` 只看一組 |
| `history --item cpu-8core` | 歷史價格 |
| `alerts` | 最近的通知 |

`report` 和 `history` 可以加 `--format markdown`、`csv` 或 `json`。設定檔預設是目前資料夾的 `watchlist.yaml`，資料庫是 `prices.db`，用 `--config` 和 `--db` 改。

結束碼：`0` 成功、`2` 設定或輸入有誤、`3` 資料庫有問題。

## 設定 🔧

```yaml
version: 1
items:
  - id: gpu-rtx5060ti-16g
    name: "顯示卡 RTX 5060 Ti 16GB"
    category: gpu                      # 比對估價頁時只看這一類
    keywords: ["RTX5060Ti", "16G"]     # 全部符合才算
    exclude_keywords: ["白"]           # 有一個符合就排除
    target_price: 20000
builds:
  - id: my-pc
    name: "我的主機"
    budget: 50000
    item_ids: [gpu-rtx5060ti-16g]
```

- **類別**：`cpu`、`motherboard`、`ram`、`gpu`、`ssd`、`hdd`、`psu`、`case`、`cooler`、`monitor`；其他名稱會在整頁裡找。
- **關鍵字**：不分大小寫和空格，`16GB` 和 `16G` 視為相同，數字要完整（`32G` 不符合 `132G`）。
- **固定排除**：訂金、預購、福利品、展示品、展示機、二手、整新、拆封、加購、搭購、套裝、限搭機。真的要找的話，把那個字放進 `keywords`。
- **多選一**：`alternatives` 裡的同一組只算最便宜的，見 `init` 產生的範例。

## CSV 格式 📄

```csv
item_id,price_twd,observed_at,note
gpu-rtx5060ti-16g,"20,500",2026-12-23,門市
```

`observed_at` 和 `note` 可以省略。有一行錯誤就全部不匯入，加 `--skip-invalid` 才會略過錯誤的行。

## 通知 🔔

匯入價格時判斷，24 小時內同樣的通知不重複：到目標價、降價超過 5%、缺貨後又有貨、整機在預算以內。

可以印在畫面上、寫進檔案，或送到你自己的 webhook。網址和密鑰只從環境變數讀：

```bash
export TW_PC_PRICE_WEBHOOK_URL=https://你的網址
export TW_PC_PRICE_WEBHOOK_SECRET=自訂密鑰    # 選填
```

webhook 收到的是 JSON，欄位有 `event`、`item_id`、`item_name`、`source`、`price_twd`、`target_price_twd`、`product_name`、`url`、`observed_at`、`message`；整機的通知改用 `build_id`、`build_name`、`total_twd`、`budget_twd`。有設定密鑰時，標頭 `X-Tw-Pc-Price-Signature` 是內容的 HMAC-SHA256，接收端要驗證，[Python 和 Node.js 的範例在這裡](docs/webhook.md)。網址請用 `https://`；用 `http://` 送到其他電腦時內容不加密，會出現警告。Discord 和 Slack 的格式不同，不能直接接。

## 使用前要知道 ⚠️

- 價格只供參考，以店家為準。原價屋標「任搭價」的商品要搭配其他商品才是那個價格。
- 總價只是把單品相加，**不檢查零件相不相容**，也不含運費和組裝費。
- 超過 72 小時沒更新的價格會標示「可能過期」。
- 原價屋的頁面標示「請勿複製」，存下來的檔案請只留著自己用。
- `watchlist.yaml` 和 `prices.db` 是你的個人資料，不要放進公開的 repo。

## 常見問題 🤔

### ❓ 挑到的商品不對

關鍵字太寬了。加上型號，或用 `exclude_keywords` 排除，再用 `import-page 檔案 --dry-run` 試查。

### ❓ 找不到某個零件

先跑 `tw-pc-price validate` 檢查設定，再看關鍵字是不是和頁面上的寫法一樣。福利品、預購、拆封這類商品固定會排除。

### ❓ 可以接 Discord 或 Slack 嗎？

不能直接接，它們要的格式不同。請自己寫一個小程式轉送，[範例在這裡](docs/webhook.md)。

## 開發 🛠️

```bash
uv sync
uv run ruff check . && uv run mypy && uv run pytest
```

參與開發請看 [CONTRIBUTING.md](CONTRIBUTING.md)，規格在 [SPEC.md](SPEC.md)。

## 授權 📝

[MIT](LICENSE)
