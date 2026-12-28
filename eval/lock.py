"""Fingerprints of what decides a result, written once. The questions, the way of scoring and the criteria are fixed before the model
sees the first question; the program and the documents before the test.

    python -m eval.lock questions      # eval/lock_questions.json, once
    python -m eval.lock program        # eval/lock_program.json, once
    python -m eval.lock                # compares the files with both
"""
import hashlib
import json
import sys

from shop import ROOT

LOCKED = dict(
    questions=["plan.md", "eval/dev.jsonl", "eval/test.jsonl", "eval/make.py", "eval/score.py", "eval/knowledge_v1/*"],
    program=["shop/*.py", "sql/*.sql", "sql/seeds/*.csv", "knowledge/*", "eval/run.py", "eval/lock.py", "requirements.txt"],
    taobao_questions=["big/plan.md", "eval/taobao_dev.jsonl", "eval/taobao_test.jsonl", "eval/taobao_make.py", "eval/score.py"],
    taobao_program=["shop/*.py", "big/business.py", "big/checks.py", "big/sql/*.sql", "big/knowledge/*", "big/results/*", "eval/run.py", "eval/lock.py", "requirements.txt"])


def path(part):
    return ROOT/"eval"/f"lock_{part}.json"


def prints(part):
    """SHA-256 of every file. Line ends do not count, so that a copy made on Windows is the same file."""
    files = sorted({f for pattern in LOCKED[part] for f in ROOT.glob(pattern) if f.is_file()})
    return {f.relative_to(ROOT).as_posix(): hashlib.sha256(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest() for f in files}


def changed(part):
    """The files that differ from the lock; without a lock, the lock itself."""
    if not path(part).exists():
        return [f"eval/lock_{part}.json（还没有锁定）"]
    locked, now = json.loads(path(part).read_text(encoding="utf-8")), prints(part)
    return sorted(k for k in locked.keys() | now.keys() if locked.get(k) != now.get(k))


def state(part):
    """One short fingerprint for all files of a part, to be written into the logs."""
    return hashlib.sha256(json.dumps(prints(part), sort_keys=True).encode()).hexdigest()[:12]


if __name__ == "__main__":
    for part in sys.argv[1:]:
        if path(part).exists():
            raise SystemExit(f"{path(part).name} 已经写好，不能再改")
        path(part).write_text(json.dumps(prints(part), indent=1)+"\n", encoding="utf-8", newline="\n")
        print(f"已锁定 {len(prints(part))} 个文件：{path(part).name}")
    if not sys.argv[1:]:
        for part in LOCKED:
            print(f"{part}：{'和锁定时一样' if not (bad := changed(part)) else '有改动，'+'、'.join(bad)}")
