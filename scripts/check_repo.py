"""문서끼리 어긋난 곳을 잡는다. 표준 라이브러리만 쓴다.

  py scripts/check_repo.py

검사: 끊긴 상대 링크, 링크로 잘못 바뀌는 괄호, 없는 제목 앵커, README 에서 연결되지 않은 문서,
"공식 서식과 대조" 줄이 없는 서식, 대입표가 없는 사례 파일,
맨 위 "급하면 이것만" 표에 칸이 빠진 사례 파일,
600줄이 넘는 문서와 500자가 넘는 줄(examples 제외), 앞줄에 붙은 목록 줄,
"법률 자문이 아닙니다" 문구가 없는 문서,
_config.yml 에 검색 제목이 없는 사례, 검색 설명이 없는 문서, 없는 파일을 가리키는 줄,
표 앞이나 뒤에 빈 줄이 없는 곳(웹페이지에서 표가 글자로 보인다).
문제가 있으면 종료 코드 1.
조문·판례 인용은 verify_citations.py 가 따로 검사한다.
"""
import glob
import os
import re
import sys

# 사례 파일 맨 위 표에 반드시 있어야 하는 칸. 해당 없으면 "해당 없음"이라고 적는다.
QUICK = ["첫 행동", "가장 급한 기한", "사라지는 증거", "금액 계산", "낼 곳", "유리한 제도", "상대의 흔한 반박", "흔한 함정"]
FENCE = re.compile(r"```.*?```", re.S)
LINK = re.compile(r"\]\(([^)\s]+)\)")
# "[적을 말](증거 3)"처럼 붙여 쓰면 웹페이지에서 링크가 되어 괄호 속 글자가 사라진다. 주소 뒤에 제목("...")을 단 링크와 "\]"로 막아 둔 곳은 뺀다.
FAKE_LINK = re.compile(r"""(?<!\\)\]\((?!(?:[a-z]+:|[^\s)]*(?:\.md|#))\S*\s+["'][^"'\n]*["']\))([^)\n]*\s[^)\n]*)\)""")


def anchors(text):
    # GitHub 방식: 소문자, 문장부호 제거, 공백은 하이픈
    out = set()
    for h in re.findall(r"^#{1,6}\s+(.+?)\s*$", FENCE.sub("", text), re.M):
        h = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", h)
        a = re.sub(r"[^\w\- ]", "", h.lower().replace("`", "")).replace(" ", "-")
        out.add(a)
    return out


def main():
    files = [f.replace("\\", "/") for f in glob.glob("**/*.md", recursive=True)]
    text = {f: open(f, encoding="utf-8").read() for f in files}
    bad = []
    for f, s in text.items():
        # 옛 전자민원센터 주소는 브라우저에서 전자소송포털 첫 화면으로 넘어간다(2026-12-30 확인)
        if "www.scourt.go.kr/nm/" in s:
            bad.append(f"열리지 않는 옛 법원 주소: {f}")
        for target in FAKE_LINK.findall(re.sub(r"`[^`\n]*`", "", FENCE.sub("", s))):
            bad.append(f"링크로 바뀌는 괄호(사이를 띄우세요): {f} -> ({target})")
        for target in LINK.findall(FENCE.sub("", s)):
            if re.match(r"[a-z]+:", target):
                continue
            path, _, frag = target.partition("#")
            dest = os.path.normpath(os.path.join(os.path.dirname(f), path)).replace("\\", "/") if path else f
            if dest not in text:
                if not os.path.exists(dest):
                    bad.append(f"끊긴 링크: {f} -> {target}")
                continue
            if frag and frag.lower() not in anchors(text[dest]):
                bad.append(f"없는 앵커: {f} -> {target}")
    readme = text.get("README.md", "")
    linked = {os.path.normpath(p).replace("\\", "/") for p in re.findall(r"\]\(([^)#\s]+\.md)", readme)}
    for f in files:
        if f.startswith(("docs/", "cases/", "templates/")) and f not in linked:
            bad.append(f"README 에 없음: {f}")
        if f.startswith(("docs/", "cases/", "templates/", "examples/")):
            if not re.match(r"# [^\n]+\n\n\*기준일 \d{4}-\d{2}-\d{2}\*\n\n", text[f]):
                bad.append(f"제목과 기준일 순서 확인: {f}")
        if f.startswith("templates/"):
            nav = text[f].split("\n\n", 3)
            if len(nav) < 3 or not re.fullmatch(
                r"\*\*\[쓰기 전에\]\(#쓰기-전에\) · \[서식 보기\]\(#[^)]+\) · "
                r"\[마지막 확인\]\(#(?:내기-전-확인|보낼-때)\)\*\*", nav[2]
            ):
                bad.append(f"서식 바로 가기 확인: {f}")
        if f.startswith("templates/") and "공식 서식과 대조" not in text[f]:
            bad.append(f"대조 줄 없음: {f}")
        if f.startswith("cases/") and "내 사실 대입표" not in text[f]:
            bad.append(f"대입표 없음: {f}")
        if f != "CONTRIBUTING.md" and "법률 자문이 아닙" not in text[f] and "법률 자문이 아니" not in text[f]:
            bad.append(f"'법률 자문이 아닙니다' 문구 없음: {f}")
        if f.startswith(("docs/", "cases/", "templates/", "examples/")) and not re.search(r"참고용으로만 쓰고, 내기 전에 직접 여러 번 검토해 주세요\*\*\(\[면책과 이용 조건\]", text[f][:1500]):
            bad.append(f"맨 위에 참고용 문구와 면책 링크 없음: {f}")
        if not f.startswith("examples/"):
            # 길이 상한. 내용을 넣기만 하면 찾기 어려워진다. 넘으면 나누거나 링크로 줄인다.
            lines = text[f].split("\n")
            if len(lines) > 600:
                bad.append(f"600줄 넘음({len(lines)}줄): {f}")
            for i, line in enumerate(lines, 1):
                if re.search(r'[.)\]:*]- (?=\[|\*\*|[가-힣"])', line):
                    bad.append(f"목록 줄이 앞줄에 붙음: {f}:{i}")
                if len(line) > 500:
                    bad.append(f"500자 넘는 줄: {f}:{i}")
        if f.startswith("cases/"):
            for k in QUICK:
                if f"| **{k}" not in text[f]:
                    bad.append(f"급하면 표에 '{k}' 칸 없음: {f}")
    config = open("_config.yml", encoding="utf-8").read()
    rows = re.findall(r'^  - \{scope: \{path: "([^"]+)"\}, values: \{(?:title: "([^"]*)"(?:, (?=description)|(?=\})))?(?:description: "([^"]*)")?\}\}$', config, re.M)
    # path 가 "" 인 줄은 모든 문서에 같은 공유 그림을 넣는 줄이라 세지 않는다.
    if len(rows) != len(re.findall(r'^(?!\s*#)(?!.*\{path: ""\}).*\bscope:', config, re.M)):
        bad.append("_config.yml 에 형식이 다른 줄이 있음")
    paths = [f for f, _, _ in rows]
    titled = {f for f, title, _ in rows if title}
    described = {f for f, _, desc in rows if desc}
    bad += [f"_config.yml 이 없는 파일을 가리킴: {f}" for f in sorted(set(paths) - set(files))]
    bad += [f"_config.yml 에 두 번 나옴: {f}" for f in sorted(set(paths)) if paths.count(f) > 1]
    # 첫 화면(README)은 사이트 공통 설명을 쓰고, AGENTS.md 와 skills/ 는 사이트에 나가지 않는다.
    bad += [f"_config.yml 에 검색 설명 없음: {f}" for f in files
            if f not in described and f not in ("README.md", "AGENTS.md") and not f.startswith("skills/")]
    bad += [f"_config.yml 에 검색 제목 없음: {f}" for f in files if f.startswith("cases/") and f not in titled]
    for f in files:
        body = FENCE.sub(lambda m: re.sub(r"[^\n]+", "x", m.group()), text[f]).split("\n")
        for i in range(2, len(body)):
            if "-" in body[i] and re.match(r"\s*\|[\s:|-]+\|\s*$", body[i]) and body[i - 1].lstrip().startswith("|"):
                end = i
                while end < len(body) and body[end].lstrip().startswith("|"):
                    end += 1
                if body[i - 2].strip() or (end < len(body) and body[end].strip()):
                    bad.append(f"표 앞이나 뒤에 빈 줄 없음: {f}:{i}")
    print("\n".join(bad))
    print(f"문서 {len(files)}개, 문제 {len(bad)}건")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
