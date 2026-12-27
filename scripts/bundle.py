"""AI 앱에 올릴 상황별 묶음 파일을 만든다. 표준 라이브러리만 쓴다.

  py scripts/bundle.py                 # 사례 전부
  py scripts/bundle.py 대여금 절도      # 이름에 그 글자가 든 사례만

묶음 = AI 프롬프트의 주의와 규칙 + 사례 문서 + 그 문서가 링크하는 서식.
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

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / ".bundle"
REPO = "https://github.com/seunggabi/self-lawsuit-kr"
PROMPT = "docs/AI-프롬프트.md"
# 피의자 사건은 AI 규칙이 사건 문서보다 이 둘을 먼저 보라고 한다.
SUSPECT = ["docs/criminal/05-고소당했을-때.md", "docs/무료-창구.md"]
LINK = re.compile(r"\]\(([^)\s]+)\)")
FENCE = re.compile(r"(```.*?```)", re.S)
HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*$")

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
        text = "# AI 프롬프트\n" + text[start:]
    return text


def resolve(src, path):
    return posixpath.normpath(posixpath.join(posixpath.dirname(src), path)) if path else src


def slug(heading):
    # check_repo.py 의 anchors 와 같은 GitHub 방식
    h = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
    return re.sub(r"[^\w\- ]", "", h.lower().replace("`", "")).replace(" ", "-")


def members(case):
    links = [resolve(case, t.split("#")[0]) for t in LINK.findall(FENCE.sub("", read(case)))
             if not re.match(r"[a-z]+:|#", t)]
    extra = SUSPECT if case.endswith("-피의자.md") else []
    templates = [p for p in links if p.startswith("templates/")]
    return list(dict.fromkeys([PROMPT, case, *extra, *templates]))


def build(case, date, commit):
    docs = members(case)
    ids = {d: f"d{i}" for i, d in enumerate(docs, 1)}
    texts = {d: read(d) for d in docs}
    anchored = {}  # (문서, 앵커) -> 묶음 안 id

    # 1) 제목마다 자리 표시를 넣는다(코드 블록 안은 제외)
    for d in docs:
        parts = FENCE.split(texts[d])
        for i in range(0, len(parts), 2):
            lines = []
            for line in parts[i].split("\n"):
                m = HEADING.match(line)
                if m:
                    a = slug(m.group(1))
                    anchored.setdefault((d, a), f"{ids[d]}-{a}")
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
            if (dest, frag.lower()) in anchored:
                return "#" + anchored[dest, frag.lower()]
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
    """묶음 안 자리표시 없는 링크, 남은 상대 링크, 저장소에 없는 GitHub 파일을 찾는다."""
    have = set(re.findall(r'<a id="([^"]+)"></a>', text))
    bad = []
    for t in LINK.findall(FENCE.sub("", text)):
        if t.startswith("#"):
            if t[1:] not in have:
                bad.append(t)
        elif t.startswith((f"{REPO}/blob/main/", f"{REPO}/tree/main/")):
            if not (ROOT / t.split("/main/", 1)[1].split("#")[0]).exists():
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
    assert broken("[a](#x) [b](../y.md)") == ["#x", "../y.md"]
    assert not broken('<a id="x"></a> [a](#x) [c](https://example.com)')

    cases = sorted(p.relative_to(ROOT).as_posix() for p in ROOT.glob("cases/*/*.md"))
    if names:
        cases = [c for c in cases if any(n in c for n in names)]
    if not cases:
        print("맞는 사례가 없습니다:", " ".join(names))
        return 1
    commit = git("rev-parse", "--short", "HEAD")
    if git("status", "--porcelain", "--", "docs", "cases", "templates"):
        commit += " (커밋하지 않은 수정 포함)"
    date = datetime.date.today().isoformat()

    OUT.mkdir(exist_ok=True)
    failed, sizes = 0, []
    for case in cases:
        text = build(case, date, commit)
        name = "-".join(Path(case).parts[1:])  # civil-대여금.md
        (OUT / name).write_text(text, encoding="utf-8", newline="\n")
        sizes.append((len(text.encode("utf-8")), len(text), name))
        for t in broken(text):
            failed += 1
            print(f"깨진 링크: {name} -> {t}")

    big, small = max(sizes), min(sizes)
    print(f"묶음 {len(sizes)}개 -> {OUT}, 깨진 링크 {failed}건")
    for label, (size, chars, name) in (("가장 큼", big), ("가장 작음", small)):
        print(f"{label}: {name} {size:,}바이트, {chars:,}자")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
