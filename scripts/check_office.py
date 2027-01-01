"""python3 scripts/check_office.py [--libreoffice]

공개 서식의 코드 블록을 DOCX로 만든 뒤 공백과 줄바꿈을 제외한 본문을 대조한다.
실제 한컴 한글·Microsoft Word 화면이나 인쇄 모양은 확인하지 않는다.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.etree.ElementTree import ParseError

import to_office

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def blocks():
    for path in sorted(TEMPLATES.glob("*.md")):
        lines = path.read_text(encoding="utf-8").splitlines()
        start = None
        for i, line in enumerate(lines):
            if not line.lstrip().startswith("```"):
                continue
            if start is None:
                start = i
            elif line.strip() == "```":
                yield f"{path.name}:{start + 1}", "\n".join(lines[start + 1:i]), lines[start][0].isspace()
                start = None
        if start is not None:
            raise ValueError(f"{path.name}:{start + 1} 코드 블록이 닫히지 않았습니다.")


def soffice():
    for name in ("soffice", "libreoffice"):
        if command := shutil.which(name):
            return command
    paths = [Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")]
    for key in ("ProgramFiles", "ProgramFiles(x86)"):
        if key in os.environ:
            paths.append(Path(os.environ[key]) / "LibreOffice/program/soffice.com")
    for path in paths:
        if path.is_file():
            return str(path)
    raise FileNotFoundError("LibreOffice를 찾지 못했습니다. 설치 후 soffice를 PATH에 추가하세요.")


def compare(samples, folder, stage):
    failed = 0
    for name, (source, text) in samples.items():
        try:
            difference = to_office.differences([text], to_office.read_back(str(folder / name)))
        except (OSError, KeyError, ParseError, zipfile.BadZipFile, ValueError):
            difference = "DOCX 본문을 읽지 못했습니다."
        if difference:
            print(f"{stage} {source} {difference}", file=sys.stderr)
            failed += 1
    print(f"{stage} 본문 일치 {len(samples) - failed}/{len(samples)}건")
    return failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--libreoffice", action="store_true", help="LibreOffice로 다시 저장한 DOCX도 대조합니다.")
    args = parser.parse_args()
    try:
        command = soffice() if args.libreoffice else None
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            original, saved = root / "original", root / "saved"
            original.mkdir()
            samples = {}
            nested = 0
            for i, (source, text, indented) in enumerate(blocks(), 1):
                name = f"{i}.docx"
                samples[name] = source, text
                nested += indented
                to_office.make_docx(to_office.paragraphs(to_office.body_lines(text)), str(original / name))
            if not samples:
                raise ValueError("검사할 서식 코드 블록이 없습니다.")
            print(f"코드 블록 {len(samples)}개 (들여쓰기 없음 {len(samples) - nested}개, 있음 {nested}개)")
            failed = compare(samples, original, "DOCX")
            if command:
                saved.mkdir()
                # 실행 중인 사용자 창과 설정을 공유하지 않고, 명령줄 길이 제한도 피한다.
                files = list(samples)
                for offset in range(0, len(files), 50):
                    subprocess.run([
                        command, "-env:UserInstallation=" + (root / "profile").as_uri(), "--headless",
                        "--convert-to", "docx", "--outdir", str(saved), *files[offset:offset + 50],
                    ], cwd=original, check=True, timeout=180, stdout=subprocess.DEVNULL)
                failed += compare(samples, saved, "LibreOffice 재저장")
            return 1 if failed else 0
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"검사 중단 — {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
