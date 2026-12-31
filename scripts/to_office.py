"""완성한 서류를 법원 규격에 맞춘 워드(docx)와 한글(hwpx) 파일로 바꾸고, 빠지거나 바뀐 글자가 없는지 대조한다.

  py scripts/to_office.py 내서류.md                      docx 와 hwpx
  py scripts/to_office.py 내서류.md --to docx            워드만(이음오피스 없이 된다)
  py scripts/to_office.py 내서류.md --check 고친것.hwpx   고친 파일의 글자를 원문과 대조만 한다
  py scripts/to_office.py --self-test

모양은 민사소송규칙 제4조를 따른다: A4, 여백 위 45·좌우 20·아래 30mm, 12포인트, 1.5줄.
hwpx 는 이음오피스(https://github.com/pblsketch/ieumoffice)가 바꾼다. 내 컴퓨터 안에서만 돌고 밖으로 보내지 않는다.
이음오피스에 md 를 바로 넣으면 줄 맨 앞의 "2026."을 목록 번호로 읽어 연도가 사라진다(0.14.5 에서 확인).
그래서 docx 를 여기서 만들어 넘기고, 나온 파일을 다시 읽어 견준다.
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
START = re.compile(r"\[|<|갑 제|을 제|" + MARK.pattern)
# 가운데 줄 가운데 소제목이 아닌 것: 날짜, 빈칸, 서명, 법원 이름
NOT_HEAD = re.compile(r"[\d○\[(]|귀중|귀하|^(?:위 )?(?:원고|피고|고소인|피고소인|신청인|채권자|채무자|청구인|피의자|피고인|진정인|작성자)\s")
BLANK = re.compile(r"(\[[^\[\]]*\])")
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def width(s):
    return sum(2 if unicodedata.east_asian_width(c) in "WFA" else 1 for c in s)


def indent(s):
    return len(s) - len(s.lstrip(" "))


def body_lines(text):
    """코드 상자 표시(백틱 세 개)만 빼고 모든 줄을 그대로 둔다."""
    lines = [l.expandtabs(4).rstrip() for l in text.lstrip("\ufeff").splitlines() if not l.strip().startswith("```")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return lines


def paragraphs(lines):
    """[종류, 들여쓰기, 글]. 종류는 title, head, center, body, blank."""
    out = []
    prev = ""
    for line in lines:
        s, pad = line.strip(), indent(line)
        if not s:
            out.append(["blank", 0, ""])
        elif pad >= CENTER and width(s) < FULL:
            head = not NOT_HEAD.search(s)
            first = not any(p[0] not in ("blank",) for p in out)
            out.append(["title" if first else "head" if head else "center", pad, s])
        elif (out and out[-1][0] == "body" and width(prev) >= FULL and pad >= indent(prev)
              and not START.match(s) and "   " not in s and "   " not in prev.strip()):
            out[-1][2] += " " + s
        else:
            out.append(["body", pad, s])
        prev = line
    return out


def make_docx(paras, path):
    def runs(text, props=""):
        # 아직 안 채운 [빈칸]은 노랗게 칠해 내기 전에 눈에 띄게 한다
        return "".join(
            f'<w:r><w:rPr>{props}{"<w:highlight w:val=" + chr(34) + "yellow" + chr(34) + "/>" if BLANK.fullmatch(t) else ""}</w:rPr>'
            f'<w:t xml:space="preserve">{escape(t)}</w:t></w:r>' for t in BLANK.split(text) if t)

    line = '<w:spacing w:before="0" w:after="0" w:line="360" w:lineRule="auto"/>'
    body = []
    for kind, pad, text in paras:
        if kind == "blank":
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
    return f"  처음 달라진 곳: 원문 '{a[max(0, i - 15):i + 25]}' / 파일 '{b[max(0, i - 15):i + 25]}' (글자 수 {len(a)} / {len(b)})"


def convert(tool, src, dst):
    r = subprocess.run([tool, "convert", src, "--to", "hwpx", "--out", dst],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if r.returncode or not os.path.exists(dst):
        sys.exit(f"이음오피스가 실패했습니다: {(r.stderr or r.stdout).strip()[-500:]}")


def self_test():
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
    with open(a.file, encoding="utf-8") as f:
        lines = body_lines(f.read())
    if not lines:
        sys.exit("파일이 비어 있습니다.")
    if a.check:
        diff = differences(lines, read_back(a.check))
        print(f"글자가 다릅니다: {a.check}\n{diff}" if diff else f"글자 대조 통과: {a.check}")
        return 1 if diff else 0
    marks = [str(i) for i, l in enumerate(lines, 1) if re.match(r"\s*(#{1,6} |\|.*\||> )|.*\*\*", l)]
    if marks:
        print(f"확인: 마크다운 기호(#, **, |, >)가 글자 그대로 들어갑니다. {', '.join(marks[:10])}번째 줄")
    blanks = sum(len(BLANK.findall(l)) for l in lines)
    if blanks:
        print(f"확인: 안 채운 [빈칸]이 {blanks}곳 있습니다. 파일에 노랗게 칠했습니다.")
    stem = os.path.splitext(os.path.abspath(a.file))[0]
    targets = [f"{stem}.{ext}" for ext in dict.fromkeys(a.to or ["docx", "hwpx"])]
    names = targets + [os.path.join(os.path.dirname(t), "확인필요-" + os.path.basename(t)) for t in targets]
    exist = [t for t in names if os.path.exists(t)]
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
                if not tool:
                    print("한글 파일은 만들지 못했습니다. 이음오피스를 설치하고 터미널을 새로 열어 주세요: https://github.com/pblsketch/ieumoffice")
                    failed = True
                    continue
                convert(tool, docx, hwpx)
                made = hwpx
            diff = differences(lines, read_back(made))
            if diff:
                failed = True
                target = os.path.join(os.path.dirname(target), "확인필요-" + os.path.basename(target))
                print(f"글자가 다릅니다. 내지 마세요: {target}\n{diff}")
            else:
                print(f"글자 대조 통과: {target}")
            shutil.copyfile(made, target)
    print("파일을 열어 쪽 나눔, 서명 자리, 별지를 직접 확인하세요.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
