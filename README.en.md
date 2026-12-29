<div align="center">

<h1>tw-pc-price-tracker 🖥️💰</h1>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.11%2B-3776ab?style=for-the-badge" alt="python: 3.11+">
  <img src="https://img.shields.io/badge/scrapes%20shops-no-d97706?style=for-the-badge" alt="scrapes shops: no">
  <img src="https://img.shields.io/badge/data-local%20SQLite-2c7a4b?style=for-the-badge" alt="data: local SQLite">
  <img src="https://img.shields.io/badge/license-MIT-30363d?style=for-the-badge" alt="license: MIT">
</p>

<h3>English | <a href="README.md">繁體中文</a></h3>

Track PC part prices in Taiwan against your own <b>target prices and build budgets</b>, and <b>get told when the price is right</b>.

<br>

![A price report: each part's price, target and difference, then the build's total and what is left of the budget](docs/images/report.png)

<i>The prices in the picture are made up. Output is in Traditional Chinese. The columns are item, price, target,<br>status (已達標 is "target reached", 還差 is "still over by"), source, time and product.</i>

</div>

> [!IMPORTANT]
> **It never goes to a shop's website to fetch prices.** The terms of two Taiwanese shops, CoolPC (原價屋) and Sinya (欣亞), were checked, and neither allows automated collection ([notes, in Chinese](docs/sources.md)).

## Features 🎯

- [x] **A target price for every part**, so you see at a glance how far off it is
- [x] **Build budgets**: for one kind of part you can list several choices, and only the cheapest counts
- [x] **Alerts** for a reached target, a price drop, a part back in stock, or a build within budget. The same alert isn't repeated within 24 hours
- [x] **Price history**, with the lowest and highest
- [x] **Alerts go** to the screen, a file or your own webhook
- [x] **Output** as Markdown, CSV or JSON
- [x] **All data stays on your computer**

Prices come from three places:

- **A saved CoolPC quote page**: open the [quote page](https://www.coolpc.com.tw/evaluate.php) in your own browser and save it, and the tool matches every part on your list in one go.
- **CSV**: import from a spreadsheet.
- **By hand**: note down a price when you see one.

## Requirements 📦

| You need | What for |
| :-- | :-- |
| Python 3.11 or later | Running it |
| [pipx](https://pipx.pypa.io/) | Installing it, since it isn't on PyPI yet |
| A browser | Saving the quote page yourself |

## Quick start 🚀

You need Python 3.11 or later. It isn't on PyPI yet, so install it straight from GitHub:

```bash
pipx install git+https://github.com/jackychenlu/tw-pc-price-tracker

tw-pc-price init          # makes watchlist.yaml. Change it to your own parts and targets
tw-pc-price validate      # checks it for mistakes
```

Open [CoolPC's quote page](https://www.coolpc.com.tw/evaluate.php) in a browser, choose "Save as" with the type "Webpage, HTML Only", and then:

```bash
tw-pc-price import-page coolpc.html
tw-pc-price report
```

```text
顯示卡 RTX 5060 Ti 16GB：NT$20,500  ｛虛構 PRIME-RTX5060TI-O16G｝
★ 處理器 已達目標價：NT$8,800（目標 NT$9,000）

DDR5 主機
  總價 NT$39,300，6 項中有 6 項有價格
  預算 NT$40,000，剩下 NT$700
```

(Made-up example. It says: the graphics card costs NT$20,500; ★ the processor has reached its target price, NT$8,800 against NT$9,000; the DDR5 build comes to NT$39,300 with prices for 6 of its 6 parts, which leaves NT$700 of the NT$40,000 budget.)

**Check the product names every time.** The tool picks the cheapest product that matches your keywords, so keywords that are too broad pick the wrong one. Add `--dry-run` first to try it without recording anything.

## How it works 🧭

```mermaid
flowchart LR
    W["watchlist.yaml<br>parts, targets, budgets"] --> M["Matching"]
    P["The quote page you saved"] --> M
    C["CSV"] --> M
    H["A price noted by hand"] --> M
    M --> D["prices.db<br>price history"]
    D --> R["report<br>prices and build totals"]
    D --> A{"Target reached? Price drop?<br>Back in stock? Within budget?"}
    A -->|"yes"| N["Alert<br>screen, file, webhook"]
```

## Commands 🎮

| Command | What it does |
|---|---|
| `init` | Makes an example config file |
| `validate` | Checks the config file and lists every mistake at once |
| `import-page <file>` | Finds prices in a CoolPC quote page you saved |
| `import-csv <file>` | Imports a CSV |
| `add-price --item cpu-8core --price 8500` | Notes down a price. Use `--out-of-stock` when it is sold out |
| `links` | Lists pages you can open yourself to look at prices |
| `report` | Current prices and build totals. `--build` shows just one build |
| `history --item cpu-8core` | Price history |
| `alerts` | Recent alerts |

`report` and `history` take `--format markdown`, `csv` or `json`. The config file is `watchlist.yaml` in the current folder by default and the database is `prices.db`. Change them with `--config` and `--db`.

Exit codes: `0` success, `2` a mistake in the config or input, `3` a problem with the database.

## Setup 🔧

```yaml
version: 1
items:
  - id: gpu-rtx5060ti-16g
    name: "RTX 5060 Ti 16GB graphics card"
    category: gpu                      # only look in this category of the quote page
    keywords: ["RTX5060Ti", "16G"]     # all of them have to match
    exclude_keywords: ["白"]           # leave out anything that matches one of these (白 is white)
    target_price: 20000
builds:
  - id: my-pc
    name: "My PC"
    budget: 50000
    item_ids: [gpu-rtx5060ti-16g]
```

- **Categories**: `cpu`, `motherboard`, `ram`, `gpu`, `ssd`, `hdd`, `psu`, `case`, `cooler`, `monitor`. With any other name, the whole page is searched.
- **Keywords**: upper and lower case and spaces don't matter, `16GB` and `16G` count as the same, and numbers have to be complete (`32G` doesn't match `132G`). Shop pages are in Chinese, so model numbers work best.
- **Always left out**: 訂金 (deposit), 預購 (preorder), 福利品 (clearance), 展示品 and 展示機 (display units), 二手 (used), 整新 (refurbished), 拆封 (opened), 加購 (add-on), 搭購 (bundle price), 套裝 (set) and 限搭機 (only with a full PC). If you do want one of these, put that word in `keywords`.
- **One of several**: within a group under `alternatives`, only the cheapest counts. See the example that `init` makes.

## CSV format 📄

```csv
item_id,price_twd,observed_at,note
gpu-rtx5060ti-16g,"20,500",2026-12-23,in store
```

`observed_at` and `note` can be left out. If one line has a mistake, nothing is imported. Only `--skip-invalid` skips the bad lines.

## Alerts 🔔

They are checked when prices are imported, and the same alert isn't repeated within 24 hours: a target reached, a drop of 5% or more, back in stock after being sold out, and a build within budget. The 5% comes from the config that `init` makes (`alerts.drop_percent`). If you write your own config without it, there are no alerts for price drops.

Alerts can be shown on the screen, written to a file, or sent to your own webhook. Only the screen is on by default. Turn on the others under `notifiers` in `watchlist.yaml`:

```yaml
notifiers:
  file: { enabled: true, path: "alerts.jsonl" }
  webhook: { enabled: true }
```

The webhook's address and secret are only read from environment variables:

```bash
export TW_PC_PRICE_WEBHOOK_URL=https://your-address
export TW_PC_PRICE_WEBHOOK_SECRET=your-own-secret    # optional
```

The webhook receives JSON with the fields `event`, `item_id`, `item_name`, `source`, `price_twd`, `target_price_twd`, `product_name`, `url`, `observed_at` and `message`. Alerts about builds use `build_id`, `build_name`, `total_twd` and `budget_twd` instead. If you set a secret, the `X-Tw-Pc-Price-Signature` header is the HMAC-SHA256 of the body, and the receiver has to verify it. There are [examples in Python and Node.js](docs/webhook.md) (Chinese text). Use an `https://` address: sending to another computer over `http://` isn't encrypted, and gives a warning. Discord and Slack use a different format and can't be connected directly.

## Good to know before you use it ⚠️

- Prices are only a guide, and the shop's price is what counts. CoolPC products marked 任搭價 only cost that much together with something else.
- A total is just the parts added up. It **doesn't check whether the parts are compatible**, and leaves out shipping and assembly.
- Prices older than 72 hours are marked 可能過期 (may be out of date).
- CoolPC's page says "請勿複製" (do not copy), so keep the file you saved to yourself.
- `watchlist.yaml` and `prices.db` are your personal data. Don't put them in a public repo.

## FAQ 🤔

### ❓ It picked the wrong product

The keywords are too broad. Add the model number, or leave things out with `exclude_keywords`, and try again with `import-page <file> --dry-run`.

### ❓ It can't find a part

Run `tw-pc-price validate` to check the config first, then see whether the keywords are written the way they are on the page. Clearance items, preorders and opened products are always left out.

### ❓ Can I connect Discord or Slack?

Not directly, because they need a different format. Write a small program to pass alerts on, starting from [these examples](docs/webhook.md) (Chinese text).

## Development 🛠️

```bash
uv sync
uv run ruff check . && uv run mypy && uv run pytest
```

To contribute, see [CONTRIBUTING.md](CONTRIBUTING.md). The specification is in [SPEC.md](SPEC.md). Both are in Chinese.

## License 📝

[MIT](LICENSE)
