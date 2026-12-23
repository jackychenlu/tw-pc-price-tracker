# 實作進度：tw-pc-price-tracker v1.0

依 [SPEC.md](https://github.com/jackychenlu/tw-pc-price-tracker/blob/main/SPEC.md) 的里程碑實作。

- [x] M0 — 設定檔與驗證
- [x] M1 — 價格歷史、CSV、報表、整機總價
- [x] M2 — 來源查證：[原價屋和欣亞都不自動抓取](https://github.com/jackychenlu/tw-pc-price-tracker/blob/main/docs/sources.md)，改成匯入自己存的估價頁
- [x] M3 — 通知規則、冷卻期、檔案與 webhook
- [x] M4 — 歷史走勢、文件。沒有第二個公開來源
- [x] v1.0 — 設定格式與 webhook 欄位定版、資料庫升級測試

用 2026-12-23 的真實估價頁核對過範例清單的 7 個零件，處理器、顯示卡、電源的挑選結果和另外寫的腳本一致。

還沒驗證或還沒做的：

- 估價頁是用指令取得的原始檔，還沒用各家瀏覽器「另存新檔」的檔案測過
- webhook 只用本機的假伺服器測過
- PyPI 還沒上架
