"""완성한 서류를 법원 규격에 맞춘 워드(docx)와 한글(hwpx) 파일로 바꾸고, 빠지거나 바뀐 글자가 없는지 대조한다.

  py scripts/to_office.py 내서류.md                      docx 와 hwpx
  py scripts/to_office.py 내서류.md --to docx            워드만(이음오피스 없이 된다)
  py scripts/to_office.py 내서류.md --check 고친것.hwpx   고친 파일의 글자를 원문과 대조만 한다
  py scripts/to_office.py --self-test

모양은 민사소송규칙 제4조를 따른다: A4, 여백 위 45·좌우 20·아래 30mm, 12포인트, 1.5줄.
hwpx 는 이음오피스(https://github.com/pblsketch/ieumoffice)가 바꾼다. 내 컴퓨터 안에서만 돌고 밖으로 보내지 않는다.
줄 첫머리의 날짜와 번호가 목록 기호로 해석되지 않도록 docx를 먼저 만들어 넘긴다.
원문과 변환본의 내용은 출력하지 않고 공백을 제외한 글자 위치로 차이를 알린다.
글자가 하나라도 다르면 "확인필요-" 이름으로 남기고 종료 코드 1.
표준 라이브러리만 쓴다. 이음오피스 명령의 위치가 다르면 환경 변수 IEUMOFFICE 에 적는다.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

CENTER = 16      # 앞을 이만큼 넘게 띄운 짧은 줄은 제목, 날짜, 서명, 법원 이름이라 가운데에 놓는다
FULL = 56        # 글자 폭이 이보다 긴 줄은 자리가 모자라 줄을 바꾼 것으로 보고 다음 줄과 잇는다
SPACE = 120      # 12포인트 글자에서 빈칸 하나의 너비(twip)
MARK = re.compile(r"(?:\d{1,2}(?:-\d+)?[.)]|\(\d{1,2}\)|[가-하][.)]|[①-⑳]|[-·※○□•])\s+")
# 이렇게 시작하는 줄은 앞줄과 잇지 않는다. 날짜는 "2026. 3. 31.로"처럼 글이 이어지면 잇는다.
START = re.compile(r"\||\[|<|갑 제|을 제|라는 |[^\s:]{1,10}:|\d{4}\. ?\d{1,2}\. ?\d{1,2}\.(?:\s|$)|" + MARK.pattern)
FENCE = re.compile(r"^[ \t]*```(?:text|txt|md|markdown)?[ \t]*$", re.M)
# 가운데 줄 가운데 소제목이 아닌 것: 날짜, 빈칸, 서명, 법원 이름
NOT_HEAD = re.compile(r"[\d○\[\](]|\S\s{3,}\S\S|귀중|귀하|^(?:위 )?(?:원고|피고|고소인|피고소인|신청인|채권자|채무자|청구인|피의자|피고인|진정인|작성자)\s")
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def width(s):
    return sum(2 if unicodedata.east_asian_width(c) in "WFA" else 1 for c in s)


def indent(s):
    return len(s) - len(s.lstrip(" "))


def load(path):
    """글을 읽는다. 못 읽으면 까닭을 알리고 멈춘다."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        sys.exit(f"파일을 열지 못했습니다: {path}")
    for code in ("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp949"):
        try:
            text = raw.decode(code)
        except UnicodeDecodeError:
            continue
        if code == "cp949":
            print("확인: 옛 한글 형식(ANSI)으로 저장된 파일로 보고 읽었습니다. 글자가 깨졌으면 UTF-8로 다시 저장하세요.")
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        bad = re.search("[^\t\n\\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", text)
        if bad:
            sys.exit(f"{text.count(chr(10), 0, bad.start()) + 1}번째 줄에 보이지 않는 특수 글자가 있습니다. 그 줄을 지우고 다시 적어 주세요.")
        return text
    sys.exit("글자를 읽지 못했습니다. 메모장에서 UTF-8로 다시 저장해 주세요.")


def body_lines(text):
    """코드 상자 표시(백틱 세 개)만 있는 줄을 빼고 모든 줄을 그대로 둔다."""
    lines = [l.expandtabs(4).rstrip() for l in text.split("\n") if not FENCE.fullmatch(l)]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return lines


def joins(para, prev, s, pad):
    """앞줄에서 자리가 모자라 넘어온 줄인가."""
    if para[0] != "body" or width(prev) < FULL or START.match(s) or "   " in s or "   " in prev.strip() or "(서명" in prev:
        return False
    if MARK.match(para[2]) and pad <= para[1]:
        return False
    if pad == indent(prev) and prev.endswith(("다.", "라.", ")", "]", ":")):
        return False
    return pad >= indent(prev)


def paragraphs(lines):
    """[종류, 들여쓰기, 글]. 종류는 title, head, center, body, blank."""
    out = []
    prev = ""
    for line in lines:
        s, pad = line.strip(), indent(line)
        if not s:
            out.append(["blank", 0, ""])
        elif pad >= CENTER and width(s) < FULL:
            first = all(p[0] == "blank" for p in out)
            head = not prev and not NOT_HEAD.search(s)
            out.append(["title" if first else "head" if head else "center", pad, s])
        elif out and joins(out[-1], prev, s, pad):
            out[-1][2] += " " + s
        else:
            out.append(["body", pad, s])
        prev = line
    return out


def split_blanks(text, depth=0):
    """[(글, 빈칸인가)], 남은 깊이. 겹친 대괄호는 바깥까지 한 덩어리로 본다."""
    out, now = [], ""
    for c in text:
        if c == "[" and depth == 0:
            out.append((now, False))
            now = ""
        now += c
        if c == "[":
            depth += 1
        elif c == "]" and depth:
            depth -= 1
            if depth == 0:
                out.append((now, True))
                now = ""
    out.append((now, depth > 0))
    return [x for x in out if x[0]], depth


def make_docx(paras, path):
    depth = 0

    def runs(text, props=""):
        # 아직 안 채운 [빈칸]은 노랗게 칠해 내기 전에 눈에 띄게 한다. 다음 줄까지 이어지는 빈칸도 칠한다.
        nonlocal depth
        parts, depth = split_blanks(text, depth)
        mark = '<w:highlight w:val="yellow"/>'
        return "".join(f'<w:r><w:rPr>{props}{mark if blank else ""}</w:rPr><w:t xml:space="preserve">{escape(t)}</w:t></w:r>'
                       for t, blank in parts)

    line = '<w:spacing w:before="0" w:after="0" w:line="360" w:lineRule="auto"/>'
    body = []
    for kind, pad, text in paras:
        if kind == "blank":
            depth = 0
            body.append('<w:p><w:pPr><w:spacing w:line="240" w:lineRule="auto"/></w:pPr></w:p>')
        elif kind in ("title", "head"):
            size = 36 if kind == "title" else 28
            body.append(f'<w:p><w:pPr><w:keepNext/>{line}<w:jc w:val="center"/></w:pPr>'
                        f'{runs(text, f"<w:b/><w:sz w:val={chr(34)}{size}{chr(34)}/><w:szCs w:val={chr(34)}{size}{chr(34)}/>")}</w:p>')
        elif kind == "center":
            body.append(f'<w:p><w:pPr>{line}<w:jc w:val="center"/></w:pPr>{runs(text)}</w:p>')
        else:
            m = MARK.match(text)
            hang = width(m.group()) * SPACE if m else 0
            body.append(f'<w:p><w:pPr>{line}<w:ind w:left="{pad * SPACE + hang}" w:hanging="{hang}"/></w:pPr>{runs(text)}</w:p>')
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg = "http://schemas.openxmlformats.org/package/2006"
    typ = "application/vnd.openxmlformats-officedocument.wordprocessingml"
    mm = lambda v: round(v * 1440 / 25.4)
    field = ('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
             '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>1</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>')
    files = {
        "[Content_Types].xml": f'{head}<Types xmlns="{pkg}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            f'<Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="{typ}.document.main+xml"/>'
            f'<Override PartName="/word/styles.xml" ContentType="{typ}.styles+xml"/><Override PartName="/word/footer1.xml" ContentType="{typ}.footer+xml"/></Types>',
        "_rels/.rels": f'{head}<Relationships xmlns="{pkg}/relationships"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/_rels/document.xml.rels": f'{head}<Relationships xmlns="{pkg}/relationships"><Relationship Id="rId1" Type="{rel}/styles" Target="styles.xml"/>'
            f'<Relationship Id="rId2" Type="{rel}/footer" Target="footer1.xml"/></Relationships>',
        "word/styles.xml": f'{head}<w:styles xmlns:w="{W}"><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="바탕" w:hAnsi="바탕" w:eastAsia="바탕" w:cs="바탕"/>'
            '<w:sz w:val="24"/><w:szCs w:val="24"/><w:lang w:val="ko-KR" w:eastAsia="ko-KR"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>'
            '<w:spacing w:before="0" w:after="0" w:line="360" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
            '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style></w:styles>',
        "word/footer1.xml": f'{head}<w:ftr xmlns:w="{W}"><w:p><w:pPr><w:jc w:val="center"/></w:pPr>{field}</w:p></w:ftr>',
        "word/document.xml": f'{head}<w:document xmlns:w="{W}" xmlns:r="{rel}"><w:body>{"".join(body)}<w:sectPr><w:footerReference w:type="default" r:id="rId2"/>'
            f'<w:pgSz w:w="{mm(210)}" w:h="{mm(297)}"/><w:pgMar w:top="{mm(45)}" w:right="{mm(20)}" w:bottom="{mm(30)}" w:left="{mm(20)}" '
            f'w:header="{mm(15)}" w:footer="{mm(15)}" w:gutter="0"/></w:sectPr></w:body></w:document>',
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)


def read_back(path):
    """docx 나 hwpx 본문의 글자를 문단마다 읽는다. 쪽 번호가 든 머리말과 꼬리말은 뺀다."""
    def walk(node, tag):
        for child in node:
            name = child.tag.rsplit("}", 1)[-1]
            if name in ("header", "footer"):
                continue
            if name == tag:
                yield child
            else:
                yield from walk(child, tag)

    with zipfile.ZipFile(path) as z:
        if path.lower().endswith(".docx"):
            names = ["word/document.xml"]
        else:
            names = sorted((n for n in z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n)),
                           key=lambda n: int(re.search(r"\d+", n).group()))
        return ["".join("".join(t.itertext()) for t in walk(p, "t"))
                for n in names for p in walk(ET.fromstring(z.read(n)), "p")]


def differences(before, after):
    """빈칸과 줄바꿈만 빼고 처음부터 끝까지 한 글자씩 견준다."""
    a, b = (re.sub(r"\s+", "", "".join(x)) for x in (before, after))
    if a == b:
        return ""
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return f"  공백 제외 {i + 1}번째 글자부터 다릅니다. 원문 {len(a)}자, 파일 {len(b)}자입니다."


def disguised(path):
    """글자는 같아도 화면에서 다르게 보이게 하는 것을 찾는다."""
    found = set()
    name = lambda e: e.tag.rsplit("}", 1)[-1]
    attr = lambda e, k: next((v for n, v in e.attrib.items() if n.rsplit("}", 1)[-1] == k), None)
    with zipfile.ZipFile(path) as z:
        roots = {n: ET.fromstring(z.read(n)) for n in z.namelist() if re.fullmatch(r"(word|Contents)/\w+\.xml", n)}
    for file, root in roots.items():
        if file.startswith("word/"):
            for e in root.iter():
                if name(e) in ("vanish", "strike", "dstrike", "numPr", "del", "ins") and attr(e, "val") not in ("0", "false"):
                    found.add({"vanish": "숨긴 글자", "numPr": "자동 번호", "del": "변경 추적", "ins": "변경 추적"}.get(name(e), "취소선"))
        areas = [root] if re.match(r"word/(header|footer)", file) else [e for e in root.iter() if name(e) in ("header", "footer")]
        if any(re.sub(r"[\d\s/-]", "", "".join(t.itertext())) for a in areas for t in a.iter() if name(t) == "t"):
            found.add("머리말이나 꼬리말의 글")
    styles = roots.get("Contents/header.xml")
    if styles is not None:
        used = {k: {attr(e, k) for n, x in roots.items() if "section" in n for e in x.iter()} for k in ("charPrIDRef", "paraPrIDRef")}
        for e in styles.iter():
            if name(e) == "charPr" and attr(e, "id") in used["charPrIDRef"]:
                if any(name(c) == "strikeout" and attr(c, "shape") not in (None, "NONE", "3D") for c in e):
                    found.add("취소선")
            if name(e) == "paraPr" and attr(e, "id") in used["paraPrIDRef"]:
                if any(name(c) == "heading" and attr(c, "type") not in (None, "NONE") for c in e.iter()):
                    found.add("자동 번호")
    return sorted(found)


def check(original, path):
    if not path.lower().endswith((".docx", ".hwpx")):
        sys.exit("docx 와 hwpx 파일만 대조합니다. hwp 는 한글에서 hwpx 로 저장해 주세요.")
    try:
        diff, odd = differences(original, read_back(path)), disguised(path)
    except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError):
        sys.exit(f"파일을 열지 못했습니다: {path}")
    if diff:
        print(f"글자가 다릅니다: {path}\n{diff}")
    if odd:
        print(f"글자가 다르게 보일 수 있습니다: {', '.join(odd)}. 파일을 열어 확인하세요.")
    if not diff and not odd:
        print(f"글자 대조 통과: {path}")
    return 1 if diff or odd else 0


def convert(tool, src, dst):
    try:
        r = subprocess.run([tool, "convert", src, "--to", "hwpx", "--out", dst],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"이음오피스를 실행하지 못했습니다({type(e).__name__})."
    if r.returncode:
        return f"이음오피스 변환 실패(종료 코드 {r.returncode})."
    if not os.path.isfile(dst):
        return "이음오피스에서 HWPX 파일을 만들지 못했습니다."
    return ""


def self_test():
    rows = ["   | 속인 행위 | 2026. 3. 1. 물건을 보내겠다고 거짓말함 | 증거 1 3쪽 |", "   | 다음 행 | 증거 2 |"]
    assert len(paragraphs(rows)) == 2
    text = ("```\n" + " " * 28 + "소  장\n\n원고  김갑동\n\n" + " " * 26 + "청 구 원 인\n\n"
            "1. 원고는 피고에게 20,000,000원을 이자 연 6%, 갚기로 한 날을 정하여 변제기\n   2026. 3. 31.로 정하여 <빌려주고> & 받았습니다.\n"
            "2. 증거는 [번호]입니다.\n\n" + " " * 30 + "○○지방법원  귀중\n```\n")
    lines = body_lines(text)
    paras = paragraphs(lines)
    assert [p[0] for p in paras if p[0] != "blank"] == ["title", "body", "head", "body", "body", "center"], paras
    assert "변제기 2026. 3. 31.로" in paras[6][2], paras
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "a.docx")
        make_docx(paras, path)
        got = read_back(path)
    assert not differences(lines, got)
    assert differences(lines, [g.replace("2026. ", "") for g in got]), "빠진 연도를 못 잡음"
    assert differences(lines, got[:-1]), "빠진 줄을 못 잡음"
    for odd in ("```ABC-1\n본문", "```원고는 돈을 빌려주었다.\n본문", "```청구취지```\n본문", "``` 피고는 갚지 않았다. ```\n본문"):
        assert body_lines(odd) == odd.split("\n"), "백틱이 붙은 글을 버림"
    long = "2. 소송비용 중 3분의 2는 원고가, 나머지는 피고가 각각 부담하는 것으로 한다."
    assert len(paragraphs([long, "라는 판결을 구합니다."])) == 2, "맺음말이 앞줄에 붙음"
    assert split_blanks("가 [나 [다] 라] 마")[0] == [("가 ", False), ("[나 [다] 라]", True), (" 마", False)]
    message = differences(["가 나\n다원본"], ["가나다수정본"])
    assert "4번째" in message and "원본" not in message and "수정본" not in message
    assert "3번째" in differences(["가나"], ["가나다"])
    assert "3번째" in differences(["가나다"], ["가나"])
    assert not differences(["가 나"], ["가\n나"])
    print("자체 점검을 통과했습니다.")
    return 0


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="서류를 워드·한글 파일로 바꾸고 글자를 대조한다")
    ap.add_argument("file", nargs="?")
    ap.add_argument("--to", choices=["docx", "hwpx"], action="append", help="적지 않으면 둘 다")
    ap.add_argument("--check", metavar="파일", help="이미 있는 docx·hwpx 의 글자를 원문과 대조만 한다")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.file:
        ap.error("바꿀 파일 이름을 적어 주세요")
    text = load(a.file)
    lines = body_lines(text)
    original = [FENCE.sub("", text)]  # 대조는 줄을 다듬기 전의 글로 한다
    if not lines:
        sys.exit("파일이 비어 있습니다.")
    if a.check:
        return check(original, a.check)
    marks = [str(i) for i, l in enumerate(lines, 1) if re.match(r"\s*(#{1,6} |\|.*\||> )|.*(\*\*|```)", l)]
    if marks:
        print(f"확인: 마크다운 기호(#, **, |, >, ```)가 글자 그대로 들어갑니다. {', '.join(marks[:10])}번째 줄")
    blanks = depth = 0
    for l in lines:
        parts, left = split_blanks(l, depth)
        blanks += sum(b for _, b in parts) - (1 if depth and parts and parts[0][1] else 0)
        depth = left if l else 0
    if blanks:
        print(f"확인: 안 채운 [빈칸]이 {blanks}곳 있습니다. 파일에 노랗게 칠했습니다.")
    stem = re.sub(r"\.(md|markdown|txt)$", "", os.path.abspath(a.file), flags=re.I)
    targets = [f"{stem}.{ext}" for ext in dict.fromkeys(a.to or ["docx", "hwpx"])]
    names = targets + [os.path.join(os.path.dirname(t), "확인필요-" + os.path.basename(t)) for t in targets]
    exist = [t for t in names if os.path.lexists(t)]
    if exist:
        sys.exit("이미 있는 파일은 덮어쓰지 않습니다. 옮기거나 이름을 바꿔 주세요: " + ", ".join(exist))
    tool = os.environ.get("IEUMOFFICE") or shutil.which("ieumoffice")
    failed = False
    with tempfile.TemporaryDirectory() as tmp:
        docx, hwpx = os.path.join(tmp, "out.docx"), os.path.join(tmp, "out.hwpx")
        make_docx(paragraphs(lines), docx)
        for target in targets:
            made = docx
            if target.endswith(".hwpx"):
                error = convert(tool, docx, hwpx) if tool else "이음오피스가 없습니다: https://github.com/pblsketch/ieumoffice"
                if error:
                    print(f"한글 파일은 만들지 못했습니다. {error}\n설치하거나 고친 뒤 터미널을 새로 열고 --to hwpx 를 붙여 다시 돌려 주세요.")
                    failed = True
                    continue
                made = hwpx
            try:
                diff = differences(original, read_back(made))
            except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError):
                print("변환본을 읽지 못해 저장하지 않았습니다. 원본을 보관하고 다시 변환하세요.")
                failed = True
                continue
            if diff:
                failed = True
                target = os.path.join(os.path.dirname(target), "확인필요-" + os.path.basename(target))
            try:
                with open(made, "rb") as src, open(target, "xb") as dest:
                    shutil.copyfileobj(src, dest)
            except FileExistsError:
                print("변환 중 같은 이름의 파일이 생겼습니다. 덮어쓰지 않았습니다.")
                failed = True
                continue
            except OSError:
                print("저장하지 못했습니다. 일부만 저장된 파일은 제출하지 마세요.")
                failed = True
                continue
            if diff:
                print(f"글자가 다릅니다. 내지 마세요: {target}\n{diff}")
            else:
                print(f"글자 대조 통과: {target}")
    print("파일을 열어 쪽 나눔, 서명 자리, 별지를 직접 확인하세요.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
