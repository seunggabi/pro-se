"""main 에 새로 올라간 문서의 웹페이지 주소를 IndexNow 에 보낸다. 표준 라이브러리만 쓴다.

  python3 scripts/indexnow.py <이전 커밋> <새 커밋>

네이버와 빙이 함께 받는다. 구글은 받지 않고 사이트맵만 읽는다.
.github/workflows/indexnow.yml 이 돌린다. 고친 문서는 보내지 않고, 새 문서와 이름이 바뀐 문서만 보낸다.
"""
import json
import re
import subprocess
import sys
import time
import urllib.request
from urllib.parse import quote

HOST = "pro-se.seunggabi.com"
# 비밀 값이 아니다. 같은 값을 맨 위 폴더의 <KEY>.txt 로 공개해 사이트 주인임을 확인받는다.
KEY = "cf10d15a8a97fc1db3138ff50cb62d6a"
FOLDERS = ("cases", "docs", "examples", "templates")
WAIT, TRIES = 20, 30  # 배포는 보통 1~2분 걸린다. 10분까지 기다린다.


def new_pages(before, after):
    out = subprocess.run(
        ["git", "diff", "-z", "--name-only", "--diff-filter=AR", before, after, "--", *(f"{d}/*.md" for d in FOLDERS)],
        check=True, capture_output=True, encoding="utf-8",
    ).stdout
    return {page(f) for f in out.split("\0") if f}


def page(path):
    path = re.sub(r"(^|/)README\.md$", r"\1", path)
    return f"https://{HOST}/{quote(re.sub(r'[.]md$', '.html', path))}"


def sitemap():
    with urllib.request.urlopen(f"https://{HOST}/sitemap.xml?t={time.time_ns()}", timeout=30) as r:
        return set(re.findall(r"<loc>(.*?)</loc>", r.read().decode()))


def main(before, after):
    pages = new_pages(before, after)
    if not pages:
        print("새 문서가 없습니다.")
        return
    # 배포가 끝나 사이트맵에 나온 주소만 보낸다. 먼저 알리면 검색엔진이 없는 페이지를 본다.
    for i in range(TRIES):
        if i:
            time.sleep(WAIT)
        live = pages & sitemap()
        if live == pages:
            break
    for url in sorted(pages - live):
        print(f"::warning::사이트맵에 나오지 않아 보내지 않았습니다: {url}")
    if not live:
        return
    body = json.dumps({
        "host": HOST, "key": KEY, "keyLocation": f"https://{HOST}/{KEY}.txt", "urlList": sorted(live),
    }).encode()
    request = urllib.request.Request(
        "https://api.indexnow.org/indexnow", body, {"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(request, timeout=30) as r:
        print(f"IndexNow {r.status}, {len(live)}개", *sorted(live), sep="\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
