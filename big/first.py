"""The first evening on MaxCompute in one go: the look at the tables, the free check of all queries, and a trial of the pipeline and of the recount of
one user in a hundred. Whatever goes wrong is written down with its reason, and the rest goes on. The timed comparisons come later.

    python -m big.first          # big/runs/look.json, check.json, trial.json, sample.json
"""
import json
import traceback
from pathlib import Path

from . import DATA, HOME, check, look, sample
from .build import LANDING, WORK, Job, create, landed, text_of
from .cloud import Cloud, OverLimit, stages


def first(cloud, folder, rows=DATA/"sample", say=print):
    folder.mkdir(parents=True, exist_ok=True)
    out = dict(steps={}, errors={})
    save = lambda: (folder/"trial.json").write_text(json.dumps(out, ensure_ascii=False, indent=1)+"\n", encoding="utf-8", newline="\n")

    def step(name, work):
        """Runs one step. An error is kept as text, with the place in our own code."""
        try:
            return work()
        except OverLimit:
            raise
        except Exception as error:
            ours = [f for f in traceback.extract_tb(error.__traceback__) if Path(f.filename).parent.name in ("big", "shop")]
            out["errors"][name] = cloud.explain(error)+(f"（{Path(ours[-1].filename).name} 第 {ours[-1].lineno} 行）" if ours else "")
            say(f"  {name}：没跑成，{out['errors'][name][:200]}", flush=True)
        finally:
            save()

    say("一、摸底", flush=True)
    step("摸底", lambda: look.look(cloud, folder/"look.json", say))
    seen = json.loads((folder/"look.json").read_text(encoding="utf-8")) if (folder/"look.json").exists() else dict(tables={})
    if len(seen["tables"]) < 4 or any("error" in t for t in seen["tables"].values()) or seen.get("missing"):
        out["errors"]["公开表"] = "四张公开表没有都读到，后面的没有跑"
        say(out["errors"]["公开表"])
        save()
        return out
    job = Job(look.views(seen["tables"])[0])
    say("\n二、检查所有 SQL 能不能编译，不花钱", flush=True)
    out["check"] = step("检查", lambda: check.check(cloud, job, folder/"check.json", say))
    say("\n三、试跑整条流水线", flush=True)
    step("建表", lambda: create(cloud))
    for table in (*LANDING, *WORK):
        def work(table=table):
            r = cloud.run(table, job.fill(text_of(table)))
            out["steps"][table] = dict(r, stages=stages(r.get("text")))
            say(f"  {table:24}{r['waited']:7.0f} 秒  计费扫描 {r['billed']:8.2f} GB", flush=True)
        step(table, work)
    out["rows"] = step("数行数", lambda: landed(cloud, job))
    say("\n四、抽 1% 用户，在这台电脑上重算一遍", flush=True)
    step("抽样核对", lambda: sample.sample(cloud, job.sources, folder/"sample.json", rows, say))
    out["billed"] = cloud.billed
    save()
    return out


if __name__ == "__main__":
    cloud = Cloud()
    out = first(cloud, HOME/"runs")
    for table, r in (out.get("rows") or {}).items():
        print(f"{table}：原始 {r['raw']:,} 行，落地 {r['landed']:,} 行，{'一行不差' if r['raw'] == r['landed'] else '对不上'}")
    print(f"\n一共用掉 {cloud.billed:.1f} GB 计费扫描量，免费额度大约够 1,100 GB。{f'有 {len(out['errors'])} 步没跑成，原因已经写进记录' if out['errors'] else '每一步都跑成了'}")
