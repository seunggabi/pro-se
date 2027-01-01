"""인지액, 지연손해금, 일부 갚은 뒤 남은 원금, 기한을 계산한다. 표준 라이브러리만 쓴다.

  py scripts/calc.py 인지 20000000
  py scripts/calc.py 이자 3000000 2026-01-10 2026-12-25 5
  py scripts/calc.py 충당 5000000 2019-07-01 2019-12-31 5 갚음 2019-12-20 3000000
  py scripts/calc.py 충당 5000000 2026-01-10 2026-12-25 5 이율 2026-11-02 12
  py scripts/calc.py 비용 20000000 소액 2 지법
  py scripts/calc.py 기한 2026-12-14 2주 기한.ics

충당: 갚은 돈을 이자에 먼저, 남으면 원금에 채운다(민법 제479조). 갚음과 이율은 여러 번 쓸 수 있다.
  이율 뒤의 날짜는 새 이율을 처음 쓰는 날이다(소장을 송달받은 날의 다음 날 등).
  빚이 여럿이거나, 순서를 따로 합의했거나, 물어 줄 비용이 있으면 맞지 않는다.
기한: 받은 날은 빼고 센다(민법 제157조, 제160조). 7일, 2주, 3개월처럼 적는다. 준비일에 제외할 휴무일은 --휴무일 2027-01-01,2027-01-04처럼 끝에 적는다.
  끝에 파일 이름을 적으면 휴대전화 달력에 넣을 파일을 만든다.

인지액: 민사소송 등 인지법 제2조(소장), 제3조(항소 1.5배, 상고 2배),
제7조(지급명령 10분의 1), 제16조(전자 제출 10분의 9).
비용: 소액·일반·지급명령·항소 중 하나, 본인을 포함한 전체 당사자 수, 지법 또는 시군을 적는다.
인도·등기 사건의 소송목적의 값은 계산하지 않는다. 납부 화면의 금액을 따른다.
결과는 참고용이다. 내기 전에 법원 납부 화면과 대조한다.
"""
import re
import sys
from datetime import date, timedelta
from fractions import Fraction


def floor100(x):
    # 제2조 제2항: 1천원 미만이면 1천원, 1천원 이상이면 100원 미만 버림
    return 1000 if x < 1000 else int(x) // 100 * 100


def stamp_raw(v):
    if v < 10_000_000:
        return v * 50 / 10000
    if v < 100_000_000:
        return v * 45 / 10000 + 5_000
    if v < 1_000_000_000:
        return v * 40 / 10000 + 55_000
    return v * 35 / 10000 + 555_000


def stamps(v):
    if v <= 0:
        raise SystemExit("금액은 0보다 커야 합니다.")
    base = stamp_raw(Fraction(v))
    # ponytail: 배수 적용 뒤 끝수 처리 순서는 조문에 명시가 없다. 납부 화면과 다르면 화면이 맞다.
    rows = {"소장": base, "지급명령": base / 10, "항소장": base * Fraction(3, 2), "상고장": base * 2}
    # 전자 제출은 종이 인지액의 9/10, 100원 미만 버림(1,000원이면 900원). docs/civil/01 의 표와 같은 방법.
    return {k: (floor100(x), floor100(x) * 9 // 1000 * 100) for k, x in rows.items()}


def filing_cost(amount, kind, people, court):
    rounds = {"지법": {"소액": 10, "일반": 15, "지급명령": 6, "항소": 12},
              "시군": {"소액": 3, "지급명령": 1}}.get(court, {}).get(kind)
    if not rounds or not 2 <= people <= 9999:
        raise SystemExit("법원과 사건 유형을 확인하고 전체 당사자 수를 2~9999명으로 적으세요.")
    if kind == "소액" and amount > 30_000_000:
        raise SystemExit("소액사건의 소가가 3천만원을 넘습니다. 사건 유형을 확인하세요.")
    stamp = stamps(amount)[{"지급명령": "지급명령", "항소": "항소장"}.get(kind, "소장")]
    rows = []
    for electronic, fee in enumerate(stamp):
        count = people - int(electronic and rounds > 6)
        service = 5640 * count * rounds
        rows.append((fee, count, rounds, service, fee + service))
    return rows


def interest(principal, start, end, rate):
    # 시작일과 끝 날을 모두 넣어 센다. 연 365일 기준(윤년 처리는 법원마다 다를 수 있다).
    if start > end:
        raise SystemExit("끝 날은 시작일보다 빠를 수 없습니다.")
    rate = Fraction(str(rate))
    if principal <= 0 or rate < 0:
        raise SystemExit("금액은 0보다 커야 하고 이율은 0 이상이어야 합니다.")
    days = (end - start).days + 1
    return days, int(principal * rate / 100 * days / 365)


def ledger(principal, start, end, rate, paid=(), rates=()):
    """기간마다 이율을 달리해 이자를 쌓고, 갚은 날까지의 이자부터 채운다. (줄들, 남은 이자, 남은 원금)"""
    if start > end or any(not start <= d <= end for d, _ in [*paid, *rates]):
        raise SystemExit("날짜를 확인하세요. 갚은 날과 이율이 바뀌는 날은 시작일과 끝 날 사이여야 합니다.")
    if principal <= 0 or rate < 0 or any(won <= 0 for _, won in paid) or any(r < 0 for _, r in rates):
        raise SystemExit("금액은 0보다 커야 하고 이율은 0 이상이어야 합니다.")
    rows, owed, day, rate = [], Fraction(0), start, Fraction(str(rate))
    # 갚은 날까지는 옛 원금으로 센다. 이율은 바뀌는 날의 전날까지 옛 이율로 센다
    events = sorted([(d, 1, won) for d, won in paid] + [(d - timedelta(1), 0, Fraction(str(r))) for d, r in rates] + [(end, 2, 0)])
    for last, kind, value in events:
        days = (last - day).days + 1
        if days > 0:
            owed += principal * rate / 100 * days / 365
            rows.append(f"{day} ~ {last} {days}일, 원금 {principal:,}원, 연 {float(rate):g}%")
            day = last + timedelta(1)
        if kind == 0:
            rate = value
        elif kind == 1:
            due = int(owed)
            to_interest = min(value, due)
            to_principal = min(value - to_interest, principal)
            principal -= to_principal
            owed = Fraction(due - to_interest)
            rows.append(f"  {last} 갚은 돈 {value:,}원: 이자 {to_interest:,}원, 원금 {to_principal:,}원에 채움. 남은 원금 {principal:,}원")
            if value > to_interest + to_principal:
                rows.append(f"  더 낸 돈 {value - to_interest - to_principal:,}원")
    return rows, int(owed), principal


def deadline(received, period):
    """받은 날은 빼고 센 마지막 날. 달은 달력대로 센다(민법 제160조)."""
    m = re.fullmatch(r"([1-9]\d*)(일|주|개월)", period)
    if not m:
        raise SystemExit("기간은 7일, 2주, 3개월처럼 적으세요.")
    n = int(m[1])
    if m[2] != "개월":
        return received + timedelta(n * (7 if m[2] == "주" else 1))
    first = received + timedelta(1)
    y, month = divmod(first.year * 12 + first.month - 1 + n, 12)
    try:
        return date(y, month + 1, first.day) - timedelta(1)
    except ValueError:  # 그 달에 해당하는 날이 없으면 그 달의 마지막 날
        return date(y + (month == 11), (month + 1) % 12 + 1, 1) - timedelta(1)


# 관공서의 공휴일에 관한 규정 제2조와 국경일에 관한 법률 제2조의 양력 고정일만 적용한다.
FIXED = {"01-01", "03-01", "05-01", "05-05", "06-06", "07-17", "08-15", "10-03", "10-09", "12-25"}


EXTRA_DAYS = {
    "2026-02-16": "설날 전날",
    "2026-02-17": "설날",
    "2026-02-18": "설날 다음 날",
    "2026-03-02": "대체공휴일(3·1절)",
    "2026-05-24": "부처님오신날",
    "2026-05-25": "대체공휴일(부처님오신날)",
    "2026-06-03": "제9회 전국동시지방선거",
    "2026-08-17": "대체공휴일(광복절)",
    "2026-09-24": "추석 전날",
    "2026-09-25": "추석",
    "2026-09-26": "추석 다음 날",
    "2026-10-05": "대체공휴일(개천절)",
    "2027-02-06": "설날 전날",
    "2027-02-07": "설날",
    "2027-02-08": "설날 다음 날",
    "2027-02-09": "대체공휴일(설날)",
    "2027-05-03": "대체공휴일(노동절)",
    "2027-05-13": "부처님오신날",
    "2027-07-19": "대체공휴일(제헌절)",
    "2027-08-16": "대체공휴일(광복절)",
    "2027-09-14": "추석 전날",
    "2027-09-15": "추석",
    "2027-09-16": "추석 다음 날",
    "2027-10-04": "대체공휴일(개천절)",
    "2027-10-11": "대체공휴일(한글날)",
    "2027-12-27": "대체공휴일(기독탄신일)"
}


def weekday_before(d, closed=()):
    while d.weekday() >= 5 or d in closed or d.isoformat() in EXTRA_DAYS or (d.year >= 2026 and d.isoformat()[5:] in FIXED):
        d -= timedelta(1)
    return d


def closed_dates(text):
    items = [part.strip() for part in text.split(",")]
    try:
        if any(not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", part) for part in items):
            raise ValueError
        return {date.fromisoformat(part) for part in items}
    except ValueError:
        raise SystemExit("휴무일은 실제 날짜를 YYYY-MM-DD 형식으로 쉼표로 구분하세요.") from None


def calendar_file(day):
    # 사건 내용은 넣지 않는다. 달력은 다른 기기나 사람과 공유될 수 있다
    alarms = "".join(f"BEGIN:VALARM\nACTION:DISPLAY\nDESCRIPTION:서류 내는 날 확인\nTRIGGER:-P{n}D\nEND:VALARM\n" for n in (7, 3, 1))
    text = ("BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//pro-se//calc//KO\nBEGIN:VEVENT\n"
            f"UID:{day:%Y%m%d}@pro-se\nDTSTAMP:{day:%Y%m%d}T000000Z\nDTSTART;VALUE=DATE:{day:%Y%m%d}\n"
            f"DTEND;VALUE=DATE:{day + timedelta(1):%Y%m%d}\nSUMMARY:서류 준비일(실제 기한 별도 확인)\n{alarms}END:VEVENT\nEND:VCALENDAR\n")
    return text.replace("\n", "\r\n")


def demo():
    assert interest(1_000_000, date(2026, 1, 1), date(2026, 3, 14), 4.1) == (73, 8200)
    assert stamps(950_000)["소장"] == (4700, 4200)
    assert stamps(20_000_000)["소장"] == (95000, 85500)
    assert stamps(100_000)["소장"] == (1000, 900)
    assert stamps(950_000)["지급명령"] == (1000, 900)
    assert interest(2_500_000, date(2019, 7, 1), date(2019, 12, 20), 5) == (173, 59246)
    # cases/civil/대여금.md 의 손 계산: 남은 원금 2,118,493원
    pay = [(date(2019, 12, 20), 3_000_000)]
    assert ledger(5_000_000, date(2019, 7, 1), date(2019, 12, 20), 5, pay)[1:] == (0, 2_118_493)
    # 이자보다 적게 갚으면 원금은 그대로: 118,493 - 100,000
    assert ledger(5_000_000, date(2019, 7, 1), date(2019, 12, 20), 5, [(date(2019, 12, 20), 100_000)])[1:] == (18_493, 5_000_000)
    # 365만원이면 연 5%는 하루 500원, 연 12%는 하루 1,200원: 10일 + 10일
    assert ledger(3_650_000, date(2026, 1, 1), date(2026, 1, 20), 5, rates=[(date(2026, 1, 11), 12)])[1:] == (17_000, 3_650_000)
    assert deadline(date(2026, 12, 14), "60일") == date(2027, 2, 12)
    assert deadline(date(2026, 12, 14), "2주") == date(2026, 12, 28)
    assert deadline(date(2026, 1, 31), "3개월") == date(2026, 4, 30)
    assert deadline(date(2026, 11, 29), "3개월") == date(2027, 2, 28)
    assert deadline(date(2026, 9, 30), "3개월") == date(2026, 12, 31)
    assert weekday_before(date(2027, 3, 14)) == date(2027, 3, 12)


def main(a):
    closed = set()
    if a[:1] == ["기한"] and "--휴무일" in a:
        if a.index("--휴무일") != len(a) - 2 or a.count("--휴무일") != 1:
            raise SystemExit("명령 끝에 --휴무일 2027-01-01처럼 적으세요.")
        closed = closed_dates(a[-1])
        a = a[:-2]
    if len(a) == 5 and a[0] == "비용":
        rows = filing_cost(int(a[1]), a[2], int(a[3]), a[4])
        for mode, (fee, count, rounds, service, total) in zip(("종이", "전자"), rows):
            print(f"{mode} · 인지 {fee:,}원 + 송달료 {service:,}원 ({count}명 × {rounds}회 × 5,640원) = {total:,}원")
        print("2026년 7월 단가 기준입니다. 전자 제출은 본인 1명 동의 기준입니다. 예상액이므로 법원 납부 화면에서 확인하세요.")
    elif len(a) == 2 and a[0] == "인지":
        print("서류        종이      전자")
        for k, (paper, elec) in stamps(int(a[1])).items():
            print(f"{k:<8}{paper:>10,}{elec:>10,}")
    elif len(a) == 5 and a[0] == "이자":
        d, won = interest(int(a[1]), date.fromisoformat(a[2]), date.fromisoformat(a[3]), Fraction(a[4]))
        print(f"{d}일, 연 {a[4]}%: {won:,}원")
    elif len(a) >= 5 and len(a) % 3 == 2 and a[0] == "충당" and all(k in ("갚음", "이율") for k in a[5::3]):
        extra = list(zip(a[5::3], map(date.fromisoformat, a[6::3]), a[7::3]))
        rows, left, principal = ledger(int(a[1]), date.fromisoformat(a[2]), date.fromisoformat(a[3]), Fraction(a[4]),
                                       [(d, int(v)) for k, d, v in extra if k == "갚음"], [(d, Fraction(v)) for k, d, v in extra if k == "이율"])
        print("\n".join(rows))
        print(f"{a[3]}까지 남은 이자 {left:,}원, 남은 원금 {principal:,}원")
        print("빚이 여럿이거나 갚는 순서를 따로 합의했거나 물어 줄 비용이 있으면 이 계산이 맞지 않습니다.")
    elif len(a) in (3, 4) and a[0] == "기한":
        last = deadline(date.fromisoformat(a[1]), a[2])
        safe = weekday_before(last, closed)
        print(f"세어 본 마지막 날: {last} ({'월화수목금토일'[last.weekday()]})")
        print("기준일 다음 날부터 셌습니다. 준비일은 법정 기한이 아닙니다. 담당 기관에 실제 기한을 확인하세요.")
        if safe <= date.fromisoformat(a[1]):
            raise SystemExit("기준일 이후 준비할 평일이 없습니다. 즉시 담당 기관에 문의하세요. 달력은 만들지 않았습니다.")
        print(f"준비일: {safe} ({'월화수목금토일'[safe.weekday()]}). 주말, 2026년부터의 양력 고정 공휴일과 입력한 휴무일을 피했습니다.")
        print("2026·2027년은 설·추석·부처님오신날·대체공휴일과 2026년 지방선거일도 반영합니다. 추가 임시공휴일 등은 직접 입력하세요.")
        if len(a) == 4:
            with open(a[3], "x", encoding="utf-8", newline="") as f:
                f.write(calendar_file(safe))
            print("달력 파일:", a[3])
    else:
        print(__doc__)
        if a:
            raise SystemExit(2)


if __name__ == "__main__":
    demo()
    try:
        main(sys.argv[1:])
    except (ValueError, OverflowError, ZeroDivisionError):
        raise SystemExit("금액과 이율은 숫자, 날짜는 YYYY-MM-DD로 입력하세요.") from None
