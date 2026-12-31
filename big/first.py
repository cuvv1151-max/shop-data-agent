"""The first evening on MaxCompute in one go: the look at the tables, the free check of all queries, and a trial of the pipeline and of the recount of
one user in a hundred. The timed comparisons come later.

    python -m big.first          # big/runs/look.json, check.json, trial.json, sample.json
"""
import json

from . import DATA, HOME, check, look, sample
from .build import LANDING, WORK, Job, create, landed, text_of
from .cloud import Cloud, stages
from .steps import Steps


def first(cloud, folder, rows=DATA/"sample", say=print):
    step = Steps(cloud, folder/"trial.json", say)
    say("一、摸底", flush=True)
    step("摸底", lambda: look.look(cloud, folder/"look.json", say), keep=False)
    seen = json.loads((folder/"look.json").read_text(encoding="utf-8")) if (folder/"look.json").exists() else dict(tables={})
    if len(seen["tables"]) < 4 or any("error" in t for t in seen["tables"].values()) or seen.get("missing"):
        step.out["errors"]["公开表"] = "四张公开表没有都读到，后面的没有跑"
        say(step.out["errors"]["公开表"])
        step.save()
        return step.out
    job = Job(look.views(seen["tables"])[0])
    say("\n二、检查所有 SQL 能不能编译，不花钱", flush=True)
    step.out["check"] = step("检查", lambda: check.check(cloud, job, folder/"check.json", say), keep=False)
    say("\n三、试跑整条流水线", flush=True)
    step("建表", lambda: create(cloud), keep=False)
    for table in (*LANDING, *WORK):
        def work(table=table):
            r = cloud.run(table, job.fill(text_of(table)))
            say(f"  {table:24}{r['waited']:7.0f} 秒  计费扫描 {r['billed']:8.2f} GB", flush=True)
            return dict(r, stages=stages(r.get("text")))
        step(table, work)
    step.out["rows"] = step("数行数", lambda: landed(cloud, job), keep=False)
    say("\n四、抽 1% 用户，在这台电脑上重算一遍", flush=True)
    step("抽样核对", lambda: sample.sample(cloud, job.sources, folder/"sample.json", rows, say), keep=False)
    step.save()
    return step.out


if __name__ == "__main__":
    cloud = Cloud()
    out = first(cloud, HOME/"runs")
    for table, r in (out.get("rows") or {}).items():
        print(f"{table}：原始 {r['raw']:,} 行，落地 {r['landed']:,} 行，{'一行不差' if r['raw'] == r['landed'] else '对不上'}")
    print(f"\n一共用掉 {cloud.billed:.1f} GB 计费扫描量，免费额度大约够 1,100 GB。{f'有 {len(out['errors'])} 步没跑成，原因已经写进记录' if out['errors'] else '每一步都跑成了'}")
