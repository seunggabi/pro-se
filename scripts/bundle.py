"""AI 앱에 올릴 상황별 묶음 파일을 만든다. 표준 라이브러리만 쓴다.

  py scripts/bundle.py                 # 사례 전부
  py scripts/bundle.py 대여금 절도      # 이름에 그 글자가 든 사례만

묶음 = AI 프롬프트의 주의와 규칙 + 사례 문서 + 그 문서가 링크하는 서식 + 무료 창구
(사례에 따라 규칙이 읽으라는 절차 문서).
결과는 .bundle/ 에 만든다(git 이 무시한다). 저장소에 넣지 않는다.
속 링크는 묶음 안이면 그 자리로, 아니면 GitHub 주소로 바꾼다.
깨진 링크가 있으면 알리고 종료 코드 1.
"""
import datetime
import posixpath
import re
import subprocess
import sys
from pathlib import Path

from check_repo import LINK, anchors

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / ".bundle"
REPO = "https://github.com/seunggabi/self-lawsuit-kr"
PROMPT = "docs/AI-프롬프트.md"
# 사례 이름이 이렇게 끝나면 AI 규칙이 읽으라는 문서를 함께 넣는다. 무료 창구는 모든 묶음에 넣는다.
EXTRA = {
    "docs/criminal/05-고소당했을-때.md": ("-피의자.md", "학교폭력-가해학생으로-지목.md"),
    "docs/civil/08-개인회생-파산-신청.md": ("개인회생-신청.md", "개인파산-면책.md"),
    "docs/admin/01-행정심판-절차.md": ("운전면허-취소-정지.md", "영업정지.md"),
}
HELP = "docs/무료-창구.md"
# 주소를 여는 규칙 줄은 올린 파일만 읽으라는 말로 바꾼다.
SOURCE_LINE = re.compile(r"^근거는 이 저장소.*$", re.M)
OFFLINE = ('근거는 이 파일에 든 문서다. 웹을 열지 마라. 규칙이 말하는 문서가 이 파일에 없으면 "묶음에 없음"이라고 말하고'
           "(저장소에 없다는 뜻이 아니다), 그 파일 경로를 알려 붙여 넣어 달라고 해라. 붙여 줄 때까지 기다리지 말고, 든 문서로 할 수 있는 일과 급한 기한부터 도와라.")
FENCE = re.compile(r"(```.*?```)", re.S)
# 이 스크립트가 바꾸지 못하는 링크 모양. 지금 문서에는 없고, 생기면 실패한다.
UNSUPPORTED = re.compile(r"!\[|\]\(<|^\[[^\]\n]+\]:\s|<img", re.M)

HEAD = """# {title}: AI에 올리는 묶음 파일

만든 날 {date} · 커밋 {commit} · 원본 {repo}

일반 정보이며 법률 자문이 아닙니다. AI가 작성했고 변호사가 검토하지 않아 틀린 곳이 있을 수 있습니다. **참고용으로만 쓰고, 내기 전에 직접 여러 번 검토해 주세요**([면책과 이용 조건]({repo}/blob/main/DISCLAIMER.md)). 틀린 곳이 있으면 [알려 주세요]({repo}/issues).
이 파일은 만든 날의 내용입니다. 그 뒤에 법이나 문서가 바뀌었을 수 있습니다.
© 2026 seunggabi, self-lawsuit-kr, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.ko). 여러 문서를 합치고 링크를 바꿨습니다.

## 내 상황

아래에 한 줄로 적거나, 파일을 올릴 때 채팅에 적으세요. **이름, 연락처, 계좌번호, 주민등록번호는 적지 마세요.** 경찰 조사를 받는 쪽이면 무슨 일을 했는지는 적지 마세요.

내 상황:

## AI에게

사람이 올린 파일이다. 아래 "AI가 읽을 규칙"을 따라 내 상황을 도와라. 이 파일에 든 문서는 웹을 열지 않고 여기서 읽어라.
규칙이 말하는 다른 문서를 열 수 없으면 "묶음에 없음"이라고 말하고 지어내지 마라. 이 파일도 끝까지 읽지 못했으면 읽지 못한 부분을 말해라.

## 든 문서

{toc}
"""


def read(path):
    text = (ROOT / path).read_text(encoding="utf-8")
    if path == PROMPT:  # "붙여 넣을 글"은 주소를 여는 방식이라 묶음에서는 뺀다
        start = text.index("\n## 넣기 전에")
        text, n = SOURCE_LINE.subn(lambda m: OFFLINE, "# AI 프롬프트\n" + text[start:])
        assert n == 1 and "raw.githubusercontent" not in text, "AI 규칙의 '근거는' 줄이 바뀌었습니다"
    return text


def resolve(src, path):
    return posixpath.normpath(posixpath.join(posixpath.dirname(src), path)) if path else src


def members(case):
    links = [resolve(case, t.split("#")[0]) for t in LINK.findall(FENCE.sub("", read(case)))
             if not re.match(r"[a-z]+:|#", t)]
    templates = [p for p in links if p.startswith("templates/")]
    extra = [doc for doc, ends in EXTRA.items() if case.endswith(ends)]
    # 앞부분만 읽는 앱을 생각한 순서: 규칙, 사례, 서식, 나머지 문서
    return list(dict.fromkeys([PROMPT, case, *templates, *extra, HELP]))


def build(case, date, commit):
    docs = members(case)
    ids = {d: f"d{i}" for i, d in enumerate(docs, 1)}
    texts = {d: read(d) for d in docs}
    anchored = set()  # 묶음 안 제목의 id

    # 1) 제목마다 자리 표시를 넣는다(코드 블록 안은 제외)
    for d in docs:
        parts = FENCE.split(texts[d])
        for i in range(0, len(parts), 2):
            lines = []
            for line in parts[i].split("\n"):
                for a in anchors(line):  # 제목 줄일 때만 하나
                    anchored.add(f"{ids[d]}-{a}")
                    lines.append(f'<a id="{ids[d]}-{a}"></a>')
                lines.append(line)
            parts[i] = "\n".join(lines)
        texts[d] = "".join(parts)

    # 2) 링크를 바꾼다
    def rewrite(src, target):
        if re.match(r"[a-z]+:", target):
            return target
        path, _, frag = target.partition("#")
        dest = resolve(src, path)
        if dest in ids:
            if not frag:
                return "#" + ids[dest]
            if f"{ids[dest]}-{frag.lower()}" in anchored:
                return f"#{ids[dest]}-{frag.lower()}"
        kind = "tree" if (ROOT / dest).is_dir() else "blob"
        return f"{REPO}/{kind}/main/{dest}" + (f"#{frag}" if frag else "")

    for d in docs:
        parts = FENCE.split(texts[d])
        for i in range(0, len(parts), 2):
            parts[i] = LINK.sub(lambda m: f"]({rewrite(d, m.group(1))})", parts[i])
        texts[d] = "".join(parts)

    title = Path(case).stem.replace("-", " ")
    toc = "\n".join(f"- [{d}](#{ids[d]})" for d in docs)
    head = HEAD.format(title=title, date=date, commit=commit, repo=REPO, toc=toc)
    body = "".join(f'\n\n---\n\n<a id="{ids[d]}"></a>\n파일: {d}\n\n{texts[d].strip()}' for d in docs)
    return head + body + "\n"


def broken(text):
    """없는 자리·앵커·파일을 가리키는 링크, 남은 상대 링크, 지원하지 않는 링크 모양을 찾는다."""
    have = set(re.findall(r'<a id="([^"]+)"></a>', text))
    prose = "".join(FENCE.split(text)[::2])
    bad = UNSUPPORTED.findall(prose)
    for t in LINK.findall(prose):
        if t.startswith("#"):
            if t[1:] not in have:
                bad.append(t)
        elif t.startswith((f"{REPO}/blob/main/", f"{REPO}/tree/main/")):
            path, _, frag = t.split("/main/", 1)[1].partition("#")
            dest = ROOT / path
            if not dest.exists() or (frag and path.endswith(".md")
                                     and frag.lower() not in anchors(dest.read_text(encoding="utf-8"))):
                bad.append(t)
        elif not re.match(r"[a-z]+:", t):
            bad.append(t)
    return bad


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", check=True).stdout.strip()


def main(names):
    sys.stdout.reconfigure(encoding="utf-8")
    # 점검이 실제로 깨진 링크를 잡는지부터 본다
    sample = f"[a](#x) [b](../y.md) [c]({REPO}/blob/main/README.md#없는-제목) ![d](e:f)"
    assert len(broken(sample)) == 4
    assert not broken('<a id="x"></a> [a](#x) [c](https://example.com)')

    every = sorted(p.relative_to(ROOT).as_posix() for p in ROOT.glob("cases/*/*.md"))
    names = [n.replace("\\", "/") for n in names]
    unknown = [n for n in names if not any(n in c for c in every)]
    if unknown:
        print("맞는 사례가 없습니다:", " ".join(unknown))
        return 1
    cases = [c for c in every if not names or any(n in c for n in names)]
    commit = "알 수 없음"
    if (ROOT / ".git").exists():  # 없으면 바깥 저장소의 커밋을 적지 않는다
        try:
            commit = git("rev-parse", "--short", "HEAD")
            if git("status", "--porcelain", "--", "docs", "cases", "templates", "scripts/bundle.py"):
                commit += " (커밋하지 않은 수정 포함)"
        except (OSError, subprocess.CalledProcessError):
            pass
    date = datetime.date.today().isoformat()

    OUT.mkdir(exist_ok=True)
    failed = 0
    for case in cases:
        text = build(case, date, commit)
        name = "-".join(Path(case).parts[1:])  # civil-대여금.md
        (OUT / name).write_text(text, encoding="utf-8", newline="\n")
        for t in broken(text):
            failed += 1
            print(f"깨진 링크: {name} -> {t}")

    print(f"묶음 {len(cases)}개 -> {OUT}, 깨진 링크 {failed}건")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
