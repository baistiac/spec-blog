# spec_.check 規格比對中

[spec_.check 規格比對中](https://baistiac.github.io/spec-blog/) 是使用 GitHub Pages 部署的靜態 3C 規格比較部落格，以官方規格表與可查證的公開評測資料為基礎，整理產品差異與選購建議。

## 專案結構

- `content/`：Markdown 文章原始檔
- `build.py`：純 Python 3 標準函式庫編寫的靜態網站建置腳本
- `docs/`：GitHub Pages 實際對外發布的靜態網站目錄

## 重建網站

在專案根目錄執行以下指令，即可依 `content/*.md` 重新產生 `docs/` 內的 HTML、`sitemap.xml` 與 `robots.txt`：

```bash
python3 build.py
```

## 分潤揭露與內容原則

本站參與聯盟行銷計畫，透過站內購物連結購買商品時本站可能獲得少量分潤，且不影響購買價格；本站沒有實測過文章中的任何商品，也不收受廠商贈品。完整說明請參閱：[分潤揭露頁](https://baistiac.github.io/spec-blog/disclosure.html)。
