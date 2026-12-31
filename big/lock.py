"""Fingerprints of what decides the timed comparisons: the plan with its cleaning rules and criteria, all SQL, and the programs that run and recount it.
Taken once, before the first timed run.

    python -m big.lock --write       # eval/lock_big.json, once
    python -m big.lock               # whether everything is as it was
"""
import json
import sys

from eval import lock

PART = "big"
lock.LOCKED[PART] = ["big/plan.md", "big/sql/*.sql", "big/sql_once/*.sql", "big/sql_before/*.sql", "big/sql_compare/*.sql",
                     *(f"big/{name}.py" for name in ("build", "cloud", "compare", "local", "lock", "look", "official", "sample", "steps"))]


def changed():
    return lock.changed(PART)


if __name__ == "__main__":
    if "--write" in sys.argv:
        path = lock.path(PART)
        if path.exists():
            raise SystemExit(f"{path.name} 已经写好，不能再改")
        path.write_text(json.dumps(lock.prints(PART), indent=1)+"\n", encoding="utf-8", newline="\n")
    print("和锁定时一样" if not (bad := changed()) else "有改动："+"、".join(bad))
