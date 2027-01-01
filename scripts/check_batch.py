"""python3 scripts/check_batch.py [--quick]"""

import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def jobs(quick):
    yield ("check_repo.py",)
    yield ("check_draft.py", "--self-test")
    for name in ("test_calc.py", "check_tools.py"):
        if (SCRIPTS / name).is_file() or (ROOT / "tools").exists():
            yield (name,)
        else:
            print(f"미포함 {name} (도구 통합 전)")
    office = SCRIPTS / "to_office.py"
    if office.is_file() and "--self-test" in office.read_text(encoding="utf-8"):
        yield (office.name, "--self-test")
    else:
        print("미포함 to_office.py 자체 검사")
    if any(SCRIPTS.glob("test_law*.py")):
        yield ("-m", "unittest", "discover", "-s", "scripts", "-p", "test_law*.py")
    else:
        print("미포함 법령 단위 검사")
    yield ("check_holidays.py", "--self-test")
    if quick:
        print("빠른 검사에서 제외: 인용 대조, 묶음 생성")
    else:
        yield ("check_office.py",)
        yield ("verify_citations.py",)
        yield ("bundle.py",)


def run(job):
    start = time.monotonic()
    env = os.environ.copy()
    if job[0] == "check_tools.py":
        env.setdefault("CHROME_CHANNEL", "chrome")
    env["PYTHONIOENCODING"] = "utf-8"
    args = job if job[0] == "-m" else (str(SCRIPTS / job[0]), *job[1:])
    result = subprocess.run(
        [sys.executable, *args],
        cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        encoding="utf-8", errors="replace",
    )
    lines = result.stdout.splitlines()
    # 인용 대조는 접속 실패나 수치 재확인이 남아도 정상 종료할 수 있다.
    review = job[0] == "verify_citations.py" and any(
        line.startswith(("FETCH-FAIL ", "CHECK ", "BLOCKED ")) for line in lines
    )
    no_tests = job[0] == "-m" and "Ran 0 tests" in result.stdout
    state = "실패" if result.returncode or no_tests else "확인 필요" if review else "통과"
    print(f"\n[{state}] {' '.join(job)} ({time.monotonic() - start:.1f}초, 종료 {result.returncode})\n"
          + "\n".join(lines if review or result.returncode else lines[-4:]), flush=True)
    return state == "통과"


def main():
    parser = argparse.ArgumentParser(description="저장소 검사와 묶음 생성을 병렬로 실행합니다.")
    parser.add_argument("--quick", action="store_true", help="인용 대조와 묶음 생성을 건너뜁니다.")
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=4) as pool:
        checks = [pool.submit(run, job) for job in jobs(args.quick)]
        passed = sum(check.result() for check in as_completed(checks))
    print(f"통과 {passed}/{len(checks)}")
    return int(passed != len(checks))


if __name__ == "__main__":
    sys.exit(main())
