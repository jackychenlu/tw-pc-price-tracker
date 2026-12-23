# 接收 webhook

設定 `TW_PC_PRICE_WEBHOOK_SECRET` 之後，每個通知都有這個標頭：

```text
X-Tw-Pc-Price-Signature: sha256=<內容的 HMAC-SHA256，十六進位>
```

接收端**一定要驗證**，否則知道網址的人都能送假通知。要用收到的原始位元組計算，不要先解析 JSON 再轉回文字；比對要用固定時間的函式。

## Python

```python
import hashlib
import hmac
import os


def is_genuine(body: bytes, signature: str) -> bool:
    secret = os.environ["TW_PC_PRICE_WEBHOOK_SECRET"].encode()
    expected = "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.encode())
```

## Node.js

```js
import { createHmac, timingSafeEqual } from "node:crypto";

// body 是 Buffer。用 Express 的話，這個路徑要用 express.raw({ type: "application/json" })
export function isGenuine(body, signature = "") {
  const secret = process.env.TW_PC_PRICE_WEBHOOK_SECRET;
  const expected = Buffer.from("sha256=" + createHmac("sha256", secret).update(body).digest("hex"));
  const got = Buffer.from(signature);
  return got.length === expected.length && timingSafeEqual(got, expected);
}
```

不符合就回 `401`，不要處理內容。

## 重放

簽章只能證明內容沒被改過。有人攔到一則通知，可以原封不動再送一次。

- **用 https**，讓別人攔不到內容。用 `http://` 送到其他電腦時，程式會警告。
- **記住收過的簽章**，同一個簽章第二次出現就忽略。程式不會重送，所以不會誤擋。
- 內容的 `observed_at` 也在簽章範圍內，可以拒絕太舊的通知，例如超過 7 天。它是**價格的時間**，不是送出的時間：匯入舊檔案時會比較早，所以期限不要設太短。
