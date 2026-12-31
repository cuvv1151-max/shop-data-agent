"""What the runs on MaxCompute showed, worked out again from their records: the numbers of the report, and the four criteria that need no model.

    python -m report.big            # results/big.json
"""
import json
import statistics
from pathlib import Path

from big.build import REPORTS, old
from big.compare import WAYS

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT/"big"/"runs"


def uneven(stages):
    """How many times the average the busiest machine had to read, in the stage where that is worst. Small stages do not count."""
    return max((s["most_rows"]/s["average_rows"] for s in stages.values() if s.get("machines", 0) > 1 and s.get("average_rows", 0)*s["machines"] >= 1e6), default=1.)


def way(runs, names):
    """One way of writing over the rounds: billed gigabytes, seconds and processor time on the machines, and what each statement contributed."""
    mine = [r for r in runs if r["name"] in names]
    rounds = sorted({r["round"] for r in mine})
    if any(sorted(r["name"] for r in mine if r["round"] == k) != sorted(names) for k in rounds):
        raise ValueError(f"not every statement ran in every round: {names}")
    total = lambda key: [round(sum(r[key] or 0 for r in mine if r["round"] == k), 4) for k in rounds]
    billed, seconds = total("billed"), total("seconds")
    parts = {n: {key: round(statistics.median(r[key] or 0 for r in mine if r["name"] == n), 4) for key in ("billed", "seconds")} for n in names}
    return dict(rounds=len(rounds), billed=statistics.median(billed), billed_every_time=billed, read=statistics.median(total("gb")),
                seconds=statistics.median(seconds), seconds_every_time=seconds, processor_seconds=round(statistics.median(total("cpu"))/100),
                uneven=round(statistics.median(max(uneven(r["stages"]) for r in mine if r["round"] == k) for k in rounds), 2),
                machines=round(statistics.median(max((s.get("machines", 0) for r in mine if r["round"] == k for s in r["stages"].values()), default=0) for k in rounds)), parts=parts)


def results(compare, rows, sample):
    out = {c: {w: way(compare["runs"], names) for w, names in ways.items()} for c, ways in WAYS.items()}
    out["merge"]["good_sql_unshared"] = round(sum(p["gb"]*p["complexity"] for p in compare["straight"].values()), 4)          # priced, not run
    same = {name: d["different"] == 0 and d["rows"] > 0 for name, d in compare["same"].items()}
    share = lambda c, small, big: out[c][small]["billed"]/out[c][big]["billed"]
    merged, fresh = share("merge", "shared", "direct"), share("again", "new_day", "all")
    lost = sum(r["raw"]-r["landed"] for r in rows.values())
    wrong = sum(r["different"] for r in sample.values())
    return dict(
        rows={t: {k: r[k] for k in ("raw", "landed", "other")} for t, r in rows.items()}, sample={t: {k: r[k] for k in ("rows", "different")} for t, r in sample.items()},
        comparisons=out, same=same, shares=dict(merged=round(merged, 4), new_day=round(fresh, 4), one_day=round(share("day", "partition", "raw"), 4)),
        criteria=dict(
            every_row=dict(value=lost, met=lost == 0),
            sample=dict(value=wrong, met=wrong == 0 and set(sample) == set(REPORTS)),
            merged=dict(value=round(merged, 4), limit=.5, met=merged <= .5 and all(same[f"{old(t)} = {t}"] for t in REPORTS)),
            new_day=dict(value=round(fresh, 4), limit=.15, met=fresh <= .15 and all(same[f"{t}_day = {t}"] for t in REPORTS))))


def main():
    read = lambda name: json.loads((RUNS/f"{name}.json").read_text(encoding="utf-8"))
    steps = read("official")["steps"]
    out = results(read("compare"), steps["每一行的去处"], steps["抽 1% 用户核对"])
    (ROOT/"results"/"big.json").write_text(json.dumps(out, ensure_ascii=False, indent=1)+"\n", encoding="utf-8", newline="\n")
    for comparison, ways in WAYS.items():
        for name in ways:
            w = out["comparisons"][comparison][name]
            print(f"{comparison:9}{name:15}{w['billed']:8.2f} GB  {w['seconds']:6.0f} 秒（{min(w['seconds_every_time']):.0f} 到 {max(w['seconds_every_time']):.0f}）  最忙的机器是平均的 {w['uneven']:.1f} 倍")
    print("\n".join(f"{name}：{c['value']}，{'达到' if c['met'] else '没达到'}" for name, c in out["criteria"].items()))


if __name__ == "__main__":
    main()
