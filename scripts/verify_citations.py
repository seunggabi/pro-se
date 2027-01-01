"""문서의 law.go.kr 조문 링크를 현행 법령 본문과 대조한다.

law.go.kr 은 없는 조문 주소에도 HTTP 200 을 준다. 그래서 링크가 열리는지만 봐서는
검증이 안 된다. 이 스크립트는 법령 본문을 직접 받아서 다음 두 가지를 본다.

1. 현행 조문이 있는가. 시행 예정 조문은 링크 앞 YYYY-MM-DD부터와 시행일이 맞는가 (없으면 MISSING)
2. 링크가 있는 줄에 적힌 수치(3개월, 20년, 5천만원 등)가 그 조문 본문에 나오는가
   여러 법령 링크가 있으면 단독 괄호 인용 바로 앞의 기간만 대조한다. 준용 조문과 계산값은 제외한다.
   (안 나오면 CHECK: 사람이 읽어 볼 줄. 다른 조문의 수치를 같이 적은 줄도 걸린다.
   원문과 대조해 verified_numbers.txt 에 적은 것은 다시 알리지 않는다)

끝날 때의 값: 0 문제없음, 1 없음이 있음, 2 인자가 틀림, 3 law.go.kr 접속이 막힘
요청은 한 번에 하나씩 보내고, 같은 주소는 한 번만 받으며(처음의 접속 확인은 따로), 실패해도 다시 보내지 않는다.

실행: py scripts/verify_citations.py   (저장소 루트에서, 표준 라이브러리만 사용)
      py scripts/verify_citations.py cases/civil/파일.md ...   적은 md 만 대조
      py scripts/verify_citations.py --since 2026-12-25       기준일 뒤에 시행된 법령과 그 법령을 쓴 문서
"""
import datetime
import html
import pathlib
import re
import sys
import time
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
UA = {"User-Agent": "Mozilla/5.0"}
LINK = re.compile(r"https://www\.law\.go\.kr/법령/([^/)\s]+)(?:/(제\d+조(?:의\d+)?))?")
# 줄에서 뽑을 수치: 기간과 금액
NUM = re.compile(r"\d[\d,]*\s?(?:년|개월|주|일|만원|천만원|억원|원)|[일이삼사오육칠팔구십백천]+(?:천만|백만|만)원")
VERIFIED = ROOT / "scripts" / "verified_numbers.txt"
_cache = {}


def fetch(url, data=None, timeout=40):
    """law.go.kr 은 가끔 응답이 끊기거나 404를 준다. 쉬었다가 두 번 더 물어보고, 그래도 안 되면 마지막 오류를 낸다."""
    req = urllib.request.Request(url, data=data, headers=UA)
    for wait in (5, 20, None):
        try:
            return urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "ignore")
        except OSError:  # URLError, HTTPError, 시간 초과가 모두 여기에 든다
            if wait is None:
                raise
            time.sleep(wait)


def blocked():
    """접속이 막혔으면 까닭, 아니면 None. 막힌 곳에서 인용마다 40초씩 기다리지 않게 먼저 한 번만 물어본다."""
    try:
        page = fetch("https://www.law.go.kr/" + urllib.parse.quote("법령/민법"), timeout=15)
    except Exception as exc:
        return str(exc) or type(exc).__name__
    return None if "frm_lsiSeq" in page else "법령 화면이 아닌 응답이 옴"


def verified(text):
    """원문과 대조해 둔 (문서, 조문, 한 줄의 수치 묶음). 형식은 verified_numbers.txt 머리에 있다."""
    done = set()
    for row in text.splitlines():
        if row and not row.startswith("#"):
            try:
                doc, art, nums, _why = row.split(" | ")
            except ValueError:
                raise ValueError(f"{VERIFIED.name} 의 칸이 네 개가 아님: {row}") from None
            done.add((doc, art, frozenset(map(norm, nums.split(", ")))))
    return done


def law_text(name):
    """법령 전체 본문을 평문으로 돌려준다. 못 받으면 빈 문자열."""
    if name not in _cache:
        try:
            page = fetch("https://www.law.go.kr/" + urllib.parse.quote("법령/" + name))
            seq = re.search(r'id="frm_lsiSeq"[^>]*value="(\d+)"', page)
            ef = re.search(r'id="frm_efYd"[^>]*value="(\d+)"', page)
            if not seq:
                _cache[name] = ""
                return ""
            body = urllib.parse.urlencode({
                "lsiSeq": seq.group(1), "efYd": ef.group(1) if ef else "",
                "urlMode": "lsInfoR", "nwJoYnInfo": "Y", "ancYnChk": "0",
            }).encode()
            raw = fetch("https://www.law.go.kr/LSW/lsInfoR.do", body)
            raw = re.sub(r"<script.*?</script>|<style.*?</style>", "", raw, flags=re.S)
            _cache[name] = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw)))
        except Exception as exc:  # 네트워크 오류는 검증 실패로 센다
            print(f"FETCH-FAIL {name}: {exc}")
            _cache[name] = ""
    return _cache[name]


def article_versions(text, jo):
    """같은 번호로 이어지는 조문과 조문 끝에 붙은 시행일을 돌려준다."""
    heading = re.compile(r"제\d+조(?:의\d+)?\(")
    match = re.search(re.escape(jo) + r"\(", text)
    while match and match.group() == jo + "(":
        nxt = heading.search(text, match.end())
        body = text[match.start():nxt.start() if nxt else match.start() + 6000].strip()
        # 다음 장의 시행일이 같은 조문 앞에 붙기도 하므로 조 번호까지 대조한다.
        date = re.search(r"\[시행일\s*:\s*([^\]]+)\]\s*" + re.escape(jo) + r"(?!의\d|제\d|\s*제\d+항)", body)
        yield (date.group(1) if date else None), (body[:date.end()] if date else body)
        match = nxt


def article(text, jo):
    """현행 본문에서 시행 예정 조문은 수치 검증에 쓰지 않는다."""
    return next((body for date, body in article_versions(text, jo) if not date), None)


def cited_article(text, jo, before):
    """같은 줄의 직전 법령 링크 이후에 적은 시작일만 해당 조문에 적용한다."""
    dates = re.findall(r"(?<!\d)(\d{4}-\d{2}-\d{2})부터", before)
    if dates:
        scheduled = [(day, body) for day, body in article_versions(text, jo) if day]
        if scheduled:
            for day, body in scheduled:
                match = re.fullmatch(r"(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.", day.strip())
                if match and dates == [datetime.date(*map(int, match.groups())).isoformat()]:
                    return body, dates[0]
            return None, None
    return article(text, jo), None


def norm(s):
    """띄어쓰기와 쉼표를 빼고, 법문의 "6월"은 6개월로, "6천원"·"3만원"은 6000원·30000원으로 맞춘다. "6월 1일" 같은 날짜는 둔다."""
    s = re.sub(r"[\s,]", "", s)
    s = re.sub(r"(?<![\d년])(\d+)월(?![\d말초])", r"\1개월", s)
    s = re.sub(r"(\d)천(?=만?원)", r"\g<1>000", s)
    return re.sub(r"(\d)만원", r"\g<1>0000원", s)


def has(n, art):
    """수치 n 이 조문에 있나. 끝자리만 맞는 것은 없는 것으로 본다(16개월 속 6개월, 1만5천원 속 5천원)."""
    return re.search(r"(?<!\d)(?<!\d만)" + re.escape(norm(n)), norm(art)) is not None


def citation_numbers(line, link, art, multiple):
    if not multiple:
        return NUM.findall(re.sub(r"\[[^\]]*\]\([^)]*\)", "", line))
    # 금액은 감면율 등으로 계산되는 경우가 많고, 준용 조문에는 기간이 직접 나오지 않는다.
    if "준용" in art or "계산값" in line or not line.startswith("))", link.end()):
        return []
    before = line[:link.start()].replace("**", "")
    match = re.search(r"(?<![\d,.-])(\d+\s?(?:년|개월|주|일))(?:입니다)?\s*\(\[[^\]]+\]\($", before)
    return [match.group(1)] if match else []


# 모든 마크다운 링크. 판례로 볼지는 check_precedents 에서 고른다.
PREC = re.compile(r"\[([^\]]*)\]\((https?://[^)\s]+)\)")
PREC_URL = re.compile(r"law\.go\.kr/(?:LSW/(?:prec|detc)InfoP\.do|판례/)")  # detc = 헌법재판소 결정
# 사건번호: 2012도14516, 2025무565, 2023구합202 등. 사건부호는 많아서 늘어놓지 않고 "연도 + 한글 + 번호" 꼴로 찾는다.
# "제59조의2", "§73의3" 같은 조문과 날짜, "50동1203호"는 뺀다.
CASENO = re.compile(r"(?<!\d)(?:(?:19|20)\d\d|[5-9]\d)(?![조의년월일만시분]|[동층호]\d)[가-힣]{1,4}\d+")
DATE = re.compile(r"(\d{4})[.\-]\s?(\d{1,2})[.\-]\s?(\d{1,2})")


def prec_text(url):
    """판례 페이지를 평문으로 돌려준다."""
    if url not in _cache:
        try:
            scheme, rest = url.split("://", 1)
            raw = fetch(scheme + "://" + urllib.parse.quote(rest, safe="/?=&%"))
            raw = re.sub(r"<script.*?</script>|<style.*?</style>", "", raw, flags=re.S)
            _cache[url] = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw)))
        except Exception as exc:
            print(f"FETCH-FAIL {url}: {exc}")
            _cache[url] = ""
    return _cache[url]


def check_precedents(path, no, line, done):
    """판례 링크마다 링크 글자의 사건번호와 줄의 선고일이 판례 원문에 있는지 본다."""
    bad = good = 0
    links = [(lab, url) for lab, url in PREC.findall(line)
             if PREC_URL.search(urllib.parse.unquote(url)) or CASENO.search(lab)]
    for label, url in links:
        where = f"{path.relative_to(ROOT).as_posix()}:{no}"
        page = norm(prec_text(url))
        cases = CASENO.findall(label)
        if not page:
            print(f"MISSING {where} 판례 페이지를 못 읽음: {url}")
            bad += 1
            continue
        wrong = [c for c in cases if c not in page]
        if not cases:
            print(f"CHECK   {where} 링크 글자에 사건번호가 없음: {label}")
        if wrong:
            print(f"MISSING {where} 판례 원문에 없는 사건번호: {', '.join(wrong)} ({url})")
            bad += 1
            continue
        if len(links) == 1:
            dates = [f"{y}.{int(m)}.{int(d)}." for y, m, d in DATE.findall(line.replace(url, ""))]
            off = [d for d in dates if d not in page]
            if off and (path.relative_to(ROOT).as_posix(), label, frozenset(off)) not in done:
                print(f"CHECK   {where} 판례 원문에 없는 날짜: {', '.join(off)} ({label})")
        good += 1
    return good, bad


def documents(args):
    """(대조할 md, 버린 인자). 인자가 없으면 저장소 전체. 없는 파일, 저장소 밖, md 아닌 것은 버린다."""
    if not args:
        return sorted(p for p in ROOT.rglob("*.md") if ".bundle" not in p.relative_to(ROOT).parts), []  # .bundle: bundle.py 결과물
    paths, skipped = [], []
    for a in args:
        p = pathlib.Path(a).resolve()
        if p.suffix == ".md" and p.is_file() and p.is_relative_to(ROOT):
            paths.append(p)
        else:
            skipped.append(a)
            print(f"SKIP    저장소 안의 md 파일이 아니라 대조하지 않음: {a}", file=sys.stderr)
    return paths, skipped


def effective(text):
    """법령 본문 머리의 "[시행 2026. 3. 17.]". 읽지 못하면 None."""
    m = re.search(r"\[시행 (\d{4})\. ?(\d{1,2})\. ?(\d{1,2})\.\]", text[:500])
    return datetime.date(*map(int, m.groups())) if m else None


def since(day, paths):
    """day 뒤에 시행된 현행 법령과 그 법령을 링크한 문서. 법령 단위라 인용한 조문이 그대로여도 나온다."""
    used = {}
    for path in paths:
        for name, _ in LINK.findall(path.read_text(encoding="utf-8")):
            used.setdefault(urllib.parse.unquote(name), set()).add(path.relative_to(ROOT).as_posix())
    changed = unread = 0
    for name, docs in sorted(used.items()):
        ef = effective(law_text(name))
        if ef and ef <= day:
            continue
        changed += bool(ef)
        unread += not ef
        print(f"{'CHANGED' if ef else 'UNREAD '} {name} {f'시행 {ef}' if ef else '시행일을 못 읽음'}")
        print("".join(f"        {d}\n" for d in sorted(docs)), end="")
    print(f"\n법령 {len(used)}개, {day} 뒤 시행 {changed}개, 시행일 못 읽음 {unread}개")
    return 1 if unread else 0


def main(args):
    day = None
    if "--since" in args:
        i = args.index("--since")
        try:
            day = datetime.date.fromisoformat(args[i + 1])
        except (IndexError, ValueError):
            print("--since 뒤에 기준일을 2026-12-25 꼴로 적어 주세요.")
            return 2
        args = args[:i] + args[i + 2:]
    paths, skipped = documents(args)
    why = blocked() if paths else None
    if why:
        print(f"BLOCKED law.go.kr 접속이 막혀 대조하지 못함: {why}")
        return 3
    if day:
        code = since(day, paths)
        return 2 if skipped else code
    done = verified(VERIFIED.read_text(encoding="utf-8"))
    missing = check = ok = scheduled = 0
    prec_ok = 0
    start = time.monotonic()
    for i, path in enumerate(paths, 1):
        doc = path.relative_to(ROOT).as_posix()
        print(f"[{i}/{len(paths)}] {time.monotonic() - start:.0f}초 {doc}", file=sys.stderr, flush=True)
        for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            g, b = check_precedents(path, no, line, done)
            prec_ok += g
            missing += b
            previous = 0
            links = list(LINK.finditer(line))
            for link in links:
                name, jo = link.groups()
                before = line[previous:link.start()]
                previous = link.end()
                name = urllib.parse.unquote(name)
                text = law_text(name)
                where = f"{doc}:{no}"
                if not text:
                    print(f"MISSING {where} 법령을 못 찾음: {name}")
                    missing += 1
                    continue
                if not jo:
                    ok += 1
                    continue
                art, day = cited_article(text, jo, before)
                if art is None:
                    print(f"MISSING {where} {name} {jo} 현행 조문 또는 시행일이 일치하는 예정 조문이 없음")
                    missing += 1
                    continue
                if day:
                    print(f"SCHEDULED {where} {name} {jo} 시행 예정 {day}")
                    scheduled += 1
                else:
                    ok += 1
                numbers = citation_numbers(line, link, art, len(links) > 1)
                bad = [n for n in numbers if not has(n, art)]
                if bad and (doc, f"{name} {jo}", frozenset(map(norm, bad))) not in done:
                    print(f"CHECK   {where} {name} {jo} 본문에 없는 수치: {', '.join(bad)}")
                    check += 1
    print(f"\n조문 확인 {ok}건, 시행 예정 {scheduled}건, 판례 확인 {prec_ok}건, 없음 {missing}건, 수치 재확인 {check}건")
    return 2 if skipped else 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
