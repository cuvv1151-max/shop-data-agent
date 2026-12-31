"""The five reports once more, without SQL and without anything from the pipeline: event by event, one user after the other. It is slow and plain on
purpose. It gets the raw rows of the sampled users and must arrive at the same reports as MaxCompute."""
import collections

import numpy as np

DAY, BEIJING = 86400, 8*3600
FIRST, LAST = 17278, 17299              # 2017-04-22 and 2017-05-13 as days since 1970
ADS_FIRST = 17292                       # 2017-05-06
ALL, UNKNOWN = "全部", "未知"
KINDS = ["pv", "cart", "fav", "buy"]


def date(day):
    return str(np.datetime64(int(day), "D"))


def name(cate):
    return UNKNOWN if cate is None else str(cate)


def rows(table, *columns):
    """An Arrow table as Python tuples, sorted by its first column."""
    t = table.sort_by(columns[0])
    return zip(*(t.column(c).to_pylist() for c in columns))


def people(events):
    """(user, that user's events) one by one; the events come sorted by user."""
    now, mine = None, []
    for user, *event in events:
        if user != now and mine:
            yield now, mine
            mine = []
        now = user
        mine.append(event)
    if mine:
        yield now, mine


def reports(behavior, impressions, ads, users):
    """{report: {key: numbers}}"""
    traffic = collections.defaultdict(lambda: [0]*9)                    # (day, category) -> people, 4 x people by kind, 4 x events by kind
    active, back = collections.Counter(), {n: collections.Counter() for n in (1, 3, 7)}
    funnel = collections.defaultdict(lambda: [0, 0, 0])                 # (day, category) -> viewed, wanted, bought
    views, buys = collections.Counter(), collections.Counter()          # by user, over all days
    for user, events in people(rows(behavior, "uid", "ts", "kind", "cate")):
        seen = {}                                                       # day -> category -> how often each kind
        for ts, kind, cate in events:
            day = (ts+BEIJING)//DAY
            if FIRST <= day <= LAST:
                seen.setdefault(day, {}).setdefault(cate, [0, 0, 0, 0])[KINDS.index(kind)] += 1
        for day, cates in seen.items():
            whole = [sum(n) for n in zip(*cates.values())]
            for category, counts in [(ALL, whole), *((name(c), n) for c, n in cates.items())]:
                line = traffic[day, category]
                line[0] += 1
                for i, n in enumerate(counts):
                    line[1+i] += n > 0
                    line[5+i] += n
            views[user] += whole[0]
            buys[user] += whole[3]
            active[day] += 1
            for n in back:
                back[n][day] += day+n in seen
            if day+7 <= LAST:
                for cate, counts in cates.items():
                    if not counts[0]:
                        continue
                    later = [seen[d][cate] for d in range(day, day+8) if d in seen and cate in seen[d]]
                    for category in (ALL, name(cate)):
                        line = funnel[day, category]
                        line[0] += 1
                        line[1] += any(n[1]+n[2] for n in later)
                        line[2] += any(n[3] for n in later)
    sort = dict(rows(ads, "ad", "cate"))
    shown = collections.defaultdict(lambda: [0, 0, 0])                  # (day, place, category) -> impressions, clicks, people
    known = lambda x: x or None                                         # 0 is no code of these four, only of the age
    profile = {u: [known(g), a, known(s), known(d), known(c)] for u, g, a, s, d, c in rows(users, "uid", "gender", "age", "spend", "depth", "city")}
    groups = collections.defaultdict(lambda: [0]*5)                     # (what, value) -> people, impressions, clicks, views, buyers
    for user, events in people(rows(impressions, "uid", "ts", "ad", "place", "clk")):
        met, mine = set(), [0, 0]
        for ts, ad, place, clk in events:
            day = (ts+BEIJING)//DAY
            if not ADS_FIRST <= day <= LAST:
                continue
            mine[0] += 1
            mine[1] += clk
            for category in (ALL, name(sort.get(ad))):
                line = shown[day, place, category]
                line[0] += 1
                line[1] += clk
                line[2] += (day, place, category) not in met
                met.add((day, place, category))
        if mine[0]:
            for what, value in zip(("性别", "年龄段", "消费档次", "购物深度", "城市级别"), profile.get(user, [None]*5)):
                for i, n in enumerate((1, *mine, views[user], buys[user] > 0)):
                    groups[what, name(value)][i] += n
    rate = lambda a, b: a/b
    return {
        "ads_tb_traffic_daily": {(date(d), c): [*n, rate(n[4], n[0])] for (d, c), n in traffic.items()},
        "ads_tb_retention": {(date(d),): [n]+[back[k][d] if d+k <= LAST else None for k in back] for d, n in active.items()},
        "ads_tb_funnel": {(date(d), c): [*n, rate(n[1], n[0]), rate(n[2], n[0])] for (d, c), n in funnel.items()},
        "ads_tb_ad_daily": {(date(d), p, c): [n[0], n[1], rate(n[1], n[0]), n[2]] for (d, p, c), n in shown.items()},
        "ads_tb_segment": {k: [n[0], n[1], n[2], rate(n[2], n[1]), n[3], n[4], rate(n[4], n[0])] for k, n in groups.items()},
    }
