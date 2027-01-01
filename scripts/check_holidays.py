"""python3 scripts/check_holidays.py [--apply | --self-test]"""

import argparse
import json
import os
import re
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

import calc

ROOT = Path(__file__).resolve().parents[1]
API = "https://apis.data.go.kr/B090041/openapi/service/SpcdeInfoService/getRestDeInfo"
PUBLIC = "https://astro.kasi.re.kr/kor/life/post/calendarData?year="


def fetch(url):
    with urllib.request.urlopen(url, timeout=25) as response:
        return response.read(2_000_000).decode("utf-8")


def api_days(year, key, read=fetch):
    result = set()
    seen = 0
    total = None
    for page in range(1, 21):
        query = urllib.parse.urlencode(dict(serviceKey=key, solYear=year, numOfRows=100,
                                            pageNo=page, _type="json"))
        data = json.loads(read(API + "?" + query))["response"]
        if str(data["header"]["resultCode"]) not in ("00", "0000"):
            raise ValueError
        body = data["body"]
        count = int(body["totalCount"])
        if total not in (None, count) or int(body["pageNo"]) != page:
            raise ValueError
        total = count
        rows = body["items"]["item"]
        if isinstance(rows, dict):
            rows = [rows]
        for row in rows:
            raw = str(row["locdate"])
            if not re.fullmatch(str(year) + r"[0-9]{4}", raw) or row["isHoliday"] not in ("Y", "N"):
                raise ValueError
            day = date(year, int(raw[4:6]), int(raw[6:]))
            if row["isHoliday"] == "Y" and "임시공휴일" in re.sub(r"\s", "", row["dateName"]):
                result.add(day.isoformat())
        seen += len(rows)
        if seen == count and count > 0:
            return result
        if not rows or seen > count:
            break
    raise ValueError


def public_days(year, html):
    if f"{year}년 달력자료" not in html:
        raise ValueError
    section = html.split(">국경일과 공휴일</h2>", 1)[1].split("</table>", 1)[0]
    cells = [re.sub(r"\s+|<[^>]+>", "", s) for s in re.findall(r"<td[^>]*>(.*?)</td>", section, re.S)]
    if len(cells) < 20 or len(cells) % 2 or not {"설날", "추석"} <= set(cells):
        raise ValueError
    result = set()
    for name, value in zip(cells[::2], cells[1::2]):
        if "임시공휴일" not in name:
            continue
        match = re.fullmatch(r"(\d+)월(\d+)일\(([월화수목금토일])\)", value)
        if not match or "**" in name:
            raise ValueError
        day = date(year, int(match[1]), int(match[2]))
        if "월화수목금토일"[day.weekday()] != match[3]:
            raise ValueError
        result.add(day.isoformat())
    return result


def updated(source, web, days):
    # 외부 명칭을 코드에 삽입하지 않고 검증된 날짜만 두 계산기에 더한다.
    old = json.dumps(calc.EXTRA_DAYS, ensure_ascii=False, indent=4)
    old_web = json.dumps(list(calc.EXTRA_DAYS), indent=2)
    if source.count(old) != 1 or web.count(old_web) != 1:
        raise ValueError
    merged = dict(calc.EXTRA_DAYS)
    for day in days:
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError
        merged.setdefault(day, "임시공휴일")
    return (source.replace(old, json.dumps(merged, ensure_ascii=False, indent=4, sort_keys=True)),
            web.replace(old_web, json.dumps(sorted(merged), indent=2)))


def self_test():
    def fake(url):
        page = int(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["pageNo"][0])
        row = {"locdate": 20270210 if page == 1 else 20270405, "dateName": "임시 공휴일",
               "isHoliday": "Y" if page == 1 else "N"}
        return json.dumps({"response": {"header": {"resultCode": "00"}, "body":
                           {"pageNo": page, "totalCount": 2, "items": {"item": row}}}})

    days = api_days(2027, "test", fake)
    assert days == {"2027-02-10"}
    assert calc.weekday_before(date(2027, 2, 10), {date.fromisoformat(d) for d in days}) == date(2027, 2, 5)
    html = "2027년 달력자료<h2>국경일과 공휴일</h2>" + "<td>설날</td><td>추석</td>" * 10
    html += "<td>임시공휴일</td><td>2월 10일<br> (수)</td></table>"
    assert public_days(2027, html) == days
    for bad in ("", html.replace("(수)", "(화)"), html.replace("2027년", "2026년")):
        try:
            public_days(2027, bad)
        except (ValueError, IndexError):
            continue
        raise AssertionError
    a, b = updated(Path(calc.__file__).read_text(), (ROOT / "tools/guide.js").read_text(), days)
    assert all(d in a and d in b for d in set(calc.EXTRA_DAYS) | days)
    print("임시공휴일 검사 통과")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    key = os.getenv("KASI_SERVICE_KEY")
    years = sorted({int(day[:4]) for day in calc.EXTRA_DAYS})
    print("특일정보 API" if key else "공개 달력 보조 검사만 실행합니다. 임시공휴일이 누락될 수 있습니다.")
    try:
        found = set()
        for year in years:
            found.update(api_days(year, key) if key else public_days(year, fetch(PUBLIC + str(year))))
        paths = [Path(calc.__file__), ROOT / "tools/guide.js"]
        texts = [p.read_text(encoding="utf-8") for p in paths]
        changes = updated(*texts, found)
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise SystemExit("공휴일 조회 또는 형식 검사 실패. 기존 자료를 유지합니다.") from None
    print("조회 연도", *years)
    if texts == list(changes):
        print("추가할 임시공휴일이 없습니다.")
        return
    print("추가 후보", *sorted(found - calc.EXTRA_DAYS.keys()))
    if not args.apply:
        raise SystemExit(1)
    for path, text in zip(paths, changes):
        path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
