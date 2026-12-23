# 參與開發

需要 Python 3.11 以上和 [uv](https://docs.astral.sh/uv/)。

```bash
uv sync
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run pytest
```

測試全部離線，不會連到任何商店。

## 新增價格來源

**先查證，再寫程式。** 看店家的 robots.txt 和服務條款，用「新的價格來源」範本提出；沒有明確允許自動存取就不做抓取。現有的結論在 [docs/sources.md](docs/sources.md)。

測試用的頁面要自己編，不要把店家的網頁放進 repo。

## 送 PR

- 先開 issue 談一下比較大的改動，免得白做。
- 一個 PR 做一件事，行為有變就要有測試。
- 和 [SPEC.md](SPEC.md) 不同時，兩邊一起改。
- 使用者看得到的改動，在 [CHANGELOG.md](CHANGELOG.md) 的「未發布」加一行。
- 說明文件用繁體中文，程式碼註解用英文。

## 更新相依套件

開發工具的版本鎖在 `uv.lock`，GitHub Actions 鎖在 commit SHA。Dependabot 每週檢查一次，發布未滿 7 天的版本會先等等。

安全性問題請看 [SECURITY.md](SECURITY.md)。
