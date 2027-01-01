"""단일 금전 청구의 취지와 원인에 반복해서 적은 지급 조건을 대조한다."""

import re
from datetime import date
from decimal import Decimal


MONEY = r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)원"
PAYMENT = re.compile(r"피고는원고에게금?(" + MONEY + r")(?:(?:및|과)이에대하여|(?=을?지급))")
DATE = r"([0-9]{4})[.년/-]([0-9]{1,2})[.월/-]([0-9]{1,2})[.일]?"
START = re.compile(DATE + r"부터")
RANGE = re.compile(DATE + r"부터" + DATE + r"까지")
RATE = re.compile(r"연([0-9]+(?:\.[0-9]+)?)%")


def _date(parts):
    try:
        return date(*map(int, parts))
    except ValueError:
        return None


def _payment(lines, begin, end):
    text = "".join(lines[begin:end])
    matches = list(PAYMENT.finditer(text))
    if len(matches) != 1:
        return None
    match = matches[0]
    offset = match.start()
    while offset >= len(lines[begin]):
        offset -= len(lines[begin])
        begin += 1
    # 다음 문단의 날짜나 이율을 끌어오지 않도록 지급 문구까지만 읽는다.
    tail = text[match.end():match.end() + 300]
    stop = re.search(r"지급(?:하라|할의무|하여야|해야)", tail)
    if not stop or re.search(MONEY, tail[:stop.start()]):
        return None
    return begin + 1, match[1].replace(",", ""), tail[:stop.start()]


def check(lines):
    """(1부터 센 줄 번호, 직접 확인할 내용) 목록을 돌려준다."""
    lines = [re.sub(r"[\s*#]", "", line) for line in lines]
    goals = [i for i, line in enumerate(lines) if line == "청구취지"]
    grounds = [i for i, line in enumerate(lines) if line == "청구원인"]
    if len(goals) != 1 or len(grounds) != 1 or goals[0] >= grounds[0]:
        return []
    goal, ground = goals[0], grounds[0]
    end = next((i for i in range(ground + 1, len(lines))
                if lines[i] in ("입증방법", "증명방법", "첨부서류", "```")), len(lines))
    request = _payment(lines, goal + 1, ground)
    if not request:
        return []
    row, amount, terms = request
    issues = []
    for span in RANGE.finditer(terms):
        start, finish = _date(span.groups()[:3]), _date(span.groups()[3:])
        if start and finish and start > finish:
            issues.append((row, "청구취지에서 이자 시작일이 종료일보다 늦습니다. 두 날짜를 확인해 주세요."))
            break

    if re.search(r"일부청구|일부만|예비적|선택적|주위적", "".join(lines[:end])):
        return issues
    stated = [(i + 1, m[1]) for i, line in enumerate(lines[:goal])
              if (m := re.match(r"(?:소송목적의값|청구금액)[:：]?금?(" + MONEY + ")", line))]
    # 인도 등 다른 청구를 함께 하는 경우 소송목적의 값은 금전 청구액과 다를 수 있다.
    body = "".join(lines[goal + 1:ground])
    single = re.fullmatch(
        r"(?:1[.)])?피고는원고에게.*?지급하라[.]?"
        r"(?:2[.)]소송비용은피고가부담한다[.]?)?(?:3[.)]제1항은가집행할수있다[.]?)?"
        r"(?:라는판결을구합니다[.]?)?", body)
    if len(stated) == 1 and single and body.count("지급하라") == 1:
        if stated[0][1].replace(",", "") != amount:
            issues.append((row, f"{stated[0][0]}행에 적은 금액과 청구취지의 지급액이 다릅니다. 확인해 주세요."))
    reason = _payment(lines, ground + 1, end)
    if not reason:
        return issues
    other_row, other_amount, other_terms = reason
    if amount != other_amount:
        issues.append((other_row, f"청구원인의 지급액이 청구취지 {row}행과 다릅니다. 금액을 확인해 주세요."))
        return issues
    starts = START.findall(terms)
    others = START.findall(other_terms)
    if len(starts) == len(others) == 1:
        a, b = _date(starts[0]), _date(others[0])
        if a and b and a != b:
            issues.append((other_row, f"청구원인의 이자 시작일이 청구취지 {row}행과 다릅니다. 날짜를 확인해 주세요."))
    rates = RATE.findall(terms)
    other_rates = RATE.findall(other_terms)
    if rates and len(rates) == len(other_rates) and terms.count("부터") == other_terms.count("부터"):
        if list(map(Decimal, rates)) != list(map(Decimal, other_rates)):
            issues.append((other_row, f"청구원인의 연 이율이 청구취지 {row}행과 다릅니다. 기간별 이율을 확인해 주세요."))
    return issues


def self_test():
    pay = "피고는 원고에게 10,000원 및 이에 대하여 "
    terms = "2026. 3. 1.부터 2026. 4. 1.까지 연 6%, 그 다음 날부터 연 12%"
    draft = ["소송목적의 값 10000원", "청 구 취 지", "1. " + pay, terms + "를 지급하라.",
             "청구원인", "그러므로 " + pay.replace("및", "과"), terms.replace("6%", "6.0%") + "를 지급할 의무가 있습니다."]
    assert not check(draft)
    assert check(["청구금액: 20,000원", *draft[1:]])[0][0] == 3
    assert check([*draft[:5], draft[5].replace("10,000", "11,000"), draft[6]])[0][0] == 6
    changed = check([*draft[:-1], draft[-1].replace("3. 1.", "3. 2.").replace("12%", "15%")])
    assert len(changed) == 2 and all(n == 6 for n, _ in changed)
    assert "종료일" in check([*draft[:3], draft[3].replace("4. 1.", "2. 1."), *draft[4:]])[0][1]
    assert not check(draft + draft)
    simple = ["청구금액 20000원", "청구취지", "피고는 원고에게 10000원을 지급하라.", "청구원인"]
    assert check(simple)[0][0] == 3
    assert not check([*simple[:3], "2. 피고는 건물을 인도하라.", simple[3]])
    assert not check(["일부청구", "청구금액 20000원", *draft[1:]])
