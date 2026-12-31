"""The timed comparisons and all that the criteria ask for, in one go: with the plan, the SQL and the programs as they were locked.

    python -m big.official           # big/runs/official.json, compare.json and sample.json, and the reports in big/results/
"""
from . import DATA, HOME, compare, lock, reports, sample
from .build import Job, landed, sources
from .cloud import Cloud, OverLimit
from .steps import Steps


def official(cloud, job, folder, rows=DATA/"sample", files=reports.FILES, say=print):
    step = Steps(cloud, folder/"official.json", say)
    say("一、比较各种写法，每条 SQL 三遍", flush=True)
    done = step("比较", lambda: compare.compare(cloud, job, folder/"compare.json", say), keep=False)
    step.out["errors"] |= (done or {}).get("errors", {})
    say("\n二、每一行的去处", flush=True)
    step("每一行的去处", lambda: landed(cloud, job))
    say("\n三、抽 1% 用户，在这台电脑上重算一遍", flush=True)
    step("抽 1% 用户核对", lambda: sample.sample(cloud, job.sources, folder/"sample.json", rows, say)["reports"])
    say("\n四、把报表取回来", flush=True)
    step("取回报表", lambda: reports.fetch(cloud, files, say) or "好了")
    step.save()
    return step.out


if __name__ == "__main__":
    if bad := lock.changed():
        raise SystemExit(f"锁定以后改过，不能运行：{'、'.join(bad)}")
    cloud = Cloud()
    try:
        out = official(cloud, Job(sources()), HOME/"runs")
    except OverLimit as error:
        raise SystemExit(print(error))
    print(f"\n一共用掉 {cloud.billed:.0f} GB 计费扫描量，免费额度大约够 1,100 GB。{f'有 {len(out['errors'])} 步没跑成，原因已经写进记录' if out['errors'] else '每一步都跑成了'}")
