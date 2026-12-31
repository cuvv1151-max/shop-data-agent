"""The figures of the front page, from results/test.json and results/big.json. Needs matplotlib, which nothing else here does.

    python -m report.figure          # docs/results.png and docs/big.png, and both in English
"""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INK, SOFT, LINE, GREY, BLUE = "#191919", "#666666", "#e4e4e4", "#8a8a8a", "#257de0"
KINDS = {"算指标": ("Metrics", 20), "查规则": ("Rules", 12), "报表对不上": ("Reports that disagree", 12), "变化找原因": ("Why it changed", 12),
         "排查数据": ("Data problems", 12), "没有答案": ("No answer exists", 12)}
TEXT = {
    "zh": dict(title="加上知识库，正式题的答对率从 {a:.0%} 升到 {b:.0%}", all="全部 80 题", kind="{0}（{2} 题）", before="只给表结构", after="加知识库",
               note="qwen4-35b-a3b，每题三遍。相差 {d:.0f} 个百分点，95% 区间 {lo:.0f} 到 {hi:.0f}"),
    "en": dict(title="With the documents, right answers on the test rise from {a:.0%} to {b:.0%}", all="All 80 questions", kind="{1} ({2})", before="schema only",
               after="with documents", note="qwen4-35b-a3b, every question three times. Difference {d:.0f} points, 95% interval {lo:.0f} to {hi:.0f}"),
}

BIG = {
    "zh": dict(title="7.23 亿行日志：同样的结果，计费扫描量少了多少", rows=("出齐 5 张报表", "新来一天的数据", "查一天的类目报表"),
               ways=("原始日志只读一遍，共用汇总表", "只算这一天", "只读这一天的分区"), after="{b:.2f} GB，原来 {a:.2f} GB", less="少 {x:.0%}",
               note="灰条是原来的写法：每张报表都从原始日志算；22 天全部重算；从没有分区的表里找这一天。每种写法跑三遍，结果逐行一致。"),
    "en": dict(title="723 million log rows: the same results for a fraction of the billed input", rows=("Five reports", "One new day of data", "A report on one day"),
               ways=("raw log read once, daily tables shared", "only that day worked out", "only that day's partition read"), after="{b:.2f} GB instead of {a:.2f} GB", less="{x:.0%} less",
               note="Grey: every report from the raw log; all 22 days once more; a table without partitions. Three runs each, equal row by row."),
}


def draw_big(result, words, path):
    """How much of the former input is left, comparison by comparison."""
    its = [result["comparisons"][c] for c in ("merge", "again", "day")]
    pairs = [(i[a]["billed"], i[b]["billed"]) for i, (a, b) in zip(its, (("direct", "shared"), ("all", "new_day"), ("raw", "partition")))]
    fig, ax = plt.subplots(figsize=(8.2, 3.7), dpi=160)
    fig.subplots_adjust(left=.02, right=.98, top=.84, bottom=.13)
    for y, ((a, b), name, way) in enumerate(zip(pairs, words["rows"], words["ways"])):
        ax.barh(y, 1, height=.26, color=LINE, zorder=1)
        ax.barh(y, b/a, height=.26, color=BLUE, zorder=2)
        ax.text(0, y-.24, name, ha="left", va="bottom", color=INK, fontsize=11.5, weight="bold")
        ax.text(1, y-.24, words["after"].format(a=a, b=b), ha="right", va="bottom", color=INK, fontsize=10.5)
        ax.text(0, y+.2, way, ha="left", va="top", color=SOFT, fontsize=9.5)
        ax.text(1, y+.2, words["less"].format(x=1-b/a), ha="right", va="top", color=SOFT, fontsize=9.5)
    ax.set_ylim(len(pairs)-.45, -.62)
    ax.set_xlim(0, 1)
    ax.axis("off")
    fig.text(.02, .925, words["title"], color=INK, fontsize=13.5, weight="bold")
    fig.text(.02, .035, words["note"], color=SOFT, fontsize=8.5)
    fig.savefig(path)
    plt.close(fig)


def draw(result, words, path):
    before, after, gap = result["arms"]["schema"], result["arms"]["final"], result["differences"]["final-schema"]
    rows = [(words["all"], before["right"], after["right"])]+[(words["kind"].format(k, *more), before["by_kind"][k], after["by_kind"][k]) for k, more in KINDS.items()]
    fig, ax = plt.subplots(figsize=(8.2, 4.5), dpi=160)
    fig.subplots_adjust(left=.235, right=.965, top=.83, bottom=.15)
    clear = dict(facecolor="white", edgecolor="none", pad=.8)
    places = [0]+[1.35+k for k in range(len(KINDS))]
    for y, (name, a, b) in zip(places, rows):
        ax.plot([a, b], [y, y], color=LINE, lw=5, solid_capstyle="round", zorder=1)
        ax.scatter([a], [y], s=95, color=GREY, edgecolor="white", lw=2, zorder=3)
        ax.scatter([b], [y], s=95, color=BLUE, edgecolor="white", lw=2, zorder=3)
        weight = "bold" if y == 0 else "normal"
        ax.annotate(f"{a:.0%}", (a, y), (-11, 0), textcoords="offset points", ha="right", va="center", color=SOFT, fontsize=10.5, weight=weight, bbox=clear)
        ax.annotate(f"{b:.0%}", (b, y), (11, 0), textcoords="offset points", ha="left", va="center", color=INK, fontsize=10.5, weight=weight, bbox=clear)
        ax.text(-.02, y, name, transform=ax.get_yaxis_transform(), ha="right", va="center", color=INK, fontsize=10.5, weight=weight)
    ax.annotate(words["before"], (rows[0][1], 0), (0, 13), textcoords="offset points", ha="center", color=SOFT, fontsize=9.5)
    ax.annotate(words["after"], (rows[0][2], 0), (0, 13), textcoords="offset points", ha="center", color=INK, fontsize=9.5)
    ax.set_ylim(places[-1]+.55, -.75)
    ax.set_xlim(.38, 1.06)
    ax.set_yticks([])
    ax.set_xticks([.4, .6, .8, 1], ["40%", "60%", "80%", "100%"])
    ax.tick_params(axis="x", length=0, colors=SOFT, labelsize=9.5)
    ax.grid(axis="x", color=LINE, lw=.8)
    ax.set_axisbelow(True)
    for side in ax.spines.values():
        side.set_visible(False)
    fig.text(.02, .935, words["title"].format(a=before["right"], b=after["right"]), color=INK, fontsize=13.5, weight="bold")
    fig.text(.02, .035, words["note"].format(d=100*gap["difference"], lo=100*gap["interval"][0], hi=100*gap["interval"][1]), color=SOFT, fontsize=9.5)
    fig.savefig(path)
    plt.close(fig)


if __name__ == "__main__":
    plt.rcParams["font.family"] = ["Noto Sans CJK SC", "Noto Sans CJK JP", "Microsoft YaHei", "DejaVu Sans"]
    result = json.loads((ROOT/"results"/"test.json").read_text(encoding="utf-8"))
    draw(result, TEXT["zh"], ROOT/"docs"/"results.png")
    draw(result, TEXT["en"], ROOT/"docs"/"results.en.png")
    if (ROOT/"results"/"big.json").exists():
        result = json.loads((ROOT/"results"/"big.json").read_text(encoding="utf-8"))
        draw_big(result, BIG["zh"], ROOT/"docs"/"big.png")
        draw_big(result, BIG["en"], ROOT/"docs"/"big.en.png")
