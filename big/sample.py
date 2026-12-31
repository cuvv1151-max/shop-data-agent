"""One user in a hundred: their raw rows go through the whole pipeline on MaxCompute, come down to this computer, and are counted again here by a
program that shares nothing with the pipeline. Every row of the five reports has to agree.

    python -m big.sample                 # big/runs/sample.json; the downloaded rows stay in data/sample
"""
import json
import time

import pyarrow.parquet as parquet

from . import DATA, HOME, local
from .build import COLUMNS, PARTS, REAL, REPORTS, TEXT, WHOLE, Job, build, create, fetch, from_raw, sources
from .cloud import Cloud

WHO = "uid % 100 = 37"
RAW = {
    "behavior": dict(uid=WHOLE, ts=WHOLE, kind=TEXT, cate=WHOLE, brand=WHOLE),
    "impressions": dict(uid=WHOLE, ts=WHOLE, ad=WHOLE, place=TEXT, clk=WHOLE),
    "ads": dict(ad=WHOLE, cate=WHOLE, price=REAL),
    "users": dict(uid=WHOLE, gender=WHOLE, age=WHOLE, spend=WHOLE, depth=WHOLE, city=WHOLE),
}


def take(cloud, given, say=print):
    """The raw rows of the sampled users, straight from the public tables."""
    seen = f"(select ad from {given['impressions']} as i where {WHO} group by ad)"
    for table, columns in RAW.items():
        names = ", ".join(columns)
        cloud.run(f"建表 raw_tb_{table}_s", f"create table if not exists raw_tb_{table}_s ({', '.join(f'{c} {t}' for c, t in columns.items())}) lifecycle 30")
        which = f"select {names} from {given[table]} as t where {WHO}"
        if table == "ads":
            which = f"select {', '.join(f'a.{c}' for c in columns)} from {given['ads']} as a left semi join {seen} as s on a.ad = s.ad"
        r = cloud.run(f"抽样 {table}", f"insert overwrite table raw_tb_{table}_s\n{which}")
        say(f"  抽出 {table:12}{r['waited']:7.0f} 秒", flush=True)
    return {table: f"(select * from raw_tb_{table}_s)" for table in RAW}


def unlike(table, ours, theirs):
    """What differs between two versions of a report. Counts must be equal, and a rate after the cloud's rounding to four places."""
    columns = [c for c in COLUMNS[table]]
    keys = [c for c, t in COLUMNS[table].items() if t == TEXT]
    numbers = [c for c in columns if c not in keys]
    out = []
    for key in sorted(ours.keys() | theirs.keys()):
        a, b = ours.get(key), theirs.get(key)
        if a is None or b is None or any((x is None) != (y is None) or x is not None and abs(x-y) > (6e-5 if COLUMNS[table][c] == REAL else 0)
                                         for c, x, y in zip(numbers, a, b)):
            out.append(dict(key=key, here=a, cloud=b))
    return out


def keyed(table, rows):
    """The rows of a report from the cloud as {key: numbers}, the key with the day in front."""
    keys = [*PARTS[table], *(c for c, t in COLUMNS[table].items() if t == TEXT)]
    numbers = [c for c, t in COLUMNS[table].items() if t != TEXT]
    return {tuple(r[k] for k in keys): [r[c] for c in numbers] for r in rows}


def sample(cloud, given, path, folder=DATA/"sample", say=print):
    job = Job(take(cloud, given, say), suffix="_s", own_log=True)
    create(cloud, "_s", own_log=True)
    records = build(cloud, from_raw(job), say)
    folder.mkdir(parents=True, exist_ok=True)
    raw = {}
    for table in RAW:
        raw[table] = cloud.table(f"raw_tb_{table}_s")
        parquet.write_table(raw[table], folder/f"{table}.parquet")
        say(f"  下载 {table:12}{raw[table].num_rows:12,} 行", flush=True)
    start = time.perf_counter()
    ours = local.reports(**raw)
    seconds = time.perf_counter()-start
    out = dict(who=WHO, raw={t: raw[t].num_rows for t in RAW}, users=len(set(raw["behavior"].column("uid").to_pylist())), local_seconds=round(seconds, 1), reports={},
               billed=round(sum(r["billed"] for r in records), 3))
    for table in REPORTS:
        theirs = keyed(table, fetch(cloud, f"{table}_s"))
        wrong = unlike(table, ours[table], theirs)
        out["reports"][table] = dict(rows=len(ours[table].keys() | theirs.keys()), different=len(wrong), examples=wrong[:5])
        say(f"  {table:24}{out['reports'][table]['rows']:9,} 行，不一致 {len(wrong)} 行", flush=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1)+"\n", encoding="utf-8", newline="\n")
    return out


if __name__ == "__main__":
    out = sample(Cloud(), sources(), HOME/"runs"/"sample.json")
    print(f"本地重算 {out['raw']['behavior']:,} 条行为用了 {out['local_seconds']:.0f} 秒；"
          f"{'五张报表逐行一致' if not any(r['different'] for r in out['reports'].values()) else '有不一致的行，见 big/runs/sample.json'}")
