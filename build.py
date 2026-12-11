#!/usr/bin/env python3
"""Static site generator for spec_.check 規格比對中.

Pure Python 3 standard library. Reads content/*.md and outputs a ready-to-deploy
GitHub Pages site under docs/ using relative paths.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

# Placeholder base URL for canonical, Open Graph, JSON-LD, robots.txt, and sitemap.xml.
# Replace this before publishing and re-run `python3 build.py`.
BASE_URL = "https://baistiac.github.io/spec-blog"

BRAND_CODE = "spec_.check"
BRAND_ZH = "規格比對中"
SITE_NAME = f"{BRAND_CODE} {BRAND_ZH}"
SITE_TAGLINE = "用工程師 diff 思維整理 3C 官方規格與公開評測，不假裝實測、不藏分潤，只攤開規格與價格差異。"
SOCIAL_HANDLE = "@spec_.check"

# Verbatim required disclosure sentence (do not modify).
DISCLOSURE_TEXT = "本文內含分潤連結，透過連結購買我們可能獲得少量分潤，不影響你的價格"

SHOPPING_DOMAINS = {
    "coupa.ng",
    "joymall.co",
    "easyfun.biz",
    "ibestfun.net",
    "shoppingfun.co",
}

ROOT_DIR = Path(__file__).resolve().parent
CONTENT_DIR = ROOT_DIR / "content"
DOCS_DIR = ROOT_DIR / "docs"
ARTICLES_OUT_DIR = DOCS_DIR / "articles"


@dataclass
class Article:
    title: str
    description: str
    slug: str
    date: str
    body_md: str
    body_html: str


def full_url(rel_path: str) -> str:
    base = BASE_URL.rstrip("/")
    rel = rel_path.lstrip("/")
    if not rel:
        return f"{base}/"
    return f"{base}/{rel}"


def is_shopping_href(href: str) -> bool:
    stripped = href.strip()
    if re.fullmatch(r"\{\{[A-Z0-9_]+\}\}", stripped) or "{{COUPANG_LINK_" in stripped:
        return True
    parsed = urlparse(stripped)
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    return any(host == domain or host.endswith(f".{domain}") for domain in SHOPPING_DOMAINS)


def is_external_href(href: str) -> bool:
    parsed = urlparse(href.strip())
    return parsed.scheme in {"http", "https"}


def build_link_tag(label_html: str, href: str) -> str:
    raw_href = href.strip()
    escaped_href = html.escape(raw_href, quote=True)
    if is_shopping_href(raw_href):
        attrs = ' rel="sponsored nofollow noopener" target="_blank"'
    elif is_external_href(raw_href):
        attrs = ' rel="noopener nofollow" target="_blank"'
    else:
        attrs = ""
    return f'<a href="{escaped_href}"{attrs}>{label_html}</a>'


def render_inline(text: str) -> str:
    """Render inline Markdown: code spans, <br>, links, bold, and asterisk italic."""
    tokens: list[str] = []

    def stash(html_snippet: str) -> str:
        idx = len(tokens)
        tokens.append(html_snippet)
        return f"\x00TOK{idx}\x00"

    # 1. Inline code spans
    def replace_code(match: re.Match[str]) -> str:
        return stash(f"<code>{html.escape(match.group(1), quote=False)}</code>")

    work = re.sub(r"`([^`]+)`", replace_code, text)

    # 2. Explicit <br> tags (commonly used inside Markdown table cells)
    work = re.sub(r"<br\s*/?>", lambda _: stash("<br>"), work, flags=re.IGNORECASE)

    # 3. Markdown links [label](href)
    def replace_link(match: re.Match[str]) -> str:
        raw_label = match.group(1)
        raw_href = match.group(2)
        rendered_label = render_inline_text_only(raw_label)
        return stash(build_link_tag(rendered_label, raw_href))

    work = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", replace_link, work)

    # 4. Escape remaining text and apply emphasis
    work = render_inline_text_only(work)

    # 5. Restore stashed tokens (loop handles nested code tokens inside link labels)
    for _ in range(4):
        if "\x00TOK" not in work:
            break
        work = re.sub(r"\x00TOK(\d+)\x00", lambda m: tokens[int(m.group(1))], work)

    return work


def render_inline_text_only(text: str) -> str:
    escaped = html.escape(text, quote=False)
    # Bold: **text**
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    # Italic: *text* (deliberately avoid _text_ so identifiers like spec_.check stay intact)
    escaped = re.sub(r"(?<!\*)\*(?!\*)([^*]+?)(?<!\*)\*(?!\*)", r"<em>\1</em>", escaped)
    return escaped


def is_hr_line(line: str) -> bool:
    return bool(re.match(r"^\s*(?:(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,})$", line))


def is_heading_line(line: str) -> bool:
    return bool(re.match(r"^\s*#{1,6}\s+.+", line))


def is_blockquote_line(line: str) -> bool:
    return bool(re.match(r"^\s*>", line))


def is_ul_line(line: str) -> bool:
    return bool(re.match(r"^\s*[-*+]\s+.+", line))


def is_ol_line(line: str) -> bool:
    return bool(re.match(r"^\s*\d+\.\s+.+", line))


def is_table_sep_line(line: str) -> bool:
    stripped = line.strip()
    if "-" not in stripped:
        return False
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    cells = [c.strip() for c in stripped.split("|")]
    if not cells:
        return False
    return all(bool(re.fullmatch(r":?-{3,}:?", cell)) for cell in cells)


def is_table_start(lines: list[str], idx: int) -> bool:
    if idx + 1 >= len(lines):
        return False
    if "|" not in lines[idx]:
        return False
    return is_table_sep_line(lines[idx + 1])


def split_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", stripped)]


def render_markdown(md_text: str) -> str:
    """Convert supported Markdown subset to clean semantic HTML."""
    lines = md_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]

        # Skip blank lines
        if not line.strip():
            i += 1
            continue

        # Headings
        heading_match = re.match(r"^\s*(#{1,6})\s+(.+?)\s*#*\s*$", line)
        if heading_match:
            level = len(heading_match.group(1))
            content = render_inline(heading_match.group(2))
            out.append(f"<h{level}>{content}</h{level}>")
            i += 1
            continue

        # Horizontal rule
        if is_hr_line(line):
            out.append("<hr>")
            i += 1
            continue

        # Table
        if is_table_start(lines, i):
            headers = split_table_row(lines[i])
            i += 2  # skip header and separator
            body_rows: list[list[str]] = []
            while i < n and lines[i].strip() and "|" in lines[i]:
                body_rows.append(split_table_row(lines[i]))
                i += 1

            thead_cells = "".join(f"<th>{render_inline(cell)}</th>" for cell in headers)
            tbody_html_rows = []
            col_count = len(headers)
            for row in body_rows:
                padded = row + [""] * max(0, col_count - len(row))
                tds = "".join(
                    f"<td>{render_inline(cell)}</td>" for cell in padded[:col_count]
                )
                tbody_html_rows.append(f"<tr>{tds}</tr>")
            tbody_html = "\n".join(tbody_html_rows)
            out.append(
                '<div class="table-wrap">\n'
                "<table>\n"
                f"<thead><tr>{thead_cells}</tr></thead>\n"
                f"<tbody>\n{tbody_html}\n</tbody>\n"
                "</table>\n"
                "</div>"
            )
            continue

        # Blockquote
        if is_blockquote_line(line):
            quote_lines: list[str] = []
            while i < n and is_blockquote_line(lines[i]):
                quote_lines.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            inner_html = render_markdown("\n".join(quote_lines))
            out.append(f"<blockquote>\n{inner_html}\n</blockquote>")
            continue

        # Unordered list
        if is_ul_line(line):
            items: list[str] = []
            while i < n and is_ul_line(lines[i]):
                item_text = re.sub(r"^\s*[-*+]\s+", "", lines[i])
                items.append(f"<li>{render_inline(item_text)}</li>")
                i += 1
            out.append("<ul>\n" + "\n".join(items) + "\n</ul>")
            continue

        # Ordered list
        if is_ol_line(line):
            items = []
            while i < n and is_ol_line(lines[i]):
                item_text = re.sub(r"^\s*\d+\.\s+", "", lines[i])
                items.append(f"<li>{render_inline(item_text)}</li>")
                i += 1
            out.append("<ol>\n" + "\n".join(items) + "\n</ol>")
            continue

        # Paragraph
        para_lines: list[str] = []
        while (
            i < n
            and lines[i].strip()
            and not is_heading_line(lines[i])
            and not is_hr_line(lines[i])
            and not is_blockquote_line(lines[i])
            and not is_ul_line(lines[i])
            and not is_ol_line(lines[i])
            and not is_table_start(lines, i)
        ):
            para_lines.append(lines[i].strip())
            i += 1
        para_text = " ".join(para_lines)
        out.append(f"<p>{render_inline(para_text)}</p>")

    return "\n\n".join(out)


def parse_front_matter(raw_text: str, fallback_slug: str) -> tuple[dict[str, str], str]:
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    meta: dict[str, str] = {}
    body = normalized

    if normalized.startswith("---\n"):
        end_idx = normalized.find("\n---\n", 4)
        if end_idx != -1:
            fm_block = normalized[4:end_idx]
            body = normalized[end_idx + 5 :]
            for line in fm_block.split("\n"):
                stripped = line.strip()
                if not stripped or stripped.startswith("#") or ":" not in stripped:
                    continue
                key, val = stripped.split(":", 1)
                key = key.strip()
                val = val.strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in {'"', "'"}:
                    val = val[1:-1]
                meta[key] = val

    meta.setdefault("slug", fallback_slug)
    meta.setdefault("title", fallback_slug)
    meta.setdefault("description", SITE_TAGLINE)
    meta.setdefault("date", "")
    return meta, body.strip()


def preprocess_article_body(md_body: str, title: str) -> str:
    """Remove duplicate leading H1 and leading verbatim disclosure quote already shown by page chrome."""
    lines = md_body.split("\n")
    idx = 0
    n = len(lines)

    while idx < n and not lines[idx].strip():
        idx += 1

    # Strip leading H1 so the page has a single semantic <h1> in .article-header
    if idx < n:
        h1_match = re.match(r"^\s*#\s+(.+?)\s*#*\s*$", lines[idx])
        if h1_match and h1_match.group(1).strip() == title.strip():
            idx += 1
            while idx < n and not lines[idx].strip():
                idx += 1

    # Strip immediate duplicate disclosure blockquote (the site header banner already displays it prominently,
    # and the article footer displays it a second time).
    if idx < n and is_blockquote_line(lines[idx]):
        q_text = re.sub(r"^\s*>\s?", "", lines[idx]).strip()
        if q_text == DISCLOSURE_TEXT:
            idx += 1
            while idx < n and not lines[idx].strip():
                idx += 1

    return "\n".join(lines[idx:])


def load_articles() -> list[Article]:
    articles: list[Article] = []
    for md_path in sorted(CONTENT_DIR.glob("*.md")):
        raw = md_path.read_text(encoding="utf-8")
        meta, body = parse_front_matter(raw, fallback_slug=md_path.stem)
        cleaned_body = preprocess_article_body(body, meta["title"])
        body_html = render_markdown(cleaned_body)
        articles.append(
            Article(
                title=meta["title"],
                description=meta["description"],
                slug=meta["slug"],
                date=meta["date"],
                body_md=cleaned_body,
                body_html=body_html,
            )
        )
    articles.sort(key=lambda a: (a.date, a.slug), reverse=True)
    return articles


def render_layout(
    *,
    page_title: str,
    description: str,
    canonical_rel: str,
    rel_prefix: str,
    active_nav: str,
    main_html: str,
    og_type: str = "website",
    extra_head_html: str = "",
) -> str:
    canonical_url = full_url(canonical_rel)
    home_href = f"{rel_prefix}index.html"
    disclosure_href = f"{rel_prefix}disclosure.html"
    about_href = f"{rel_prefix}about.html"
    css_href = f"{rel_prefix}style.css"
    icon_href = f"{rel_prefix}favicon.svg"

    def nav_link(href: str, label: str, key: str) -> str:
        current = ' aria-current="page"' if active_nav == key else ""
        return f'<a href="{href}"{current}>{label}</a>'

    esc_title = html.escape(page_title, quote=True)
    esc_desc = html.escape(description, quote=True)
    esc_site_name = html.escape(SITE_NAME, quote=True)
    esc_canonical = html.escape(canonical_url, quote=True)

    return f"""<!DOCTYPE html>
<html lang="zh-Hant-TW">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc_title}</title>
  <meta name="description" content="{esc_desc}">
  <link rel="canonical" href="{esc_canonical}">
  <meta property="og:type" content="{og_type}">
  <meta property="og:site_name" content="{esc_site_name}">
  <meta property="og:title" content="{esc_title}">
  <meta property="og:description" content="{esc_desc}">
  <meta property="og:url" content="{esc_canonical}">
  <meta property="og:locale" content="zh_TW">
  <link rel="icon" href="{icon_href}" type="image/svg+xml">
  <link rel="stylesheet" href="{css_href}">{extra_head_html}
</head>
<body>
  <header class="site-header">
    <div class="container site-header-inner">
      <a class="site-brand" href="{home_href}">
        <span class="brand-code">{BRAND_CODE}</span>
        <span class="brand-zh">{BRAND_ZH}</span>
      </a>
      <nav class="site-nav" aria-label="主導覽">
        {nav_link(home_href, "首頁", "home")}
        {nav_link(disclosure_href, "分潤揭露", "disclosure")}
        {nav_link(about_href, "關於", "about")}
      </nav>
    </div>
  </header>

  <aside class="disclosure-banner" aria-label="分潤揭露聲明">
    <div class="container disclosure-banner-inner">
      <span class="disclosure-tag">分潤揭露</span>
      <p>{DISCLOSURE_TEXT}</p>
    </div>
  </aside>

  <main class="site-main">
    <div class="container">
{main_html}
    </div>
  </main>

  <footer class="site-footer">
    <div class="container site-footer-inner">
      <p>{SITE_NAME} · Threads / IG：{SOCIAL_HANDLE}</p>
      <div class="footer-links">
        <a href="{home_href}">首頁</a>
        <a href="{disclosure_href}">分潤揭露</a>
        <a href="{about_href}">關於</a>
      </div>
    </div>
  </footer>
</body>
</html>
"""


def build_index_page(articles: list[Article]) -> str:
    items_html: list[str] = []
    for article in articles:
        href = f"articles/{article.slug}.html"
        date_html = (
            f'<time datetime="{html.escape(article.date, quote=True)}">{html.escape(article.date)}</time>'
            if article.date
            else ""
        )
        items_html.append(
            f"""        <li class="post-card">
          <div class="post-meta">{date_html}</div>
          <h2><a href="{html.escape(href, quote=True)}">{html.escape(article.title)}</a></h2>
          <p class="post-desc">{html.escape(article.description)}</p>
        </li>"""
        )

    main_html = f"""      <section class="hero">
        <h1>{SITE_NAME}</h1>
        <p class="hero-lead">{html.escape(SITE_TAGLINE)}</p>
      </section>

      <section aria-labelledby="latest-articles">
        <h2 id="latest-articles" class="section-heading">規格比較文章</h2>
        <ul class="post-list">
{chr(10).join(items_html)}
        </ul>
      </section>"""

    return render_layout(
        page_title=SITE_NAME,
        description=SITE_TAGLINE,
        canonical_rel="",
        rel_prefix="",
        active_nav="home",
        main_html=main_html,
    )


def build_article_page(article: Article) -> str:
    canonical_rel = f"articles/{article.slug}.html"
    canonical_url = full_url(canonical_rel)

    json_ld_obj = {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": article.title,
        "description": article.description,
        "datePublished": article.date,
        "inLanguage": "zh-Hant-TW",
        "mainEntityOfPage": {
            "@type": "WebPage",
            "@id": canonical_url,
        },
        "author": {
            "@type": "Organization",
            "name": SITE_NAME,
            "url": full_url("about.html"),
        },
        "publisher": {
            "@type": "Organization",
            "name": SITE_NAME,
            "url": full_url(""),
        },
    }
    json_ld_str = json.dumps(json_ld_obj, ensure_ascii=False, indent=2).replace(
        "</", "<\\/"
    )
    extra_head = ""
    if article.date:
        extra_head += f'\n  <meta property="article:published_time" content="{html.escape(article.date, quote=True)}">'
    extra_head += f'\n  <script type="application/ld+json">\n{json_ld_str}\n  </script>'

    date_html = (
        f'<time datetime="{html.escape(article.date, quote=True)}">發布日期：{html.escape(article.date)}</time>'
        if article.date
        else ""
    )

    main_html = f"""      <article class="page-card prose">
        <header class="article-header">
          <h1>{html.escape(article.title)}</h1>
          <div class="post-meta">
            {date_html}
            <span>整理：{BRAND_CODE}</span>
          </div>
        </header>

{article.body_html}

        <aside class="disclosure-box" aria-label="文末分潤揭露">
          <p><strong>分潤揭露：</strong>{DISCLOSURE_TEXT}</p>
          <p class="disclosure-more">想了解我們的聯盟合作與整理原則，請參閱 <a href="../disclosure.html">分潤揭露說明</a>。</p>
        </aside>

        <nav class="back-nav" aria-label="文章導覽">
          <a href="../index.html">← 回到首頁文章列表</a>
        </nav>
      </article>"""

    return render_layout(
        page_title=f"{article.title} | {SITE_NAME}",
        description=article.description,
        canonical_rel=canonical_rel,
        rel_prefix="../",
        active_nav="",
        main_html=main_html,
        og_type="article",
        extra_head_html=extra_head,
    )


def build_disclosure_page() -> str:
    description = f"{SITE_NAME} 的聯盟行銷分潤揭露、無實測聲明、價格查核、評測引用與內容更正原則。"
    main_html = f"""      <article class="page-card prose">
        <header class="article-header">
          <h1>分潤揭露與內容原則</h1>
          <div class="post-meta">
            <span>{SITE_NAME}</span>
          </div>
        </header>

        <p>為了讓每位讀者都能清楚知道本站如何運作、文章資料從哪裡來，以及點擊購買連結代表什麼，我們把所有規則一次攤開說明。</p>

        <h2>一、聯盟行銷與分潤機制</h2>
        <ul>
          <li>本站參與 <strong>酷澎 Coupang Partners</strong> 與 <strong>iChannels（樂天市場）</strong> 等聯盟行銷計畫。</li>
          <li>當你點擊本站標示之購物連結並完成購買時，我們可能獲得少量分潤，<strong>這不會增加你的購買金額，也不影響任何折扣或權益</strong>。</li>
          <li>本站所有購物與分潤連結皆加上 <code>rel="sponsored nofollow noopener"</code> 屬性。</li>
          <li>依聯盟計畫規範與本站原則，我們<strong>不公開、不討論任何佣金比例</strong>。</li>
        </ul>

        <h2>二、不收廠商贈品、不假裝實測</h2>
        <ul>
          <li><strong>不收受廠商贈品或付費業配</strong>：本站內容不接受品牌贊助或審稿，挑選比較的型號以規格差異與常見選購問題為出發點。</li>
          <li><strong>沒有實測過商品</strong>：本站沒有實際購入、拆箱或上手測試文章中提到的任何 3C 產品。我們不對握持手感、配戴舒適度或個人主觀聽感做虛構描述。</li>
        </ul>

        <h2>三、規格、價格與評測引用原則</h2>
        <ul>
          <li><strong>官方規格優先</strong>：所有規格欄位皆逐項對照品牌官方支援頁、產品頁或用戶指南。官方未列出的欄位會如實註記「官方未列」；官方不同頁面數據不一致時亦會直接說明，不自行腦補。</li>
          <li><strong>價格隨時會變動</strong>：文章內的通路價格皆為人工查價紀錄並標註查價時間，實際售價、第三方賣家狀態與優惠券領取條件隨時可能調整，請一律以商品頁與結帳頁為準。</li>
          <li><strong>公開評測標註出處</strong>：若文章補充了第三方公開媒體或機構的評測結果，皆會明確標註來源名稱與原始出處連結，並清楚區分「官方宣稱」與「第三方實測」。</li>
        </ul>

        <h2>四、內容更正原則</h2>
        <p>規格表偶爾會隨官方改版更新，人工查核也可能出現疏漏。若發現任何欄位與官方文件不符、連結失效或數據勘誤，我們在重新比對官方原始資料後會儘速修正，並維持誠實透明的紀錄方式。如果你在閱讀時發現需要核對的地方，歡迎透過 Threads / IG（<code>{SOCIAL_HANDLE}</code>）告知我們。</p>

        <nav class="back-nav" aria-label="頁面導覽">
          <a href="index.html">← 回到首頁</a>
        </nav>
      </article>"""

    return render_layout(
        page_title=f"分潤揭露 | {SITE_NAME}",
        description=description,
        canonical_rel="disclosure.html",
        rel_prefix="",
        active_nav="disclosure",
        main_html=main_html,
    )


def build_about_page() -> str:
    description = f"認識 {SITE_NAME}：用工程師 diff 思維整理 3C 官方規格與公開評測，沒有實測就不假裝實測。"
    main_html = f"""      <article class="page-card prose">
        <header class="article-header">
          <h1>關於 {SITE_NAME}</h1>
          <div class="post-meta">
            <span>Threads / IG：{SOCIAL_HANDLE}</span>
          </div>
        </header>

        <p><strong>{SITE_NAME}</strong> 是一個專注於 3C 產品規格比較的靜態整理站。面對同一系列長得很像、型號只差幾個英文字母的滑鼠、耳機與周邊，我們的做法很單純：把各品牌官方規格表攤開來做一次 <code>diff</code>。</p>

        <h2>我們怎麼整理每一篇文章</h2>
        <ul>
          <li><strong>只看白紙黑字</strong>：所有規格欄位逐項核對品牌官方支援文件、產品頁與使用手冊；官方沒寫的項目直接標註未列，不靠猜測補齊。</li>
          <li><strong>交叉對照公開評測</strong>：遇到光看規格表看不出全貌的項目（例如降噪表現或音色傾向），會整理具名且可查證的第三方公開評測，並把不同評測的分歧一併寫出來。</li>
          <li><strong>沒有實測，就不假裝實測</strong>：本站不寫虛構的開箱心得或主觀手感形容，也不收廠商贈品。該寫規格差異就寫規格差異，把判斷權留給讀者。</li>
          <li><strong>把選擇條件寫成決策樹</strong>：少一點行銷修辭，多一點清楚的「適合誰／不適合誰」，幫你在合理預算內快速收斂清單。</li>
        </ul>

        <h2>透明與聯繫</h2>
        <p>本站透過聯盟行銷分潤維持運作，詳細原則都寫在 <a href="disclosure.html">分潤揭露</a> 頁面。如果想看更多簡短版規格 diff 或回報勘誤，歡迎追蹤我們的 Threads / IG：<code>{SOCIAL_HANDLE}</code>。</p>

        <nav class="back-nav" aria-label="頁面導覽">
          <a href="index.html">← 回到首頁</a>
        </nav>
      </article>"""

    return render_layout(
        page_title=f"關於 | {SITE_NAME}",
        description=description,
        canonical_rel="about.html",
        rel_prefix="",
        active_nav="about",
        main_html=main_html,
    )


def build_sitemap(articles: list[Article]) -> str:
    latest_date = max((a.date for a in articles if a.date), default="")
    entries: list[tuple[str, str]] = [
        (full_url(""), latest_date),
        (full_url("disclosure.html"), latest_date),
        (full_url("about.html"), latest_date),
    ]
    for article in articles:
        entries.append((full_url(f"articles/{article.slug}.html"), article.date))

    url_nodes: list[str] = []
    for loc, lastmod in entries:
        lastmod_tag = f"\n    <lastmod>{html.escape(lastmod)}</lastmod>" if lastmod else ""
        url_nodes.append(f"  <url>\n    <loc>{html.escape(loc)}</loc>{lastmod_tag}\n  </url>")

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(url_nodes)
        + "\n</urlset>\n"
    )


def build_robots_txt() -> str:
    return f"User-agent: *\nAllow: /\n\nSitemap: {full_url('sitemap.xml')}\n"


def main() -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    ARTICLES_OUT_DIR.mkdir(parents=True, exist_ok=True)

    articles = load_articles()

    # Remove stale generated article HTML files if any
    expected_article_files = {f"{a.slug}.html" for a in articles}
    for existing in ARTICLES_OUT_DIR.glob("*.html"):
        if existing.name not in expected_article_files:
            existing.unlink()

    (DOCS_DIR / "index.html").write_text(build_index_page(articles), encoding="utf-8")
    (DOCS_DIR / "disclosure.html").write_text(build_disclosure_page(), encoding="utf-8")
    (DOCS_DIR / "about.html").write_text(build_about_page(), encoding="utf-8")

    for article in articles:
        out_path = ARTICLES_OUT_DIR / f"{article.slug}.html"
        out_path.write_text(build_article_page(article), encoding="utf-8")

    (DOCS_DIR / "sitemap.xml").write_text(build_sitemap(articles), encoding="utf-8")
    (DOCS_DIR / "robots.txt").write_text(build_robots_txt(), encoding="utf-8")
    (DOCS_DIR / ".nojekyll").write_text("", encoding="utf-8")

    print(f"Built {len(articles)} articles into {DOCS_DIR}")


if __name__ == "__main__":
    main()
