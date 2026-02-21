#!/usr/bin/env python3
"""
文部科学省 新学習指導要領 PDFダウンローダー

対象ページ:
  - 本文・解説一覧     https://www.mext.go.jp/a_menu/shotou/new-cs/1384661.htm
  - 小学校解説         https://www.mext.go.jp/a_menu/shotou/new-cs/1387014.htm
  - 中学校解説         https://www.mext.go.jp/a_menu/shotou/new-cs/1387016.htm
  - 高等学校解説       https://www.mext.go.jp/a_menu/shotou/new-cs/1407074.htm
"""

import os
import re
import time
import urllib.parse
from pathlib import Path

import requests
from bs4 import BeautifulSoup

# ─────────────────────────────────────────────
# 設定
# ─────────────────────────────────────────────

TARGET_PAGES = {
    "01_本文解説一覧": "https://www.mext.go.jp/a_menu/shotou/new-cs/1384661.htm",
    "02_小学校解説":   "https://www.mext.go.jp/a_menu/shotou/new-cs/1387014.htm",
    "03_中学校解説":   "https://www.mext.go.jp/a_menu/shotou/new-cs/1387016.htm",
    "04_高等学校解説": "https://www.mext.go.jp/a_menu/shotou/new-cs/1407074.htm",
}

OUTPUT_DIR = Path("mext_pdfs")
BASE_URL   = "https://www.mext.go.jp"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ja,en-US;q=0.7,en;q=0.3",
    "Referer": "https://www.mext.go.jp/",
}

DOWNLOAD_DELAY = 1.5   # サーバ負荷軽減のため各PDFの間に待機（秒）

# ─────────────────────────────────────────────
# ユーティリティ
# ─────────────────────────────────────────────

def sanitize_filename(name: str) -> str:
    """ファイル名に使えない文字を除去する。"""
    return re.sub(r'[\\/:*?"<>|]', "_", name).strip()


def resolve_url(href: str, page_url: str) -> str:
    """相対 URL を絶対 URL に変換する。"""
    return urllib.parse.urljoin(page_url, href)


def fetch_html(url: str, session: requests.Session) -> BeautifulSoup | None:
    """HTML を取得して BeautifulSoup オブジェクトを返す。"""
    try:
        resp = session.get(url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        resp.encoding = resp.apparent_encoding or "utf-8"
        return BeautifulSoup(resp.text, "html.parser")
    except requests.RequestException as e:
        print(f"  [ERROR] ページ取得失敗: {url}\n         {e}")
        return None


def extract_pdf_links(soup: BeautifulSoup, page_url: str) -> list[dict]:
    """
    ページ内の PDF リンクを抽出する。
    各エントリは {"url": str, "label": str} の辞書。
    """
    results = []
    seen_urls: set[str] = set()

    for a_tag in soup.find_all("a", href=True):
        href: str = a_tag["href"]
        if not href.lower().endswith(".pdf"):
            continue

        abs_url = resolve_url(href, page_url)
        if abs_url in seen_urls:
            continue
        seen_urls.add(abs_url)

        # リンクテキストをラベルとして使用（空の場合は URL のファイル名を使用）
        label = a_tag.get_text(strip=True) or Path(urllib.parse.urlparse(abs_url).path).name
        results.append({"url": abs_url, "label": label})

    return results


def download_pdf(url: str, dest_path: Path, session: requests.Session) -> bool:
    """PDF を dest_path にダウンロードする。成功すれば True を返す。"""
    if dest_path.exists():
        print(f"    [SKIP] 既存: {dest_path.name}")
        return True
    try:
        resp = session.get(url, headers=HEADERS, timeout=60, stream=True)
        resp.raise_for_status()
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        with dest_path.open("wb") as f:
            for chunk in resp.iter_content(chunk_size=65536):
                f.write(chunk)
        size_kb = dest_path.stat().st_size // 1024
        print(f"    [OK]   {dest_path.name}  ({size_kb} KB)")
        return True
    except requests.RequestException as e:
        print(f"    [ERROR] ダウンロード失敗: {url}\n           {e}")
        return False


# ─────────────────────────────────────────────
# メイン処理
# ─────────────────────────────────────────────

def main():
    session = requests.Session()
    session.headers.update(HEADERS)

    total_ok  = 0
    total_ng  = 0
    total_all = 0

    for folder_name, page_url in TARGET_PAGES.items():
        print(f"\n{'='*60}")
        print(f"  {folder_name}")
        print(f"  {page_url}")
        print(f"{'='*60}")

        soup = fetch_html(page_url, session)
        if soup is None:
            continue

        pdf_links = extract_pdf_links(soup, page_url)
        print(f"  → {len(pdf_links)} 件の PDF リンクを検出")

        folder = OUTPUT_DIR / folder_name
        folder.mkdir(parents=True, exist_ok=True)

        for i, entry in enumerate(pdf_links, 1):
            url   = entry["url"]
            label = sanitize_filename(entry["label"])
            # URL のファイル名部分を取得してサフィックスを保持
            url_filename = Path(urllib.parse.urlparse(url).path).name
            # ラベルを先頭に付けてファイル名を構成
            if label and label != url_filename:
                filename = f"{label}_{url_filename}"
            else:
                filename = url_filename
            # 長すぎるファイル名を切り詰め
            if len(filename) > 200:
                stem = filename[:190]
                filename = stem + ".pdf"

            dest = folder / filename
            print(f"  [{i:02d}/{len(pdf_links):02d}] {label}")
            ok = download_pdf(url, dest, session)
            if ok:
                total_ok += 1
            else:
                total_ng += 1
            total_all += 1
            time.sleep(DOWNLOAD_DELAY)

    print(f"\n{'='*60}")
    print(f"  完了: {total_ok}/{total_all} 件成功  {total_ng} 件失敗")
    print(f"  保存先: {OUTPUT_DIR.resolve()}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
