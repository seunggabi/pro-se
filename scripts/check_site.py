"""python3 scripts/check_site.py http://127.0.0.1:8870/ [https://pro-se.seunggabi.com/]"""

import argparse
import os
import sys
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import Error, sync_playwright


def root_url(raw):
    invalid = argparse.ArgumentTypeError("로그인 정보나 쿼리가 없는 사이트 루트 주소를 쓰세요.")
    try:
        url = urlsplit(raw)
    except ValueError:
        raise invalid from None
    if (url.scheme not in ("http", "https") or not url.hostname
            or url.username is not None or url.query or url.fragment):
        raise invalid
    return raw.rstrip("/") + "/"


def fit(page, label):
    overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
    if overflow > 0:
        raise ValueError(f"{label} 화면 가로 넘침 {overflow}px")


def inspect(browser, root, width):
    context = browser.new_context(viewport={"width": width, "height": 900}, service_workers="block")
    context.route("**/*", lambda r: r.continue_() if r.request.method in ("GET", "HEAD") else r.abort())
    try:
        page = context.new_page()
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        for path in ("", "tools/"):
            response = page.goto(urljoin(root, path), timeout=30000)
            if not response or not response.ok:
                raise ValueError(f"{path or '/'} HTTP {response.status if response else '응답 없음'}")
            page.locator("h1").first.wait_for()
            fit(page, path or "/")
            if not path:
                page.locator('a[href*="tools/"]').first.wait_for()
        for tab in ("guide", "calc", "draft", "tasks"):
            page.locator(f'nav a[href="#{tab}"]').click()
            page.locator(f"#{tab}").wait_for()
            if tab == "guide":
                page.select_option("#route", "loan")
                page.locator("#links a").first.wait_for()
            if tab == "calc":
                for field, data in (("amount", "1000000"), ("start", "2026-01-01"),
                                    ("end", "2026-03-14"), ("rate", "4.1")):
                    page.fill("#" + field, data)
                page.click("#calculator button")
                if "8,200원" not in page.inner_text("#result"):
                    raise ValueError("이자 예제 결과 불일치")
            fit(page, tab)
        if errors:
            raise ValueError(errors[0])
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser(description="첫 화면과 사건 준비 도구를 읽기 전용으로 확인합니다.")
    parser.add_argument("urls", nargs="+", type=root_url)
    args = parser.parse_args()
    failed = False
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv("CHROME_CHANNEL", "chrome"), headless=True)
        for root in args.urls:
            for width in (375, 1440):
                try:
                    inspect(browser, root, width)
                except (Error, ValueError) as exc:
                    print(f"실패 {root} {width}px {exc}")
                    failed = True
                else:
                    print(f"통과 {root} {width}px")
        browser.close()
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
