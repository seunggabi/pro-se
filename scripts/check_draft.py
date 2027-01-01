"""고소장·소장·신청서 초안의 형식과 앞뒤를 내기 전에 점검한다. 표준 라이브러리만 쓴다.

  py scripts/check_draft.py 내서류.md
  py scripts/check_draft.py 내서류.txt --today 2026-12-25
  py scripts/check_draft.py - < 내서류.txt
  py scripts/check_draft.py 내서류.md --facts 메모.txt   메모에 없는 금액과 날짜를 알린다
  py scripts/check_draft.py 내서류.md --attachments 증거폴더
  py scripts/check_draft.py --self-test

파일 하나에 서류 하나만 넣는다. 결과는 "멈춤"(꼭 고칠 것)과 "확인"(직접 볼 것)으로 나온다.
멈춤이 있으면 종료 코드 1. 파일을 읽지 못하면 2.
이길지, 죄가 되는지는 판단하지 않는다. 초안을 저장하거나 밖으로 보내지 않는다.
개인정보가 새지 않게 초안의 글자는 출력하지 않고 줄 번호만 알린다.
"""
import argparse
import claim_checks
from collections import Counter
import contextlib
import io
import re
import sys
import tempfile
import unicodedata
from datetime import date
from pathlib import Path

LAST = "형식 점검일 뿐이며 접수나 결과를 보증하지 않습니다"
STOP, LOOK = "멈춤", "확인"
DATE = re.compile(r"(?<![\d-])((?:19|20)\d\d)[ \t]*[년.\-/][ \t]*(\d{1,2})[ \t]*[월.\-/][ \t]*(\d{1,2})(?!\d|[,-]\d)")
# 작성일 줄: 날짜만 있거나, 날짜 뒤에 서명 자리가 있는 줄. 빈칸([ ]) 날짜도 자리는 있는 것으로 본다.
SLOT = r"(?:\[[^\]]*\]|[_○\d]+)"
DATED = re.compile(rf"\[날짜\].*(?:서명|날인)|(?:작성일:?)?(?:20)?{SLOT}(?:\([^)]*\))?[년.\-](?!\d{{3}}){SLOT}[월.\-]{SLOT}[일.]*(?:$|.*(?:서명|날인|도장|\(인\)|㊞)\)?$)")
# 앞날이 맞는 문맥: 날짜 바로 앞 25자와 바로 뒤 15자(줄이 바뀌어도 이어서 본다)
FUTURE_OK = re.compile(r"(변제기|기일|기한|기간|갚을|갚기로|만료|종료|끝나|예정|까지|약속)[^@]*@|@[일.\s\]]*(부터|까지|이후|이전|이? ?지나|만료|종료|끝나|예정|갚기로|갚겠)")
RRN = re.compile(r"(?<!\d)(\d\d)(\d\d)(\d\d)[ \t]*[-–]?[ \t]*([1-8])\d{6}(?!\d)")
QUOTE = re.compile(r"\"(?:[^\"\n]|\n(?!\s*\n)){0,300}\"|“[^”]{0,300}”|‘[^’\n]{0,300}’|'[^'\n]{0,300}'")
NUM = "[일이삼사오육칠팔구십백천만억조]"
HAN = rf"(?<![가-힣\d,])(?:금[ \t]*)?((?:\d[\d,]*[ \t]*)?{NUM}+(?:[ \t]{NUM}+)*)[ \t]*원정?"
DIGIT = r"(?:금|₩|￦)?[ \t]*(\d[\d,]*)[ \t]*원?정?"
AMOUNTS = [re.compile(rf"{HAN}[ \t]*\([ \t]*{DIGIT}[ \t]*\)"),
           re.compile(rf"(?<![\d,])(\d[\d,]*)[ \t]*원정?[ \t]*\([ \t]*{HAN}[ \t]*\)")]
NUMBER = r"\d{1,5}"
SERIES = rf"{NUMBER}(?:\s*,\s*{NUMBER})*"
EXHIBIT = re.compile(rf"(?<![가-힣])([갑을병])\s*제?\s*({SERIES})\s*호증(?:\s*의\s*({SERIES}))?")
RANGE = re.compile(rf"([갑을병])\s*제?\s*({NUMBER})\s*호증\s*(?:내지|부터|~)\s*\1?\s*제?\s*({NUMBER})\s*호증")
FILE_NUMBER = re.compile(
    rf"^\s*\[?([갑을병])\s*제?\s*({NUMBER})(?:\s*호증)?(?:\s*(?:의|-)\s*({NUMBER}))?(?=$|[\s_.)\](-])"
)

TOKEN = r"(?:\d[\d,]*(?:\.\d+)?|[일이삼사오육칠팔구십백천만억조])"
MONEY = re.compile(rf"(?<![\d,.몇수])(?!(?<=[가-힣])(?<!금)[일이삼사오육칠팔구십백천만억조])({TOKEN}(?:[ ]?{TOKEN})*)[ \t]*(원(?![고룸칙인]))?")
MONTH_DAY = re.compile(r"(?<!\d)(\d{1,2})[ \t]*월[ \t]*(\d{1,2})[ \t]*일")
# "인지"는 수수료 뜻일 때만. "인지하지 못한", "인지 없이"는 사실 이야기다
FEE = re.compile(r"송달료|수수료|(?<![가-힣])인지(?![하한할했해])(?!\s*(?:없|못|상태))")
# 선고가 있거나 사건번호(98다59118)가 있는 줄. "101동1203호", "10시30분"은 아니다
# ponytail: 옛 차량 번호(70가1234)는 사건번호와 꼴이 같아 가르지 못한다. 그 줄의 날짜는 알리지 않는다
CASE = re.compile(r"선고|(?<!\d)(?:(?:19|20)\d\d|[5-9]\d)(?![년월일만시분]|[동층호]\d)[가-힣]{1,4}\d+")
TOTAL = re.compile(r"(?:총)?(?:합계|총계|총액|계)(?:\(.*\))?")

# [이름](서명)도 마크다운 링크처럼 보이므로 URL·문서 경로일 때만 건너뛴다.
DOC_LINK = re.compile(r"\[[^\[\]]*\]\((?:https?://|#|\.{0,2}/|[^()\s]+\.(?:md|html?|pdf)\b)[^)]*\)")
REFERENCE = re.compile(
    r"\[\s*(?:[갑을병]\s*제?\s*\d+\s*호증(?:\s*의\s*\d+)?|증거\s*\d+"
    r"|[가-힣]+(?:법|법률|령|규칙|규정)\s*제\s*\d+\s*조(?:의\d+)?(?:\s*제\s*\d+\s*[항호])*)\s*\]"
)

# (단계, 찾을 모양, 안내). 한 줄씩 본다. 인용문 속 말은 빼고 보는 것은 QUIET 에 둔다.
SIMPLE = [
    (STOP, r"[○〇◯]{2,}|_{2,}|\[(?!별지|도로명주소\]\s*\S)|[갑을병]\s*제\s*호증", "아직 채우지 않은 자리가 있습니다. 채우거나 필요 없으면 지워 주세요."),
    (STOP, r"확인 ?필요", "\"확인 필요\"라고 적힌 곳이 남아 있습니다. 확인한 뒤 고쳐 주세요."),
    (STOP, r"김갑동|이을순|김병순|010-0000-0000", "예시 이름이나 전화번호와 같습니다. 실제 당사자 정보와 일치하는지 확인하세요."),
    (LOOK, r"(?:법|법률|령|규칙|규정)[」』]?\s*제\s*\d+\s*조|(?:선고|자|대법원|헌법재판소)\s*\d{2,4}[가-힣]{1,3}\d+",
     "조문이나 판례를 인용했습니다. 번호와 내용을 https://www.law.go.kr 원문에서 확인해 주세요."),
]
QUIET = [
    (LOOK, r"씨발|(?<!다)시발(?!점|역|택시)|병신(?!년)|개새끼|지랄|좆|미친\s?(?:놈|년|새끼|인간)|사기꾼|양아치|또라이|쓰레기\s?같|파렴치",
     "욕설이나 깎아내리는 말이 있습니다. 상대가 한 말이면 따옴표로 묶고, 내 표현이면 있었던 일로 바꿔 주세요."),
    (LOOK, r"(?:것|거)\s?같(?:습니다|아요|다|음)|(?<![가-힣])아마도?(?![가-힣])|듯\s?(?:합니다|싶)|[을일할될갈올줄]지도 모[르릅]",
     "추측하는 말이 있습니다. 직접 겪은 일과 짐작을 나누고, 짐작이면 근거를 함께 적어 주세요."),
    (LOOK, r"한\s?번도|(?<![가-힣])처음\s?(?:입니다|이다|이었|임(?![가-힣]))|전혀\s[^.\n]{0,15}없"
           r"|(?:(?:(?<![가-힣])|(?<=[은한본준간온던난낸]))(?:적|일)|(?<![가-힣])사실)(?:이|은|도)?\s?없(?:다(?![는고면])|습니다|었|음|어요)|(?:받은|갚은)\s(?:것|돈)(?:은|이|도)?\s?없",
     "단정하는 말이 있습니다. 언제부터 언제까지 직접 확인한 것인지 보고, 모르면 \"기억나지 않는다\"나 \"확인하지 못했다\"로 적어 주세요."),
]


def head(words, tail=r"(?=\s|[(:：\]】>|*]|$)"):
    # 띄어 쓴 제목(청 구 취 지)도 잡는다
    return "(?:" + "|".join(r"\s*".join(w) for w in words.split("|")) + ")" + tail


CLAIM = [("청구취지", head("청구취지|청구의취지")),
         ("청구원인", rf"(?:{head('청구취지', '')}\s*및\s*)?" + head("청구원인|청구의원인|원인"))]
NEED = {  # 서류 이름: (내는 사람, 받는 곳, [(항목, 줄 첫머리 모양)])
    "소장": ("원고", r"(?:법원|지원)\S*(?:귀중|귀하)", [
        ("원고", head("원고")), ("피고", head("피고") + r"|피\s*고\s*\d"), *CLAIM,
        ("증거(입증방법)", head("입증방법|증거방법|증거목록|입증서류|증거"))]),
    "지급명령신청서": ("채권자", r"(?:법원|지원)\S*(?:귀중|귀하)", [
        ("채권자", head("채권자")), ("채무자", head("채무자") + r"|채\s*무\s*자\s*\d"), *CLAIM,
        ("증거(첨부서류)", head("입증방법|증거방법|증거목록|소명방법|소명자료|첨부서류|증거"))]),
    "고소장": ("고소인", r"\S(?:귀중|귀하)", [
        ("고소인", head("고소인")), ("피고소인(모르면 \"성명불상\")", head("피고소인") + r"|피\s*고\s*소\s*인\s*\d"),
        ("범죄사실", head("범죄사실|고소사실|고소내용")),
        ("증거", head("증거|증거자료|증거목록|증거방법|증거서류|입증방법|입증자료|첨부서류|첨부자료"))]),
}
DECOR = re.compile(r"^[\s#>*|\-•【\[<]*(?:(?:\d{1,2}|[가-하]|[ⅠⅡⅢⅣⅤⅥIVX]+)[.)]\s*)?[\s*【\[<]*")
SIGN = re.compile(r"서명|날인|도장|\(인\)|㊞")


def won(s):
    # 삼백만 -> 3000000, 2,000만 -> 20000000
    total = part = n = 0
    for t in re.findall(r"\d[\d,]*|\S", s):
        if t[0].isdigit():
            n = int(t.replace(",", ""))
        elif t in "일이삼사오육칠팔구":
            n = "일이삼사오육칠팔구".index(t) + 1
        elif t in "십백천":
            part, n = part + (n or 1) * 10 ** ("십백천".index(t) + 1), 0
        else:
            total, part, n = total + (part + n or 1) * 10000 ** ("만억조".index(t) + 1), 0, 0
    return total + part + n


def real_date(y, m, d):
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


def money(s):
    """"300만", "1억 2천만", "1.5억", "3,000,000" -> 원. 읽지 못하면 None."""
    if m := re.fullmatch(r"(\d+\.\d+) ?([만억])", s):
        return round(float(m[1]) * (10 ** 4 if m[2] == "만" else 10 ** 8))
    return None if "." in s else won(s)


def amounts(line, memo=False):
    """줄에 적힌 금액들. 앞말이 붙었을 수 있어 하나마다 뒤쪽 후보까지 묶어 준다."""
    for m in MONEY.finditer(line):
        words = m[1].split()
        # "1억 2천만"의 "2천만"처럼 앞의 큰 단위를 뗀 값은 후보가 아니다
        found = {v for j in range(len(words)) if not re.search("[십백천만억조]", "".join(words[:j]))
                 and (v := money("".join(words[j:]))) is not None}
        big = re.search("[만억]", m[1])
        # 메모는 "300만", "3000000" 처럼 "원" 없이 적어도 받는다
        if found and ((m[2] and (big or re.search(r"\d", m[1]))) or memo and (big or max(found) >= 1000)):
            yield found


def memo_values(facts):
    facts = unicodedata.normalize("NFC", facts)
    money_set = {v for line in facts.split("\n") for found in amounts(line, True) for v in found}
    short = re.findall(r"(?<![\d.])(\d\d)\.[ \t]?(\d{1,2})\.[ \t]?(\d{1,2})(?!\d)", facts)
    days = {d for g in DATE.findall(facts) if (d := real_date(*g))} | {d for y, m, x in short if (d := real_date("20" + y, m, x))}
    # ponytail: 해를 안 적은 메모 날짜는 월과 일만 견준다. "어제", "지난달" 같은 말은 읽지 못한다
    loose = MONTH_DAY.findall(facts) + re.findall(r"(?<![\d/.])(\d{1,2})/(\d{1,2})(?![\d/])", facts)
    return money_set, days, {(int(m), int(d)) for m, d in loose}


def unsaid(line, memo):
    """메모에 없는 (금액들, 날짜들)"""
    money_set, days, loose = memo
    line = re.sub(r"\[[^\]]*\]\([^)]*\)", "", line)
    new_money = set()
    # 법의 기준 금액("3,000만원 이하")과 접수 비용, 0원은 내 사실이 아니다
    if not FEE.search(line):
        for found in amounts(re.sub(rf"{TOKEN}(?:[ ]?{TOKEN})*[ \t]*원[ \t]*(?=이하|이상|미만|초과)", "", line)):
            if not found & money_set and max(found):
                new_money.add(max(found))
    month_days = loose | {(d.month, d.day) for d in days}
    new_days = {d for g in DATE.findall(line) if (d := real_date(*g)) and d not in days and (d.month, d.day) not in loose}
    new_days |= {(int(m), int(d)) for m, d in MONTH_DAY.findall(DATE.sub("", line))} - month_days
    # 판결 선고일은 내 사실이 아니다
    if CASE.search(line):
        new_days = set()
    return new_money, new_days


def bad_sums(lines):
    """합계 줄의 값이 위 줄들을 더한 값과 다른 줄 번호. 숫자가 아닌 칸이 섞인 열은 보지 않는다."""
    def num(cell):
        m = re.fullmatch(r"금?(\d[\d,.십백천만억조]*|[일이삼사오육칠팔구십백천만억조]+)원?", re.sub(r"[\s*]", "", cell))
        return money(m[1]) if m and re.search(r"[\d만억]", m[1]) else None

    def first(cells):
        return re.sub(r"[\s*]", "", next((c for c in cells if c), ""))

    out, rows = [], []
    for i, line in enumerate(lines + [""]):
        if not line.lstrip().startswith("|"):
            rows = []
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not TOTAL.fullmatch(first(cells)):
            rows.append(cells)
            continue
        body = rows[2:]  # 제목 줄과 구분 줄을 뺀다
        if any(TOTAL.fullmatch(first(r)) or re.search("소계|합계|총계", "".join(r)) for r in body):
            continue  # 중간 합계가 있으면 두 번 더하게 된다
        for j, cell in enumerate(cells):
            if rows and j < len(rows[0]) and re.search("누계|누적|잔액|잔고", rows[0][j]):
                continue  # 더해 가는 열이 아니다
            total = num(re.sub(r"^\D*(?=\d[\d,.십백천만억 ]*원)", "", cell))  # "보낸 돈 1,000원"
            column = [r[j] for r in body if j < len(r) and r[j] not in ("", "-")]
            values = [num(c) for c in column]
            if total is not None and values and None not in values and sum(values) != total:
                out.append(i + 1)
        rows.append(cells)
    return out


def check(text, today, facts=None, attachments=None):
    """(서류 이름, [(단계, 줄 번호 또는 0, 안내)])"""
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n")
    lines = text.split("\n")
    tight = [re.sub(r"[\s#*]", "", s) for s in lines]
    heads = [DECOR.sub("", s) for s in lines]
    out = []
    kind = next((m[1] for t in tight if (m := re.fullmatch(r"(소장|고소장|지급명령신청서)(?:\(.*\))?", t))), None)
    unquoted = QUOTE.sub(lambda m: "\n" * m[0].count("\n"), text).split("\n")
    dated = [i for i, t in enumerate(tight) if DATED.match(t)]
    memo = None if facts is None else memo_values(facts)
    told = [set(), set()]  # 같은 값은 처음 나온 줄만 알린다
    out += [(LOOK, n, message) for n, message in claim_checks.check(lines)]
    out += [(LOOK, n, "합계가 위 줄들을 더한 값과 다릅니다. 다시 계산해 주세요.") for n in bad_sums(lines)]

    for i, s in enumerate(lines):
        before = " ".join(lines[max(0, i - 1):i]).rstrip() + " "
        no_link = REFERENCE.sub(lambda m: m[0][1:-1], DOC_LINK.sub(" ", s))
        out += [(lv, i + 1, msg) for lv, pat, msg in SIMPLE if re.search(pat, no_link)]
        out += [(lv, i + 1, msg) for lv, pat, msg in QUIET if re.search(pat, unquoted[i])]
        if memo and i not in dated:
            for what, new, seen in zip(("액수", "날짜"), unsaid(s, memo), told):
                if new - seen:
                    seen |= new
                    out.append((LOOK, i + 1, f"사실 메모에 없는 {what}가 있습니다. 직접 말한 것인지, 계산했다면 맞는지 확인해 주세요."))
        for y, m, d, c in RRN.findall(s):
            if "법인" not in s and real_date(("19" if c in "1256" else "20") + y, m, d):
                out.append((LOOK, i + 1, "주민등록번호로 보이는 숫자가 있습니다. 서류에 꼭 필요한 칸인지 보고, AI나 남에게 보여 줄 파일에서는 지워 주세요."))
        for m in DATE.finditer(s):
            day = real_date(*m.groups())
            if not day:
                out.append((STOP, i + 1, "달력에 없는 날짜가 있습니다. 날짜를 고쳐 주세요."))
            elif day > today and i not in dated and not FUTURE_OK.search(
                    re.sub(r"\s+", " ", before + s[:m.start()])[-25:] + "@" + s[m.end():m.end() + 15]):
                out.append((LOOK, i + 1, "오늘보다 뒤인 날짜가 있습니다. 이미 있었던 일이면 연도와 날짜를 고쳐 주세요."))
        for k, pat in enumerate(AMOUNTS):
            for m in pat.finditer(s):
                han, num = (m[1], m[2]) if k == 0 else (m[2], m[1])
                words = han.split()  # 앞말("이 삼백만원")이 붙었을 수 있어 뒤쪽만으로도 맞춰 본다
                if int(num.replace(",", "")) not in [won("".join(words[j:])) for j in range(len(words))]:
                    out.append((STOP, i + 1, "한글로 쓴 금액과 숫자로 쓴 금액이 서로 다릅니다. 하나로 맞춰 주세요."))

    if not dated:
        out.append((STOP if kind else LOOK, 0, "작성일이 보이지 않습니다. 서명 위에 날짜를 한 줄로 적어 주세요."))
    if kind:
        who, office, need = NEED[kind]
        after = [h for i in dated for h in heads[i + 1:i + 5]]
        # 서명 줄의 이름은 당사자 칸으로 치지 않는다
        tail = dated[-1] if dated and dated[-1] > len(lines) / 2 else len(lines)
        for name, pat in need:
            if not any(re.match(pat, h) and not SIGN.search(h) for h in heads[:tail]):
                out.append((STOP, 0, f"{name} 항목이 보이지 않습니다. 빠졌으면 넣어 주세요."))
        if kind == "고소장" and not re.search(r"고소이유|고소취지|처벌(?:을원|하여|해주|의사)", "".join(tight)):
            out.append((STOP, 0, "고소이유나 처벌을 원한다는 말이 보이지 않습니다. 넣어 주세요."))
        if not any(who in t and SIGN.search(t) and (t.startswith(who) or DATED.match(t)) for t in tight) \
                and not any(re.match(head(who), h) for h in after):
            out.append((STOP, 0, f"서명 자리가 보이지 않습니다. 날짜 아래에 \"{who} 이름 (서명 또는 날인)\"을 적어 주세요."))
        if not any(re.search(office, t) for t in tight):
            out.append((STOP, 0, ("낼 기관" if kind == "고소장" else "낼 법원") + " 이름이 보이지 않습니다. 맨 아래에 \"○○ 귀중\" 꼴로 적어 주세요."))
    out += exhibits(lines, heads, dated, kind, attachments)
    return kind, out


def label(key):
    side, number, branch = key
    return f"{side} 제{number}호증" + (f"의 {branch}" if branch is not None else "")


def attachment_issues(folder, listed):
    files = Counter()
    unknown = 0
    for path in Path(folder).iterdir():
        if path.name.startswith(".") or path.is_symlink() or not path.is_file():
            continue
        match = FILE_NUMBER.match(unicodedata.normalize("NFC", path.name))
        if match:
            files[match[1], int(match[2]), int(match[3]) if match[3] else None] += 1
        else:
            unknown += 1
    if not listed:
        yield LOOK, 0, "갑·을·병 호증 목록을 찾지 못해 첨부 파일 대조를 건너뛰었습니다."
        return
    split = {k[:2] for k in files if k[2] is not None}
    for key, i in listed.items():
        if key not in files and key[2] is None and key[:2] in split:
            yield LOOK, i + 1, f"{label(key)}에 가지번호가 붙은 파일이 있습니다. 나눈 자료가 모두 있는지 확인하세요."
        elif key not in files:
            yield STOP, i + 1, f"{label(key)}에 맞는 첨부 파일이 없습니다. 파일명 앞의 번호와 가지번호를 확인하세요."
    for key, count in sorted(files.items(), key=lambda item: label(item[0])):
        if count > 1:
            yield LOOK, 0, f"{label(key)} 파일이 {count}개입니다. 중복인지 나눈 자료인지 확인하세요."
        if key not in listed and (*key[:2], None) not in listed:
            yield LOOK, 0, f"첨부 파일의 {label(key)} 번호가 증거 목록에 없습니다."
    if unknown:
        yield LOOK, 0, f"파일명 앞에서 증거번호를 읽지 못한 파일이 {unknown}개입니다. 직접 대조하세요."


def exhibit_keys(match):
    numbers = [int(n) for n in match[2].split(",")]
    branches = [int(n) for n in match[3].split(",")] if match[3] else [None]
    for n in numbers:
        for branch in branches if len(numbers) == 1 else [None]:
            yield match[1], n, branch


def exhibits(lines, heads, dated, kind, attachments=None):
    start = next((i for i, h in enumerate(heads) if re.match(head("입증방법|증거방법|증거목록|소명방법|입증서류|소명자료|증거자료|증거서류"), h)), None)
    if start is None and attachments is not None:
        start = next((i for i, line in enumerate(lines) if re.match(r"^\s*\|\s*호증\s*\|", line)), None)
    if start is None:
        return list(attachment_issues(attachments, {})) if attachments is not None else []
    end = next((i for i in range(start + 1, len(lines)) if i in dated or re.match(head("첨부서류|첨부자료|별지"), heads[i])), len(lines))
    out, listed = [], {}
    previous = None
    for i in range(start, end):
        # 줄 첫 번호와 "/"나 쉼표 뒤의 번호만 목록으로 본다. 설명 속 번호("갑 제1호증의 번역문")는 뺀다.
        ms = [m for k, m in enumerate(EXHIBIT.finditer(lines[i])) if k == 0 or lines[i][:m.start()].rstrip().endswith(("/", ",", ";"))]
        cell = re.match(rf"^\s*\|\s*([갑을병])\s*({NUMBER})(?:-({NUMBER}))?\s*\|", lines[i])
        r = RANGE.search(lines[i])
        keys = [key for m in ms for key in exhibit_keys(m)]
        if cell:
            keys = [(cell[1], int(cell[2]), int(cell[3]) if cell[3] else None)]
        elif r:
            lo, hi = int(r[2]), int(r[3])
            if not 0 <= hi - lo <= 1000:
                out.append((LOOK, i + 1, "증거번호 범위를 직접 대조하세요."))
            else:
                keys = [(r[1], n, None) for n in range(lo, hi + 1)]
        # 같은 호증의 가지번호만 들여써서 이어 적은 목록도 있다.
        if not keys and previous and previous[2] is not None:
            cont = re.match(rf"^\s+({NUMBER})\s+\S", lines[i])
            if cont:
                keys = [(*previous[:2], int(cont[1]))]
        previous = keys[-1] if keys else None
        for key in keys:
            if key in listed:
                out.append((STOP, i + 1, "증거 목록에 같은 번호가 두 번 있습니다. 번호를 다시 매겨 주세요."))
            listed[key] = i
    have = {k[:2] for k in listed}
    # 소장은 첫 서류라 갑 제1호증부터 모두 있어야 한다. 다른 서류는 앞서 낸 증거일 수 있어 "확인"에 둔다.
    level, note = (STOP, "") if kind == "소장" else (LOOK, " 앞서 낸 증거면 그대로 두셔도 됩니다.")
    for a in sorted({a for a, _ in have}):
        ns = {n for b, n in have if a == b}
        gap = [n for n in range(1 if kind == "소장" else min(ns), max(ns)) if n not in ns]
        if len(gap) > 20:
            out.append((level, start + 1, f"{a} 호증 목록에 빠진 번호가 많습니다. 번호 범위를 확인하세요."))
            continue
        if gap:
            out.append((level, start + 1, f"증거 목록에서 {a} 제{', '.join(map(str, gap))}호증이 빠져 있습니다. 번호를 확인해 주세요.{note}"))
    cited = set()
    letters = {a for a, _ in have} | ({"갑"} if kind == "소장" else set())
    for i, line in enumerate(lines[:start]):
        for m in EXHIBIT.finditer(line):
            for key in exhibit_keys(m):
                cited.add(key)
                if key[0] not in letters:
                    continue
                if key[:2] not in have:
                    out.append((level, i + 1, f"본문에 쓴 {key[0]} 제{key[1]}호증이 증거 목록에 없습니다. 목록에 넣거나 번호를 고쳐 주세요.{note}"))
                elif key[2] is not None and key not in listed:
                    out.append((LOOK, i + 1, f"본문의 {label(key)} 가지번호가 증거 목록과 다릅니다."))
        for r in RANGE.finditer(line):
            lo, hi = int(r[2]), int(r[3])
            if 0 <= hi - lo <= 1000:
                cited.update((r[1], n, None) for n in range(lo, hi + 1))
                missing = [n for n in range(lo, hi + 1) if (r[1], n) not in have]
                if missing and r[1] in letters:
                    numbers = ", ".join(map(str, missing[:20]))
                    suffix = " 등" if len(missing) > 20 else ""
                    out.append((level, i + 1, f"본문 범위 중 {r[1]} 제{numbers}호증{suffix}이 증거 목록에 없습니다.{note}"))
            else:
                out.append((LOOK, i + 1, "본문의 증거번호 범위를 직접 대조하세요."))
    if attachments is not None:
        out.extend(attachment_issues(attachments, listed))
        for key, i in listed.items():
            if key not in cited and (kind or cited):
                out.append((LOOK, i + 1, f"본문에 {label(key)} 인용이 보이지 않습니다. 가지번호까지 확인하세요."))
    return out


def report(kind, found):
    rows = [f"서류 종류: {kind}" if kind else "서류 종류를 알아보지 못해 빠진 항목은 보지 않았습니다(소장, 고소장, 지급명령신청서만 봅니다)."]
    for level, title in ((STOP, "멈춤: 내기 전에 꼭 고쳐 주세요"), (LOOK, "확인: 직접 보고 판단해 주세요")):
        group = {}
        for lv, n, msg in found:
            if lv == level:
                group.setdefault(msg, set()).add(n)
        rows += ["", title] + [f"- {', '.join(map(str, sorted(ns))) + '번째 줄: ' if ns != {0} else ''}{msg}" for msg, ns in group.items()]
        rows += [] if group else ["- 찾은 것이 없습니다."]
    return "\n".join(rows + ["", LAST])


def read(path):
    if path != "-" and not path.lower().endswith((".md", ".txt")):
        raise ValueError("md 나 txt 파일만 읽습니다")
    raw = sys.stdin.buffer.read() if path == "-" else open(path, "rb").read()
    for enc in ("utf-8-sig", "cp949", "utf-16"):  # 메모장이 저장하는 꼴들
        try:
            return re.sub(r"(?m)^(\s*\d+)\\\.", r"\1.", raw.decode(enc))  # 문서 변환용으로 적은 "1\."
        except UnicodeError:
            pass
    raise ValueError("글자를 읽지 못했습니다. UTF-8 로 저장해 주세요")


GOOD = """소  장
원고  박하늘
      서울 어느 길 1
피고  최바다
청 구 취 지
1. 피고는 원고에게 금 삼백만원(3,000,000원)을 지급하라.
청 구 원 인
1. 원고는 2026. 3. 10. 돈을 빌려주었습니다(갑 제1호증). 변제기는
   2027. 3. 31.입니다. 영향을 미친 말은 "이 사기꾼아, 아마 못 받을 것 같다"입니다(갑 제2호증의 1, 2).
2. 이 사건 소장 부본 송달 다음 날부터 월 2,000만원(20,000,000원), 계좌 1234-56-78.
입 증 방 법
1. 갑 제1호증      이체 확인증
2. 갑 제2호증의 1  내용증명
             2  배달증명
첨 부 서 류
1. 소장 부본
2026. 12. 28.
원고  박하늘  (서명 또는 날인)
서울중앙지방법원  귀중
"""


def self_test():
    claim_checks.self_test()
    today = date(2026, 12, 25)
    narrative = "1. 2026. 3. 10. 피고는 차용증에 서명하였습니다(갑 제1호증)."
    assert not DATED.match("1.2026.3.10.피고는차용증에서명")
    missing = GOOD.replace("2026. 12. 28.", narrative)
    assert any(level == STOP and "작성일" in msg for level, _, msg in check(missing, today)[1])
    assert DATED.match("2026.12.28.원고홍길동(서명)")
    assert check(GOOD, today) == ("소장", []), check(GOOD, today)
    assert [won(s) for s in ("삼백만", "천이백만", "일억오천만", "2,000만", "만")] == [3000000, 12000000, 150000000, 20000000, 10000]

    def hit(old, new, level, word, base=GOOD):
        assert old in base, old
        got = check(base.replace(old, new), today)[1]
        assert any(lv == level and word in msg for lv, _, msg in got), (new, got)

    for new in ("○○시", "[주소]", "____"):
        hit("서울 어느 길 1", new, STOP, "채우지 않은")
    hit("박하늘  (서명 또는 날인)", "[이름](서명)", STOP, "채우지 않은")
    hit("삼백만원(3,000,000원)", "[금액](원)", STOP, "채우지 않은")
    hit("서울 어느 길 1", "[도로명주소]", STOP, "채우지 않은")
    hit("서울 어느 길 1", "[갑 제1호증] [번호]", STOP, "채우지 않은")
    hit("서울 어느 길 1", "병 제 호증", STOP, "채우지 않은")
    for ref in ("[도로명주소] 서울 어느 길 1", "[갑 제1호증] [증거 1]", "[별지 1]",
                "[주소](#설명)", "[안내](../docs/안내.md)", "[법령](https://www.law.go.kr/)"):
        assert not check(GOOD.replace("서울 어느 길 1", ref), today)[1], ref
    cited = check(GOOD.replace("서울 어느 길 1", "[민법 제1조]"), today)[1]
    assert len(cited) == 1 and cited[0][0] == LOOK and "조문" in cited[0][2], cited
    for name in ("김갑동", "이을순", "김병순"):
        hit("최바다", name, STOP, "예시 이름")
    hit("서울 어느 길 1", "확인 필요", STOP, "확인 필요")
    hit("2026. 3. 10.", "2026. 2. 30.", STOP, "달력에 없는")
    hit("2026. 3. 10.", "2027. 3. 10.", LOOK, "오늘보다 뒤")
    hit("(3,000,000원)", "(30,000,000원)", STOP, "금액")
    hit("금 삼백만원(3,000,000원)", "3,000,000원(금 삼천만원)", STOP, "금액")
    hit("돈을 빌려주었습니다", "사기꾼에게 빌려주었습니다", LOOK, "깎아내리는")
    hit("돈을 빌려주었습니다", "빌려준 것 같습니다", LOOK, "추측")
    hit("돈을 빌려주었습니다", "민법 제598조에 따라 빌려주었습니다", LOOK, "law.go.kr")
    hit("돈을 빌려주었습니다", "빌려주었습니다(대법원 2000. 1. 1. 선고 99다1234 판결)", LOOK, "law.go.kr")
    hit("2026. 12. 28.\n", "", STOP, "작성일")
    hit("(갑 제1호증)", "(갑 제1호증 내지 제5호증)", STOP, "제3, 4, 5호증")
    hit("(갑 제1호증)", "(갑 제3호증)", STOP, "갑 제3호증이 증거 목록에 없")
    hit("2. 갑 제2호증의 1", "2. 갑 제1호증", STOP, "두 번")
    hit("2. 갑 제2호증의 1", "2. 갑 제3호증", STOP, "제2호증이 빠져")
    for old, word in (("원고  박하늘\n      ", "원고 항목"), ("피고  최바다", "피고 항목"), ("청 구 취 지", "청구취지"), ("청 구 원 인", "청구원인"),
                      ("입 증 방 법", "입증방법"), ("원고  박하늘  (서명 또는 날인)", "서명 자리"), ("서울중앙지방법원  귀중", "낼 법원")):
        hit(old, "", STOP, word)

    hit("갑 제2호증의 1, 2", "갑 제2호증의 1, 3", LOOK, "가지번호")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        secret = "가상비공개자료"
        for name in ("갑 제1호증", "갑2-1", ".갑3", "갑 제2호증의 2"):
            (root / f"{name}_{secret}.pdf").touch()
        (root / "갑4").mkdir()

        def attached(draft=GOOD):
            result = check(draft, today, attachments=root)
            message = report(*result)
            assert secret not in message and str(root) not in message
            return message

        assert attached() == report("소장", [])
        combined = list(attachment_issues(root, {("갑", 1, None): 0, ("갑", 2, None): 1}))
        assert len(combined) == 1 and combined[0][0] == LOOK and "나눈 자료" in combined[0][2]
        table = "| 호증 | 서증명 |\n| 갑 1 | 자료 |\n| 갑 2-1 | 자료 |\n| 갑 2-2 | 자료 |"
        assert "첨부" not in attached(table) and "건너뛰었습니다" not in attached(table)
        assert "갑 제2호증의 2 번호가 증거 목록에 없습니다" in attached(table.replace("갑 2-2", "갑 2-3"))
        assert "인용이 보이지" in attached(GOOD.replace("갑 제2호증의 1, 2", "갑 제2호증의 1"))
        assert "갑 제3호증에 맞는 첨부 파일이 없습니다" in attached(GOOD.replace("갑 제1호증", "갑 제3호증"))
        assert "건너뛰었습니다" in attached("제목만 있는 초안")
        (root / f"갑1_{secret}.jpg").touch()
        (root / f"을1_{secret}.jpg").touch()
        (root / f"{secret}.jpg").touch()
        message = attached()
        assert "갑 제1호증 파일이 2개" in message and "을 제1호증 번호가 증거 목록에 없습니다" in message
        assert "읽지 못한 파일이 1개" in message
    joined = GOOD.replace("확인증\n2. 갑", "확인증 / 갑")
    assert joined != GOOD and check(joined, today) == ("소장", []), check(joined, today)
    fake = "900101-" + "1234567"  # 시험용으로 지어낸 번호
    kind, got = check(GOOD.replace("서울 어느 길 1", fake), today)
    text = report(kind, got)
    assert "3번째 줄: 주민등록번호" in text and "900101" not in text and "1234567" not in text
    assert text.split("\n")[-1] == LAST

    crime = ("# 고 소 장\n## 1. 고소인\n- 성명: 박하늘\n## 2. 피고소인\n- 성명불상\n## 3. 고소취지\n처벌하여 주시기 바랍니다.\n"
             "## 4. 범죄사실\n2026년 10월 1일 때렸습니다.\n## 6. 증거자료\n- 사진\n2026년 12월 1일\n고소인 박하늘\n서울강남경찰서 귀중\n")
    assert check(crime, today) == ("고소장", []), check(crime, today)
    for old, word in (("## 1. 고소인", "고소인 항목"), ("## 2. 피고소인", "피고소인"), ("## 4. 범죄사실", "범죄사실"), ("## 6. 증거자료", "증거 항목"),
                      ("## 3. 고소취지\n처벌하여 주시기 바랍니다.", "고소이유"), ("서울강남경찰서 귀중", "낼 기관")):
        hit(old, "", STOP, word, crime)
    order = GOOD.replace("소  장\n", "지급명령신청서\n").replace("원고", "채권자").replace("피고", "채무자").replace("입 증 방 법", "")
    assert check(order, today) == ("지급명령신청서", []), check(order, today)
    memo = "3월 10일에 삼백만 원 빌려줌. 변제기 27.3.31. 월 2천만, 계좌 1234"
    assert check(GOOD, today, memo) == ("소장", []), check(GOOD, today, memo)
    for said in ("2026-03-10, 2027-03-31, 3000000원, 20,000,000원", "3/10, 2027년 3월 31일, 300만원, 0.2억"):
        assert check(GOOD, today, said) == ("소장", []), check(GOOD, today, said)
    got = check(GOOD.replace("돈을 빌려주었습니다", "4월 2일에 5만원을 더 빌려주었습니다"), today, memo)
    assert [(n, msg.split()[3]) for _, n, msg in got[1]] == [(8, "액수가"), (8, "날짜가")], got
    text = report(*got)
    assert "4월" not in text and "5만" not in text

    for line, want in (("누구인지 모르지만 5만원을 보냈습니다", ({50000}, set())), ("12월25일에 만났습니다", (set(), {(12, 25)})),
                       ("2026년11월13일에 만났습니다", (set(), {date(2026, 11, 13)})), ("소장 인지 5,000원, 98다59118 2000. 1. 1.", (set(), set()))):
        assert unsaid(line, memo_values("")) == want, (line, unsaid(line, memo_values("")))
    for line in ("2천만원", "10시30분 2026. 3. 1.", "14시05분에 2026. 3. 1.", "101동1203호 2026. 3. 1.",
                 "2026. 3. 3. 12나3456 차량", "123허4567 2026. 3. 3.",
                 "인지하지 못한 채 700만원", "인지 없이 500만원"):
        assert any(unsaid(line, memo_values("1억 2천만원"))), line
    for line in ("2024카단1234", "2024타채100", "2024머123", "2019헌바1", "2024초기12", "2014다206983", "97다43468",
                 "2025무565", "2023구합202", "2024동버12", "2024준재가단12"):
        assert unsaid(line + " 2024. 3. 3.", memo_values("")) == (set(), set()), line
    assert unsaid("인지대 5,000원, 인지 1,000원", memo_values("")) == (set(), set())
    money_table = ["| 구분 | 금액 | 누계 |", "|---|---|---|", "| a | 100만원 | 100만원 |", "| b | 200만원 | 300만원 |", "| 총액 | 400만원 | 300만원 |"]
    assert bad_sums(money_table) == [5] and bad_sums([r.replace("400만원", "300만원") for r in money_table]) == []

    assert bad_sums("| 항목 | 금액 |\n|---|---|\n| 근속 | 610일 |\n| 퇴직금 | 100원 |\n| 합계 | 100원 |".split("\n")) == []

    import verify_citations  # 버린 인자를 "없음 0건"으로 넘기지 않는지. 접속하지 않는다
    for args in (["없는파일.md"], ["--help"], ["scripts/law.py", "--since", "2026-12-25"]):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            assert verify_citations.main(args) == 2, args

    real, asked = verify_citations.fetch, []  # 접속이 막히면 한 번만 묻고 3 으로 끝나는지
    for answer in (TimeoutError("timed out"), "차단 안내"):
        def fake(url, data=None, timeout=40, answer=answer):
            asked.append(url)
            if isinstance(answer, Exception):
                raise answer
            return answer
        verify_citations.fetch = fake
        with contextlib.redirect_stdout(io.StringIO()):
            assert verify_citations.main([str(verify_citations.ROOT / "README.md")]) == 3, answer
    verify_citations.fetch = real
    assert len(asked) == 2
    for label, want in (("대법원 2025. 9. 9. 자 2025무565 결정", ["2025무565"]), ("청주지방법원 2023구합202", ["2023구합202"]),
                        ("2010다18829, 2019헌바1", ["2010다18829", "2019헌바1"]), ("대법원 2025. 9. 9. 자 결정", []),
                        ("형사소송법 제59조의2", []), ("민사소송규칙 §73의3", []), ("2025년3월 판결", [])):
        assert verify_citations.CASENO.findall(label) == want, label
    for n, art, want in (  # 끝자리만 맞는 수치를 맞다고 하지 않는지
        ("5,000원", "1만5천원", False), ("6개월", "16개월", False), ("6,000원", "건당 6천원", True), ("6개월", "6월 이내", True), ("20일", "한 차례만 20일을", True),
    ):
        assert verify_citations.has(n, art) == want, (n, art)
    assert verify_citations.verified("# 설명\na.md | 민법 제1조 | 6개월, 1,000원 | 까닭") == {
        ("a.md", "민법 제1조", frozenset({"6개월", "1000원"}))}
    try:  # 형식이 틀린 줄은 그 줄을 알려 준다
        verify_citations.verified("a.md | 민법 제1조 | 6개월")
        raise AssertionError("칸이 모자란 줄을 받아들임")
    except ValueError as exc:
        assert "a.md | 민법 제1조 | 6개월" in str(exc)
    for text, want in (("6월 이내", "6개월이내"), ("2026년 6월 1일", "2026년6월1일"), ("매년 6월 1일", "매년6월1일"), ("12월 말일", "12월말일"),
                       ("6천원", "6000원"), ("5천만 원", "50000000원"), ("5,000만원", "50000000원")):
        assert verify_citations.norm(text) == want, text
    # 다른 줄 때문에 적어 둔 10년이 5년을 10년으로 잘못 고친 줄을 숨기지 않는지
    keep = {k: getattr(verify_citations, k) for k in ("ROOT", "VERIFIED", "blocked", "law_text")}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        verify_citations.ROOT, verify_citations.VERIFIED = root, root / "목록.txt"
        verify_citations.blocked, verify_citations.law_text = lambda: None, lambda name: "제2조(폭행 등) 2분의 1까지 가중한다."
        verify_citations.VERIFIED.write_text("a.md | 폭처법 제2조 | 5년 | 계산\na.md | 폭처법 제2조 | 10년, 6개월 | 계산\n", encoding="utf-8")
        for term, want in (("5년", 0), ("10년", 1)):
            (root / "a.md").write_text(f"공동폭행 [제2조](https://www.law.go.kr/법령/폭처법/제2조) {term}\n"
                                       "공동상해 [제2조](https://www.law.go.kr/법령/폭처법/제2조) 10년. 가중하면 10년 6개월\n", encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                verify_citations.main([str(root / "a.md")])
            assert out.getvalue().count("CHECK") == want, (term, out.getvalue())
    for k, old in keep.items():
        setattr(verify_citations, k, old)

    for new in ("그런 사실이 없습니다", "받은 적 없어요", "돈을 받은 적이 없습니다"):
        hit("돈을 빌려주었습니다", new, LOOK, "단정하는 말")
    for new in ("증거가 없습니다", "처음부터 빌려주었습니다", "통일이 없습니다", "내일이 없습니다"):
        assert not any("단정" in msg for _, _, msg in check(GOOD.replace("돈을 빌려주었습니다", new), today)[1]), new

    table = "| 날짜 | 금액 |\n|---|---|\n| 1일 | 1,000원 |\n| 2일 | 2,000원 |\n| **합계** | **3,000원** |\n"
    assert bad_sums(table.split("\n")) == []
    assert bad_sums(table.replace("**3,000원**", "보낸 돈 4,000원").split("\n")) == [5]
    assert bad_sums(table.replace("2,000원", "[ ]원").split("\n")) == []
    hit("2026. 12. 28.\n", table.replace("3,000원", "4,000원") + "2026. 12. 28.\n", LOOK, "합계")
    hit("돈을 빌려주었습니다", "한 번도 갚지 않았습니다", LOOK, "단정하는 말")
    print("자체 점검을 통과했습니다.")


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="서류 초안의 형식을 점검합니다. " + LAST)
    p.add_argument("file", nargs="?", help="점검할 md 나 txt 파일. 표준입력은 -")
    p.add_argument("--today", type=date.fromisoformat, default=date.today(), help="오늘 날짜(예: 2026-12-25)")
    p.add_argument("--facts", metavar="메모", help="내가 적은 사실 메모(md, txt). 여기에 없는 금액과 날짜를 알립니다. "
                   "원을 안 붙인 금액, 두 자리 연도 날짜, 수수료·인지·송달료 줄, 이하·이상 같은 기준 금액, "
                   "선고일과 사건번호가 있는 줄의 날짜는 보지 않습니다")
    p.add_argument("--attachments", metavar="증거폴더", help="폴더 바로 아래 일반 파일의 이름 앞 번호(갑 제1호증, 갑 제2호증의 1, 갑2-1 등)를 목록과 비교합니다. 숨김 파일과 링크는 제외하며 파일 내용은 읽지 않습니다.")
    p.add_argument("--self-test", action="store_true", help="이 스크립트가 제대로 도는지 봅니다")
    a = p.parse_args()
    if a.self_test:
        return self_test()
    if not a.file:
        p.error("점검할 파일을 적어 주세요")
    try:
        text = read(a.file)
        facts = read(a.facts) if a.facts else None
        kind, found = check(text, a.today, facts, a.attachments)
    except (OSError, ValueError):
        print("초안·메모 파일 또는 첨부 폴더를 읽지 못했습니다. 경로와 권한, 파일 형식을 확인하세요.", file=sys.stderr)
        return 2
    print(report(kind, found))
    return 1 if any(lv == STOP for lv, _, _ in found) else 0


if __name__ == "__main__":
    sys.exit(main())
