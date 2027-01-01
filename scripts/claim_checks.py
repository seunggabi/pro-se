"""금전 청구의 취지와 원인에 반복해서 적은 지급 조건을 대조한다."""

import re
from collections import Counter
from datetime import date
from decimal import Decimal


MONEY = r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)원"
PAYMENT = re.compile(r"피고는원고에게금?(" + MONEY + r")(?:(?:및|과)이에대하여|(?=을?지급))")
PART = re.compile(
    r"피고(?P<party>[1-9][0-9]*|[A-Z갑을병정]|[가-힣]{2,4})?[은는]원고에게"
    r"(?:(?P<item>대여금|약정금|매매대금|물품대금|공사대금|보증금|임대차보증금|"
    r"손해배상금|위자료|치료비|수리비|임금|퇴직금|미지급임금|제[1-9][0-9]*항)(?:으로|로)?)?"
    r"금?(?P<amount>" + MONEY + r")(?:(?:및|과)이에대하여|(?=을?지급))")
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


def _parts(lines, begin, end, conclusion):
    text = "".join(lines[begin:end])
    matches = list(PART.finditer(text))
    if len(matches) < 2:
        return {}
    unmarked = all(not (m["party"] or m["item"]) for m in matches)
    if unmarked and (text.count("피고는원고에게") != len(matches) or text.count("피고") != len(matches)):
        return {}
    parts = {}
    row = begin
    offset = 0
    for i, match in enumerate(matches):
        key = match["party"], match["item"]
        # 문단 순서나 금액으로 짝을 짓지 않는다. 같은 표지가 반복되면 대응이 모호하다.
        if unmarked:
            key = i
        elif not any(key) or key in parts:
            return {}
        limit = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        tail = text[match.end():min(limit, match.end() + 300)]
        stop = re.search(r"지급할의무가있|지급(?:하여야|해야)(?:한다|합니다)" if conclusion else r"지급하라", tail)
        if not stop or re.search(MONEY + r"|피고|그중|나머지", tail[:stop.start()]):
            return {}
        while offset + len(lines[row]) <= match.start():
            offset += len(lines[row])
            row += 1
        parts[key] = row + 1, match["amount"].replace(",", ""), tail[:stop.start()]
    return parts


def _reversed_dates(request):
    row, _, terms = request
    issues = []
    for span in RANGE.finditer(terms):
        start, finish = _date(span.groups()[:3]), _date(span.groups()[3:])
        if start and finish and start > finish:
            issues.append((row, "청구취지에서 이자 시작일이 종료일보다 늦습니다. 두 날짜를 확인해 주세요."))
            break
    return issues


def _compare(request, reason):
    row, amount, terms = request
    issues = []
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
    ranges, other_ranges = RANGE.findall(terms), RANGE.findall(other_terms)
    if len(ranges) == len(other_ranges) == 1:
        a, b = _date(ranges[0][3:]), _date(other_ranges[0][3:])
        if a and b and a != b:
            issues.append((other_row, f"청구원인의 이자 종료일이 청구취지 {row}행과 다릅니다. 날짜를 확인해 주세요."))
    rates = RATE.findall(terms)
    other_rates = RATE.findall(other_terms)
    if rates and len(rates) == len(other_rates) and terms.count("부터") == other_terms.count("부터"):
        if list(map(Decimal, rates)) != list(map(Decimal, other_rates)):
            issues.append((other_row, f"청구원인의 연 이율이 청구취지 {row}행과 다릅니다. 기간별 이율을 확인해 주세요."))
    return issues


def _clause_issues(lines, begin, end):
    partial = re.compile(r"(?<![0-9,])(" + MONEY + r")중(?:일부(?:인|로서)?)?금?(" + MONEY + r")(?=을?지급|및이에대하여)")
    issues = []
    text = "".join(lines[begin:end])
    row, offset, start = begin, 0, 0
    for stop in re.finditer("지급하라", text):
        while offset + len(lines[row]) <= start:
            offset += len(lines[row])
            row += 1
        clause = text[start:stop.end()]
        for match in partial.finditer(clause):
            total, amount = match.groups()
            if int(amount[:-1].replace(",", "")) > int(total[:-1].replace(",", "")):
                while offset + len(lines[row]) <= start + match.start():
                    offset += len(lines[row])
                    row += 1
                issues.append((row + 1, "청구취지에서 일부 금액이 총액보다 큽니다. 두 금액을 확인해 주세요."))
        if "이에대하여" in clause:
            issues.extend(_reversed_dates((row + 1, "", clause.split("이에대하여", 1)[1])))
        start = stop.end()
        if text.startswith(".", start):
            start += 1
    return issues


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
    limited = re.search(r"일부청구|일부만|예비적|선택적|주위적", "".join(lines[:end]))
    local = _clause_issues(lines, goal + 1, ground)
    requests = _parts(lines, goal + 1, ground, False)
    if requests:
        dates = [issue for request in requests.values() for issue in _reversed_dates(request)]
        local = list(dict.fromkeys(local + dates))
        if limited or re.search(r"연대|공동하여|각자|부진정", "".join(lines[goal:end])):
            return local
        reasons = _parts(lines, ground + 1, end, True)
        if requests.keys() != reasons.keys():
            return local
        # 표지가 없으면 항목 순서가 달라도 금액별 횟수만 비교한다.
        if 0 in requests:
            remaining = Counter(amount for _, amount, _ in requests.values())
            for row, amount, _ in reasons.values():
                if not remaining[amount]:
                    return local + [(row, "청구취지와 청구원인의 지급액 목록이 다릅니다. 금액별 건수를 확인해 주세요.")]
                remaining[amount] -= 1
            return local
        issues = local
        for key, request in requests.items():
            issues.extend(_compare(request, reasons[key]))
        return issues
    request = _payment(lines, goal + 1, ground)
    if not request:
        return local
    row, amount, _ = request
    issues = list(dict.fromkeys(local + _reversed_dates(request)))
    if limited:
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
    return issues + _compare(request, reason)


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

    first = "피고 1은 원고에게 100원 및 이에 대하여 " + terms
    second = "피고 2는 원고에게 200원을"
    multi = ["청구취지", first + " 지급하라.", second + " 지급하라.", "청구원인",
             second + " 지급할 의무가 있습니다.", first + " 지급할 의무가 있습니다."]
    assert not check(multi)
    for ending in ("지급해야 합니다", "지급하여야 합니다", "지급해야 한다", "지급하여야 한다"):
        variant = [line.replace("지급할 의무가 있습니다", ending) for line in multi]
        assert not check(variant)
        variant[4] = variant[4].replace("200원", "300원")
        assert check(variant)[0][0] == 5
    reversed_dates = [line.replace("4. 1.", "2. 1.") for line in multi]
    assert check(reversed_dates)[0][0] == 2
    assert check([*multi[:4], multi[4].replace("200원", "300원"), multi[5]])[0][0] == 5
    items = [line.replace("피고 1은 원고에게", "피고는 원고에게 임금으로")
             .replace("피고 2는 원고에게", "피고는 원고에게 퇴직금으로") for line in multi]
    assert not check(items)
    changed = items[-1].replace("3. 1.", "3. 2.").replace("4. 1.", "4. 2.").replace("6%", "7%")
    issues = check([*items[:-1], changed])
    assert len(issues) == 3 and all(n == 6 for n, _ in issues)
    for ambiguous in ("피고 2는", "피고 3은"):
        assert not check([*multi[:-1], multi[-1].replace("피고 1은", ambiguous).replace("100원", "900원")])
    assert not check(["일부청구", *items[:-1], changed])
    assert not check(["청구취지", "연대하여", *items[1:-1], changed])

    plain = [line.replace("피고 1은", "피고는").replace("피고 2는", "피고는") for line in multi]
    assert not check(plain)
    plain[-1] = plain[-1].replace("6%", "7%")
    assert not check(plain)
    mismatch = [*plain[:4], plain[4].replace("200원", "100원"), plain[5]]
    assert len(check(mismatch)) == 1 and check(mismatch)[0][0] == 6
    assert not check(mismatch[:-1])
    assert not check(["예비적 청구", *mismatch])
    assert not check([*mismatch[:4], multi[4], mismatch[5]])

    for label in ("주위적 청구", "예비적 청구", "일부청구", "연대하여"):
        assert not check([label, *multi])
        assert check([label, *reversed_dates])[0][0] == 3
    joint = "피고들은 연대하여 원고에게 100원 및 이에 대하여 "
    assert check(["청구취지", joint + terms.replace("4. 1.", "2. 1.") + "을 지급하라.", "청구원인"])[0][0] == 2
    for amount, count in (("900", 0), ("1,000", 0), ("1,001", 1)):
        line = f"피고는 원고에게 1,000원 중 일부인 {amount}원을 지급하라."
        assert len(check(["청구취지", line, "청구원인"])) == count
        assert not check(["청구취지", "청구원인", line])
        assert len(check(["청구취지", *line.split(" 지급"), "청구원인"])) == 0
        assert len(check(["청구취지", line.split(" 지급")[0], "지급하라.", "청구원인"])) == count
