"""저장소 루트에서 Playwright와 Chromium을 설치한 뒤 python3 scripts/check_tools.py"""
import datetime
import json
import os
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from playwright.sync_api import sync_playwright

import calc
import check_repo

CASES = json.loads(Path(__file__).with_name("calc_cases.json").read_text(encoding="utf-8"))


def run(pw, address):
    b = pw.chromium.launch(channel=os.getenv("CHROME_CHANNEL"), headless=True)
    p = b.new_page(viewport={"width": 375, "height": 820})
    p.set_default_timeout(3500)
    errors = []
    net = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.on("request", lambda r: net.append(r.url))
    p.goto(address, wait_until="networkidle")

    net.clear()

    def fit():
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")

    def tab(name):
        p.click('nav a[href="#' + name + '"]')
        p.wait_for_selector("#" + name + ":visible")
        fit()

    def links():
        for url in p.locator("a").evaluate_all("els=>els.map(e=>e.href)"):
            u = urlsplit(url)
            path = unquote(u.path).lstrip("/")
            if not path or path.startswith("tools/"):
                continue
            md = Path(path).with_suffix(".md")
            assert md.is_file(), url
            if u.fragment:
                assert unquote(u.fragment) in check_repo.anchors(md.read_text()), url

    for r in ["loan", "rent", "defense", "fraud", "debt", "other", "notice"]:
        p.select_option("#route", r)
        links()
        fit()
    for k in ["claim", "order", "notice"]:
        p.select_option("#paper", k)
        links()
    tab("tasks")
    p.locator("#items input").first.check()
    assert p.inner_text("#score").startswith("1 /")
    tab("guide")
    p.select_option("#route", "loan")
    tab("tasks")
    assert p.inner_text("#score").startswith("0 /")
    tab("calc")

    def go():
        p.click("#calculator button")
        return p.inner_text("#result")

    for case in CASES["interest"]:
        p.fill("#amount", f"{case['principal']:,}")
        for field in ("start", "end", "rate"):
            p.fill("#" + field, case[field])
        result = " ".join(go().split())
        assert result == f"{case['days']}일 동안의 이자 {case['won']:,}원", (case, result)
    p.fill("#start", "2026-01-01")
    p.fill("#end", "2025-02-01")
    assert "빠를" in go()
    p.select_option("#mode", "stamp")
    for case in CASES["stamps"]:
        p.fill("#amount", str(case["amount"]))
        result = go()
        expected = [f"{k} · 종이 {v:,}원 / 전자 {e:,}원" for k, (v, e) in case["expected"].items()]
        assert result.splitlines() == expected, (case, result)
    p.select_option("#mode", "cost")
    p.fill("#amount", "20000000")
    for kind, people, court, paper, electronic in CASES["cost"]:
        p.select_option("#court", court)
        p.select_option("#kind", kind)
        p.fill("#people", str(people))
        result = go().splitlines()
        assert [row.split(" = ")[-1] for row in result] == [f"{total:,}원" for total in (paper, electronic)], result
        fit()
    p.select_option("#kind", "일반")
    assert "시·군법원" in go()
    p.select_option("#mode", "period")
    assert sorted(calc.EXTRA_DAYS) == p.evaluate("Array.from(extraDays).sort()")
    for d, n, u in [
        ("2026-09-30", 3, "개월"),
        ("2026-01-31", 3, "개월"),
        ("2024-01-30", 1, "개월"),
        ("2026-11-29", 3, "개월"),
        ("2026-12-14", 2, "주"),
        ("2026-12-14", 60, "일"),
    ]:
        p.fill("#start", d)
        p.fill("#count", str(n))
        p.select_option("#unit", u)
        assert str(calc.deadline(datetime.date.fromisoformat(d), str(n) + u)) in go()
    for start, n, unit, closed, last, prep in CASES["period"]:
        p.fill("#start", start)
        p.fill("#count", str(n))
        p.select_option("#unit", unit)
        p.fill("#closed", closed)
        result = go().splitlines()
        assert last in result[0] and (prep or "평일이 없습니다") in result[1], result
    p.select_option("#unit", "일")
    p.fill("#start", "2026-12-28")
    p.fill("#count", "7")
    p.fill("#closed", "2027-01-01, 2027-01-04")
    result = go()
    assert "2027-01-04" in result and "2026-12-31" in result
    p.fill("#closed", "2027-02-29")
    assert not p.inner_text("#result") and "실제 날짜" in go()
    p.fill("#closed", "")
    p.fill("#start", "2027-01-01")
    p.fill("#count", "2")
    assert "평일이 없습니다" in go()
    tab("draft")
    for token in ("[이름]", "[날짜]", "[금액]", "예납 송달료 [ 금액 ]원", "[번호]", "[주소]", "[법원 이름]"):
        draft = "[민법 제1조] [증거 1] [갑 제1호증]\n" + token
        p.fill("#text", draft)
        p.click("#check")
        assert p.inner_text("#findings") == "2행 · 서식에 남은 입력 항목 확인"
        assert p.input_value("#text") == draft
    labels = ["성명", "통수", "첨부할 자료명", "사건번호", "연도", "월", "일", "법원  이름", "자료 이름"]
    options = ["인정 / 부인 / 모름", "유/무", "원고 /피고", "있음/ 없음", "취소 / ○일 정지"]
    citations = "[별지] [별지 1] [민법 제1조 / 제2조] [갑 제1호증 / 을 제1호증] [인정] [1] [V]"
    draft = "\n".join([citations] + [f"[{label}]" for label in labels + options])
    p.fill("#text", draft)
    p.click("#check")
    messages = ["서식에 남은 입력 항목 확인"] * len(labels) + ["여러 보기 중 해당하는 내용만 남기세요"] * len(options)
    assert p.inner_text("#findings").splitlines() == [f"{i}행 · {msg}" for i, msg in enumerate(messages, 2)]
    assert p.input_value("#text") == draft and not net
    suffix = "[성명][성명][유/무][알면]"
    draft = "[" * (100000 - len(suffix)) + suffix
    p.fill("#text", draft)
    p.click("#check")
    assert p.inner_text("#findings") == (
        "1행 · 서식에 남은 입력 항목 확인, 여러 보기 중 해당하는 내용만 남기세요, 선택 입력 항목 확인"
    )
    assert p.input_value("#text") == draft and not net
    p.fill("#text", "[기각된 경우만] [항고한 경우만] [기관명과 항고 사건번호]")
    p.click("#check")
    assert p.inner_text("#findings") == "1행 · 서식에 남은 입력 항목 확인, 선택 입력 항목 확인"
    draft = "피고 [ 알면 ]\n신청인 김갑동 (서명)\n이을순에 대한 신청\n김병순 [주소]\n[별지 1]"
    p.fill("#text", draft)
    p.click("#check")
    assert p.inner_text("#findings").splitlines() == [
        "1행 · 선택 입력 항목 확인",
        "2행 · 서식 예시와 같은 이름 확인",
        "3행 · 서식 예시와 같은 이름 확인",
        "4행 · 서식에 남은 입력 항목 확인, 서식 예시와 같은 이름 확인",
    ]
    assert p.input_value("#text") == draft and not net
    p.fill(
        "#text", "[ ]\n2026-02-29\n2024년 2월 29일\nsample@example.invalid\n010-0000-0000\n000000-1000000"
    )
    p.click("#check")
    out = p.inner_text("#findings")
    assert "3행" not in out and all(str(i) + "행" in out for i in [1, 2, 4, 5, 6]), out
    p.click("#mask")
    assert p.input_value("#text").count("[가림]") == 3
    p.fill("#text", "900101 – 1234567\n900101  -  1234567\n900101\n1234567")
    p.click("#mask")
    assert p.input_value("#text") == "[가림]\n[가림]\n900101\n1234567"
    p.click("#clear")
    assert not p.input_value("#text")
    p.fill("#text", "x" * 100001)
    for button in ["#check", "#mask"]:
        p.click(button)
        assert "10만 자" in p.inner_text("#findings") and len(p.input_value("#text")) == 100001
    tab("calc")
    p.select_option("#mode", "stamp")
    p.fill("#amount", "1" * 19)
    assert "18자리" in go()
    p.select_option("#mode", "period")
    p.fill("#count", "1" * 6)
    assert "5자리" in go()
    assert not net, net
    tab("draft")
    p.fill("#text", "draft")
    p.reload()
    assert p.input_value("#text") == ""
    for width in [320, 1280]:
        p.set_viewport_size({"width": width, "height": 900})
        for section in ["guide", "calc", "draft", "tasks"]:
            tab(section)
    assert (
        not errors
        and [url for url in net if urlsplit(url).path not in ["/", "/style.css", "/guide.js"]] == []
    ), (errors, net)
    print("browser PASS")
    b.close()


if __name__ == "__main__":
    handler = partial(SimpleHTTPRequestHandler, directory="tools")
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as httpd:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as playwright:
                run(playwright, f"http://127.0.0.1:{httpd.server_port}/")
        finally:
            httpd.shutdown()
