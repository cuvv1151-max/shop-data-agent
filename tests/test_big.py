"""The work on MaxCompute, rehearsed on this computer with a small made-up copy of the tables."""
import datetime as dt
import http.server
import json
import re
import os
import threading
import types

import duckdb
import pytest

from big import build as b
from big import business, check, checks, compare, first, key, look, reports, sample, tune
from big import cloud as door
from big.cloud import Cloud, OverLimit, complexity, stages
from odps_fake import SUMMARY, Odps

QUIET = lambda *a, **k: None


@pytest.fixture(scope="module")
def odps():
    return Odps()


@pytest.fixture(scope="module")
def cloud(odps, tmp_path_factory):
    return Cloud(odps, tmp_path_factory.mktemp("cloud")/"scanned.json", limit=1e9)


@pytest.fixture(scope="module")
def job(cloud):
    return b.Job(look.views({t: look.described(cloud, t) for t in look.TABLES})[0])


@pytest.fixture(scope="module")
def built(cloud, job):
    """The whole pipeline on the made-up tables, every table by a statement of its own."""
    b.create(cloud)
    b.build(cloud, b.daily(job, (*b.LANDING, *b.WORK)), QUIET)
    return cloud


def test_the_first_look(odps, tmp_path):
    cloud = Cloud(odps, tmp_path/"scanned.json")
    assert look.look(cloud, tmp_path/"look.json", lambda *a, **k: None) == 0
    out = json.loads((tmp_path/"look.json").read_text(encoding="utf-8"))
    assert [c["name"] for c in out["tables"]["behavior"]["columns"]] == ["nick", "time_stamp", "btag", "cate", "brand"]
    value = lambda name, column: dict(zip(out["queries"][name]["columns"], out["queries"][name]["rows"][0]))[column]
    source = odps.con.execute("select count(*), count(distinct nick), sum(case when brand is null then 1 else 0 end) from bigdata_public_dataset.commerce.behavior_log").fetchone()
    assert (value("行为：总数和空值", "n"), value("行为：不同的用户、类目、品牌", "users"), value("行为：总数和空值", "no_brand")) == source
    days = {r[0] for r in out["queries"]["行为：每天每种"]["rows"]}
    assert len(days) == 22 and sum(r[2] for r in out["queries"]["行为：每天每种"]["rows"]) == source[0]
    assert value("行为：完全相同的行", "extra_rows") >= 200 and value("广告信息：对得上多少展示", "without") > 0
    assert out["billed"] == cloud.billed == len(out["queries"])
    asked = len(odps.asked)
    look.look(cloud, tmp_path/"look.json", lambda *a, **k: None)
    assert len(odps.asked) == asked                                 # what is there is not asked for again


def test_a_query_that_fails_is_written_down_and_the_rest_goes_on(odps, tmp_path, monkeypatch):
    cloud, real = Cloud(odps, tmp_path/"scanned.json"), odps.run_sql

    def sometimes(sql, hints=None):
        if "percentile_approx" in sql:
            raise RuntimeError("ODPS-0130161: account LTAI0123456789 has no such function")
        return real(sql, hints)
    monkeypatch.setattr(odps, "run_sql", sometimes)
    cloud.secret, cloud.project = "LTAI0123456789", "my_logs"
    assert cloud.explain(RuntimeError("no privilege on projects/my_logs, principal: RAM$someone@example.com:shopdata, ALIYUN$13800000000, uid 1234567890123456")) == (
        "RuntimeError: no privilege on projects/***, principal: ***, ***, uid ***")
    assert look.look(cloud, tmp_path/"look.json", lambda *a, **k: None) == 2
    out = json.loads((tmp_path/"look.json").read_text(encoding="utf-8"))["queries"]
    assert "***" in out["广告信息：价格"]["error"] and "LTAI" not in json.dumps(out) and "rows" in out["行为：最热的类目"]


def test_a_broken_connection_is_waited_out(odps, tmp_path, monkeypatch):
    """The words of the real evening. Sending, waiting, reading and the look at a table are all done once more; a refusal of the service is not."""
    from requests.exceptions import SSLError
    cloud, slept = Cloud(odps, tmp_path/"scanned.json", limit=1e9), []
    monkeypatch.setattr(door.time, "sleep", slept.append)

    def shaky(real, times):
        """Breaks the first times, then works."""
        left = [times]

        def call(*a, **k):
            if left[0]:
                left[0] -= 1
                raise SSLError("[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol")
            return real(*a, **k)
        return call
    real = odps.run_sql

    def sent(sql, hints=None):
        job = real(sql, hints)
        job.wait_for_success, job.open_reader = shaky(job.wait_for_success, 2), shaky(job.open_reader, 1)
        return job
    monkeypatch.setattr(odps, "run_sql", shaky(sent, 3))
    monkeypatch.setattr(odps, "execute_sql_cost", shaky(odps.execute_sql_cost, 1))
    monkeypatch.setattr(odps, "get_table", shaky(odps.get_table, 2))
    assert cloud.run("a", "select 7 as x", rows=True)["rows"] == [[7]] and slept == [2, 2, 5, 10, 2, 5, 2]
    assert look.described(cloud, "behavior")["name"] == "behavior_log" and len(slept) == 9
    monkeypatch.setattr(odps, "run_sql", shaky(real, 99))
    with pytest.raises(SSLError):
        cloud.run("b", "select 7 as x")
    assert slept[9:] == list(door.WAITS)

    def refused(*a, **k):
        raise RuntimeError("ODPS-0130131: Table not found")
    monkeypatch.setattr(odps, "run_sql", refused)
    with pytest.raises(RuntimeError, match="not found"):
        cloud.run("c", "select 7 as x")
    assert len(slept) == 9+len(door.WAITS)


def test_the_limit(odps, tmp_path):
    cloud = Cloud(odps, tmp_path/"scanned.json", limit=2.5)
    cloud.run("a", "select 1 as x")
    cloud.run("b", "select 1 as x")
    with pytest.raises(OverLimit):
        cloud.run("c", "select 1 as x")
    assert cloud.run("d", "-- 说明\ncreate table free_of_charge (x bigint)")["billed"] == 0 and cloud.billed == 2


def test_the_access_is_looked_at_before_it_is_saved():
    good = ("LTAI5tAbCdEfGh123456", "abcdefghij0123456789ABCDEFGHIJ", "taobao_log")
    assert key.problem(*good) is None
    for place, bad in enumerate(("AKID123456789", "short", "Taobao-Log")):
        assert key.problem(*good[:place], bad, *good[place+1:])


OPEN = lambda region, direct: None                 # a computer that reaches the service


class Regions:
    """Accounts in seven regions: a project in Shanghai, a wrong key, a member that was not added yet, no network."""

    def __init__(self, home="cn-shanghai", error=None):
        self.home, self.error, self.asked = home, error, []

    def __call__(self, id, secret, project, region, direct=False):
        self.asked.append(region)

        def exists(name):
            if self.error and (region == self.home or self.home is None):
                raise RuntimeError(self.error)
            return region == self.home and name == "taobao_log"
        return types.SimpleNamespace(exist_project=exists, list_projects=lambda max_items: [types.SimpleNamespace(name="taobao_log")] if region == self.home else [])


def test_the_region_of_the_project_is_found():
    who = ("LTAI5tAbCdEfGh123456", "abcdefghij0123456789ABCDEFGHIJ")
    assert key.locate(*who, "taobao_log", Regions()) == ("cn-shanghai", "")
    region, wrong = key.locate(*who, "taobao_logs", Regions())
    assert region == "" and "taobao_logs" in wrong and "能看到的项目：taobao_log" in wrong
    assert "成员" in key.locate(*who, "taobao_log", Regions(error="ODPS-0420095: Access Denied - Authorization Failed [4002]"))[1]
    assert "AccessKey" in key.locate(*who, "taobao_log", Regions(None, "ODPS-0410051: Invalid credentials - accessKeyId not found"))[1]
    strange = key.locate(*who, "taobao_log", Regions(None, f"ODPS-0499999: no idea what {who[0]} wants from taobao_log"))[1]
    assert "每个地域都报错" in strange and "no idea what *** wants from ***" in strange


def test_the_road_to_the_service(monkeypatch):
    """Straight on first, then by the proxy of the computer, and both reasons when neither works."""
    works = lambda *roads: lambda region, direct: None if direct in roads else f"blocked, {'straight' if direct else 'proxy'}"
    assert key.route(works(True, False)) == (True, "") and key.route(works(True)) == (True, "") and key.route(works(False)) == (False, "")
    later = iter(["no", "no", "no", "no", None])                # nothing works at first, straight on does in the second round
    assert key.route(lambda region, direct: next(later)) == (True, "")
    at = lambda *found: lambda *a: [(None, None, None, "", (x, 443)) for x in found]
    monkeypatch.setattr(key, "WINDOWS", False)
    monkeypatch.setattr(key.socket, "getaddrinfo", at("39.97.1.2"))
    direct, wrong = key.route(works())
    assert direct is None and "blocked, straight" in wrong and "blocked, proxy" in wrong and "完全退出代理软件" in wrong
    monkeypatch.setattr(key.socket, "getaddrinfo", at("198.18.0.23"))
    assert "假地址" in key.taken_over() and "关掉虚拟网卡模式" in key.route(works())[1]
    monkeypatch.setattr(key.socket, "getaddrinfo", at("39.97.1.2"))
    monkeypatch.setattr(key, "WINDOWS", True)
    monkeypatch.setattr(key.subprocess, "run", lambda *a, **k: types.SimpleNamespace(stdout="未知适配器 Mihomo:\r\n   IPv4 198.18.0.1".encode("gbk")))
    assert "Mihomo" in key.taken_over()
    monkeypatch.setattr(key.subprocess, "run", lambda *a, **k: types.SimpleNamespace(stdout="无线局域网适配器 WLAN:\r\n   Metadata".encode("gbk")))
    assert key.taken_over() == ""
    monkeypatch.setattr(key, "WINDOWS", False)
    with pytest.raises(SystemExit, match="两条路各试了 3 次"):
        key.main(Regions(), works())
    for name in ("HTTPS_PROXY", "https_proxy"):
        monkeypatch.setenv(name, "http://me:password@127.0.0.1:9")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "localhost")
    assert key.proxy() == "http://127.0.0.1:9"
    key.connect("LTAI5tAbCdEfGh123456", "abcdefghij0123456789ABCDEFGHIJ", "taobao_log", "cn-beijing")
    assert key.proxy() == "http://127.0.0.1:9"
    key.connect("LTAI5tAbCdEfGh123456", "abcdefghij0123456789ABCDEFGHIJ", "taobao_log", "cn-beijing", direct=True)
    assert os.environ["NO_PROXY"] == "localhost,aliyun.com" and key.proxy() == "没有设置"


def test_a_dead_proxy_does_not_matter(monkeypatch):
    server = http.server.HTTPServer(("127.0.0.1", 0), http.server.SimpleHTTPRequestHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        monkeypatch.setattr(http.server.SimpleHTTPRequestHandler, "log_message", lambda *a: None)
        monkeypatch.setattr(key, "address", lambda region: f"http://127.0.0.1:{server.server_port}/api")
        for name in ("http_proxy", "HTTP_PROXY"):
            monkeypatch.setenv(name, "http://127.0.0.1:9")
        for name in ("no_proxy", "NO_PROXY"):
            monkeypatch.delenv(name, raising=False)
        assert key.reach("cn-beijing", True) is None and key.reach("cn-beijing", False).startswith("ProxyError")
    finally:
        server.shutdown()
        server.server_close()


def test_a_wrong_region_in_the_file_is_put_right(tmp_path, monkeypatch, capsys):
    saved = dict(id="LTAI5tAbCdEfGh123456", secret="abcdefghij0123456789ABCDEFGHIJ", project="taobao_log", region="cn-beijing")
    monkeypatch.setattr(key.key, "FILE", tmp_path/"keys.json")
    monkeypatch.setattr("sys.argv", ["key"])
    key.key.save(key="sk-other", maxcompute=saved)
    key.main(Regions(), OPEN)
    assert key.read() == dict(saved, region="cn-shanghai", direct=True) and "上海" in capsys.readouterr().out
    monkeypatch.setattr(key.key, "ask", lambda title, labels, problem: (saved["id"], saved["secret"], "taobao_log") if "没有叫" in problem(saved["id"], saved["secret"], "x_y_z") and
                        problem(saved["id"], saved["secret"], "taobao_log") == "" else None)
    key.key.save(maxcompute=dict(saved, project="wrong_name"))
    key.main(Regions(), OPEN)
    assert key.read()["project"] == "taobao_log" and json.loads((tmp_path/"keys.json").read_text())["key"] == "sk-other"


def test_every_raw_row_has_a_place(built, job, odps):
    rows = b.landed(built, job)
    log = rows["ods_tb_behavior"]
    assert log["raw"] == log["landed"] == odps.con.execute("select count(*) from bigdata_public_dataset.commerce.behavior_log").fetchone()[0]
    assert log["other"] == 0 and len(log["days"]) == 22 and rows["ods_tb_impression"]["raw"] == rows["ods_tb_impression"]["landed"] == 6000


def test_rows_from_other_days_are_kept_apart(tmp_path):
    odps = Odps()
    cloud = Cloud(odps, tmp_path/"scanned.json", limit=1e9)
    odps.con.execute("insert into bigdata_public_dataset.commerce.behavior_log values (1, 1492790399, 'pv', 5, null), (1, 1494691200, 'buy', 5, null), (1, 0, 'pv', 5, null)")
    job = b.Job(look.views({t: look.described(cloud, t) for t in look.TABLES})[0])
    b.create(cloud)
    b.build(cloud, b.from_raw(job), QUIET)
    rows = b.landed(cloud, job)["ods_tb_behavior"]
    assert rows["other"] == 3 and rows["raw"] == rows["landed"]
    assert {r["dt"] for r in b.fetch(cloud, "ads_tb_traffic_daily")} == {str(b.FIRST+dt.timedelta(i)) for i in range(22)}


def test_the_reports_agree_with_those_straight_from_the_log(built, job, odps):
    b.create(built, tables=b.REPORTS, name=b.old)
    b.build(built, [(b.old(t), job.fill(b.text_of(t, "sql_before")), {}) for t in b.REPORTS], QUIET)
    for table in b.REPORTS:
        d = b.differences(built, table, b.old(table), table)
        assert d["rows"] > 20 and d["different"] == 0, table
        odps.con.execute(f"create or replace table in_one as {odps.translated(b.straight(job, table))}")
        assert b.differences(built, table, "in_one", table)["different"] == 0, table
    odps.con.execute("update old_tb_funnel set bought = bought + 1 where dt = '2017-04-25' and category = '全部'")
    assert b.differences(built, "ads_tb_funnel", "old_tb_funnel", "ads_tb_funnel")["different"] == 2          # the changed row and its partner


def test_one_pass_fills_two_tables(built, job, odps):
    once = b.Job(job.sources, suffix="_once", own_log=True)
    b.create(built, "_once", own_log=True)
    assert [name for name, _, _ in b.from_raw(job)][:2] == [b.ONCE, "ods_tb_impression"] and len(b.from_raw(job)) == 9
    b.build(built, b.from_raw(once), QUIET)
    for table in (*b.LANDING, *b.WORK):
        d = b.differences(built, table, f"{table}_once", table)
        assert d["rows"] > 15 and d["different"] == 0, table
    assert tune.outline(built, tune.LOG) == tune.outline(built, "ods_tb_behavior_once")
    odps.con.execute("update ods_tb_behavior_once set cate = cate + 1 where dt = '2017-05-02' and uid = 3")
    assert tune.outline(built, tune.LOG) != tune.outline(built, "ods_tb_behavior_once")


def test_an_odd_profile_counts_as_unknown(built, odps):
    """One user has zeros where the description knows no zero. An age of 0 is a group of its own."""
    seen = odps.con.execute("select count(*) from bigdata_public_dataset.commerce.adv_raw_sample where user_id = 5").fetchone()[0]
    values = {(r["dim"], r["dim_value"]) for r in b.fetch(built, "ads_tb_segment")}
    assert seen and {what for what, value in values if value == "0"} == {"年龄段"} and {what for what, value in values if value == "未知"} >= {"性别", "购物深度"}


def test_trying_out_before_the_comparisons(tmp_path, monkeypatch):
    odps = Odps()
    cloud = Cloud(odps, tmp_path/"scanned.json", limit=1e9)
    job = b.Job(look.views({t: look.described(cloud, t) for t in look.TABLES})[0])
    b.create(cloud)
    b.build(cloud, b.daily(job, (*b.LANDING, *b.WORK)), QUIET)      # the first evening has filled the tables
    path = tmp_path/"runs"/"tune.json"
    out = tune.tune(cloud, job, path, QUIET)
    assert out["errors"] == {} and set(tune.LAYOUTS) | {"once", "once_own", "plain", "switch_100", "old_tb_funnel"} <= set(out["steps"])
    assert out["steps"]["两张表和分开写的一样"]["log"] is True and out["steps"]["两张表和分开写的一样"]["pairs"]["different"] == 0
    assert [d["different"] for d in out["steps"]["三种写法一样"]] == [0, 0] and all(d["different"] == 0 and d["rows"] for d in out["steps"]["报表一样"].values())
    assert set(out["steps"]["user_time"]["sizes"]) == {"try_log_user_time"} and out["steps"]["plain"]["stages"]["R2_1"]["machines"] == 25
    assert out["steps"]["换了写法也一样"]["log"] is True and out["steps"]["换了写法也一样"]["pairs"]["different"] == 0
    ways = [(sql, hints) for sql, hints in odps.asked if "insert overwrite table ods_tb_behavior_once" in sql]
    assert [(sql.count("distribute by"), "sort by dt, uid, cate, brand, ts" in sql) for sql, _ in ways] == [(2, False), (2, False), (0, False), (2, True)]
    assert [h.get("odps.stage.reducer.num") for sql, h in odps.asked if re.search(r"insert overwrite table (ads_tb_funnel|cmp_people_plain) ?", sql)] == ["10", None, None, None, "10", "100"]
    asked = {sql: hints for sql, hints in odps.asked if "insert" in sql}
    sorted_by = lambda name: next(sql for sql in asked if f"table try_log_{name} " in sql)
    assert sorted_by("user_category").endswith("sort by uid, cate, brand, ts") and "distribute" not in sorted_by("as_they_come")
    assert asked[sorted_by("user_time")]["odps.sql.reshuffle.dynamicpt"] == "false" and "odps.sql.reshuffle.dynamicpt" not in asked[sorted_by("as_they_come")]
    seen = json.loads((path.parent/"look.json").read_text(encoding="utf-8"))["queries"]
    gaps = seen["行为：同一个人又做了同一件事，隔几秒"]["rows"]
    assert gaps[0][0] == 0 and gaps[0][1] == sum(r[3] for r in seen["行为：完全相同的行，按行为分"]["rows"]) == seen["行为：完全相同的行"]["rows"][0][2] >= 200

    from requests.exceptions import ConnectionError as Lost
    done = len(odps.asked)
    kept = json.loads(path.read_text(encoding="utf-8"))
    kept["steps"] = {k: v for k, v in kept["steps"].items() if k in ("大小", "once", "once_own", "两张表和分开写的一样") or k.startswith("once_") or k == "换了写法也一样"}
    path.write_text(json.dumps(kept), encoding="utf-8")
    monkeypatch.setattr(door.time, "sleep", lambda seconds: None)
    real = odps.run_sql

    def lost(sql, hints=None):
        if "try_log_user_time " in sql and "insert" in sql:
            raise Lost("Connection aborted")
        return real(sql, hints)
    monkeypatch.setattr(odps, "run_sql", lost)
    with pytest.raises(SystemExit, match="再贴一次"):
        tune.tune(cloud, job, path, QUIET)
    assert set(json.loads(path.read_text(encoding="utf-8"))["steps"]) == {"大小", "once", "once_own", "once_no_order", "once_even", "两张表和分开写的一样", "换了写法也一样",
                                                                         "as_they_come", "as_they_come_own"}
    monkeypatch.setattr(odps, "run_sql", real)
    again = tune.tune(cloud, job, path, QUIET)
    assert set(again["steps"]) == set(out["steps"]) and not any("_once partition" in sql for sql, _ in odps.asked[done:])
    left = {t for t, in odps.con.execute("select table_name from information_schema.tables where table_catalog = 'memory'").fetchall()}
    assert {"ods_tb_behavior", "old_tb_funnel"} <= left and not any(t.startswith("try_log_") or t.endswith("_once") for t in left)


def test_a_new_day_gives_the_same_as_all_days(built, job):
    b.create(built, "_day")
    before = b.Job(job.sources, last=b.LAST-dt.timedelta(1), suffix="_day")
    b.build(built, b.daily(before, b.WORK), QUIET)
    assert max(r["dt"] for r in b.fetch(built, "ads_tb_retention_day")) == "2017-05-12"
    b.build(built, b.daily(b.Job(job.sources, first=b.LAST, suffix="_day"), b.WORK), QUIET)
    for table in b.REPORTS:
        assert b.differences(built, table, f"{table}_day", table)["different"] == 0, table


def test_a_new_day_reads_only_what_it_needs(job):
    """The funnel of a new day needs all views of one day and, of the days after it, only the pairs that did more than look."""
    sql = b.Job(job.sources, first=b.LAST).fill(b.text_of("ads_tb_funnel"))
    assert "where dt between '2017-05-06' and '2017-05-13' and (dt <= '2017-05-06' or act = '1')" in sql
    assert "dt between '2017-05-13' and '2017-05-13'" in b.Job(job.sources, first=b.LAST).fill(b.text_of("dws_tb_user_cate_day"))


def test_the_reports_mean_what_they_say(built, odps):
    """A few numbers counted by hand from the raw rows."""
    one = lambda sql: odps.con.execute(sql).fetchone()
    raw = "(select nick, btag, cate, (time_stamp + 28800) // 86400 as d from bigdata_public_dataset.commerce.behavior_log)"
    day = (dt.date(2017, 5, 1)-dt.date(1970, 1, 1)).days
    assert one("select active_users, pv, buy_users from ads_tb_traffic_daily where dt = '2017-05-01' and category = '全部'") == one(
        f"select count(distinct nick), sum(btag = 'pv'), count(distinct case when btag = 'buy' then nick end) from {raw} where d = {day}")
    assert one("select back_3 from ads_tb_retention where dt = '2017-05-01'")[0] == one(
        f"select count(*) from (select nick from {raw} where d = {day} intersect select nick from {raw} where d = {day+3})")[0]
    viewed, bought = one("select viewed, bought from ads_tb_funnel where dt = '2017-05-01' and category = '全部'")
    assert viewed == one(f"select count(*) from (select distinct nick, cate from {raw} where d = {day} and btag = 'pv')")[0]
    assert bought == one(f"select count(*) from (select nick, cate from {raw} where d = {day} and btag = 'pv' intersect "
                         f"select nick, cate from {raw} where d between {day} and {day+7} and btag = 'buy')")[0]
    assert one("select max(dt) from ads_tb_funnel")[0] == "2017-05-06"          # later days have not seen their seven days yet
    assert one("select back_1, back_3, back_7 from ads_tb_retention where dt = '2017-05-11'")[1:] == (None, None)


def test_the_sample_is_counted_again_by_another_program(odps, job, tmp_path, monkeypatch):
    cloud = Cloud(odps, tmp_path/"scanned.json", limit=1e9)
    monkeypatch.setattr(sample, "WHO", "uid % 4 = 1")
    out = sample.sample(cloud, job.sources, tmp_path/"sample.json", tmp_path/"rows", QUIET)
    assert out["raw"]["behavior"] > 5000 and {t: r["different"] for t, r in out["reports"].items()} == dict.fromkeys(b.REPORTS, 0)
    assert all(r["rows"] >= 20 for r in out["reports"].values()) and (tmp_path/"rows"/"behavior.parquet").exists()
    odps.con.execute("update ads_tb_funnel_s set wanted = wanted + 1 where dt = '2017-04-30' and category = '全部'")
    parts = {t: __import__("pyarrow.parquet").parquet.read_table(tmp_path/"rows"/f"{t}.parquet") for t in sample.RAW}
    wrong = sample.unlike("ads_tb_funnel", sample.local.reports(**parts)["ads_tb_funnel"], sample.keyed("ads_tb_funnel", b.fetch(cloud, "ads_tb_funnel_s")))
    assert [w["key"] for w in wrong] == [("2017-04-30", "全部")]


def test_the_comparisons(job, tmp_path, monkeypatch):
    odps = Odps()
    cloud = Cloud(odps, tmp_path/"scanned.json", limit=1e9)
    out = compare.compare(cloud, job, tmp_path/"compare.json", QUIET)
    names = [name for its in compare.blocks(job).values() for name, _, _ in its]
    assert len(names) == len(set(names)) == 32 and len(out["runs"]) == 3*32 and out["errors"] == {}
    assert {n for ways in compare.WAYS.values() for its in ways.values() for n in its} == set(names)
    assert all(d["different"] == 0 and d["rows"] for d in out["same"].values()) and len(out["same"]) == 5+5+2+1+3
    ran = {name: next(hints for r in out["runs"] if r["name"] == name for hints in [r["hints"]]) for name in names}
    assert ran["by_day"] == ran[b.ONCE] == b.OWN and ran["ads_tb_funnel as given"] == {} == ran["ads_tb_funnel_day"] and ran["ads_tb_funnel"]["odps.stage.reducer.num"] == "10"
    assert ran["cmp_people_switch_100"] == {"odps.stage.reducer.num": "100", "odps.sql.groupby.skewindata": "true"}
    assert len({next(r["name"] for r in out["runs"] if r["round"] == k) for k in range(3)}) == 3        # each round starts with another block
    by_day = [sql for sql, _ in odps.asked if "insert overwrite table ods_tb_behavior_try" in sql]
    assert by_day and all("distribute by dt\nsort by uid, cate, brand, ts" in sql and "distribute by dt, act\nsort by uid, cate" in sql for sql in by_day)
    left = {t for t, in odps.con.execute("select table_name from information_schema.tables where table_catalog = 'memory'").fetchall()}
    assert "ods_tb_behavior" in left and not any(t.endswith("_try") for t in left)

    from report import big
    good = big.results(out, dict(log=dict(raw=5, landed=5, other=1)), {t: dict(rows=3, different=0) for t in b.REPORTS})
    paid = lambda comparison, way: sum(r["billed"] for r in out["runs"] if r["name"] in compare.WAYS[comparison][way] and r["round"] == 1)
    assert good["comparisons"]["merge"]["direct"]["billed"] == pytest.approx(paid("merge", "direct")) and len(good["comparisons"]["merge"]["shared"]["parts"]) == 9
    assert good["shares"]["merged"] == pytest.approx(paid("merge", "shared")/paid("merge", "direct"), abs=1e-4)
    assert [c["met"] for c in good["criteria"].values()] == [True, True, good["shares"]["merged"] <= .5, good["shares"]["new_day"] <= .15]
    broken_up = json.loads(json.dumps(out))
    broken_up["same"]["old_tb_funnel = ads_tb_funnel"]["different"] = 2
    bad = big.results(broken_up, dict(log=dict(raw=5, landed=4, other=0)), {t: dict(rows=3, different=0) for t in b.REPORTS[1:]})
    assert [c["met"] for c in bad["criteria"].values()][:3] == [False]*3
    with pytest.raises(ValueError, match="every statement"):
        big.results(dict(out, runs=out["runs"][:-1]), {}, {})
    assert big.uneven(stages(SUMMARY)) == pytest.approx(29456101/16266600)

    asked = len(odps.asked)
    compare.compare(cloud, job, tmp_path/"compare.json", QUIET)             # all is there: nothing is run again
    assert len(odps.asked) == asked+2                                       # but the copies would be dropped if they were left
    lost = json.loads((tmp_path/"compare.json").read_text(encoding="utf-8"))
    kept = lost["runs"][:50]
    (tmp_path/"compare.json").write_text(json.dumps(dict(lost, runs=kept)), encoding="utf-8")
    b.create(cloud, "_try", own_log=True, tables=(compare.LOG, compare.PAIRS))
    again = compare.compare(cloud, job, tmp_path/"compare.json", QUIET)     # after a break only the missing runs are made
    assert [(r["round"], r["name"]) for r in again["runs"]] == [(r["round"], r["name"]) for r in out["runs"]] and again["runs"][:50] == kept


def test_a_statement_that_does_not_compile_stops_the_comparisons_before_they_start(job, tmp_path, monkeypatch):
    odps = Odps()
    cloud = Cloud(odps, tmp_path/"scanned.json", limit=1e9)
    price = odps.execute_sql_cost

    def picky(sql, hints=None):
        if "odps.stage.mapper.split.size" in hints:
            raise ValueError("ODPS-0130013: no such setting")
        return price(sql, hints)
    monkeypatch.setattr(odps, "execute_sql_cost", picky)
    with pytest.raises(ValueError, match="no such setting"):
        compare.compare(cloud, job, tmp_path/"compare.json", QUIET)
    assert not any("insert" in sql for sql, _ in odps.asked)


def test_nothing_has_changed_since_the_comparisons_were_locked():
    from big import lock
    assert lock.changed() == []


def test_other_endings(job):
    both = job.fill(b.text_of(b.ONCE, "sql_once"))
    assert b.arranged(both, "", "").count("distribute by") == 0 and b.arranged(both, *compare.BY_DAY).count("sort by uid, cate") == 2
    with pytest.raises(ValueError):
        b.arranged(both, "")


def test_the_official_run(job, tmp_path, monkeypatch):
    from big import official
    odps = Odps()
    monkeypatch.setattr(sample, "WHO", "uid % 4 = 1")
    out = official.official(Cloud(odps, tmp_path/"scanned.json", limit=1e9), job, tmp_path/"runs", tmp_path/"rows", tmp_path/"files", QUIET)
    assert out["errors"] == {} and set(out["steps"]) == {"每一行的去处", "抽 1% 用户核对", "取回报表"}
    assert all(r["raw"] == r["landed"] for r in out["steps"]["每一行的去处"].values()) and not any(r["different"] for r in out["steps"]["抽 1% 用户核对"].values())
    assert {p.stem for p in (tmp_path/"files").glob("*.csv")} == set(b.REPORTS) and (tmp_path/"runs"/"compare.json").exists()


def test_the_free_check_of_all_queries(cloud, job, tmp_path, monkeypatch):
    assert check.check(cloud, job, tmp_path/"check.json", QUIET) == (42, 0)
    real = cloud.price

    def refuses(sql, **hints):
        if "grouping sets" in sql:
            raise RuntimeError("ODPS-0130161: parse exception")
        return real(sql, **hints)
    monkeypatch.setattr(cloud, "price", refuses)
    n, failed = check.check(cloud, job, tmp_path/"check.json", QUIET)
    out = json.loads((tmp_path/"check.json").read_text(encoding="utf-8"))
    assert failed == sum("error" in v for v in out.values()) > 5 and all("grouping sets" in v["sql"] for v in out.values() if "error" in v)


def test_a_query_without_a_price_is_counted_afterwards(odps, tmp_path, monkeypatch):
    cloud = Cloud(odps, tmp_path/"scanned.json", limit=10)
    monkeypatch.setattr(cloud, "price", lambda sql, **hints: 1/0)
    r = cloud.run("a", "select count(distinct x) as n from (select 1 as x) as t group by x")
    assert (r["priced"], r["gb"], r["billed"], cloud.billed) == (False, 1., 1., 1.)


def test_complexity_as_in_the_price_list():
    assert complexity("select a, count(*) from t group by a") == 1
    assert complexity("insert overwrite table x select a from t join u on t.a = u.a group by a") == 1
    assert complexity("insert overwrite table x select distinct a from t join u on t.a = u.a group by a -- join join join") == 1.5
    assert complexity("select 1 "+"join "*20) == 4


def test_the_stages_of_a_job():
    s = stages(SUMMARY)
    assert s["M1"] == dict(machines=76, most_rows=9653478, average_rows=9516685) and s["R2_1"] == dict(machines=25, most_rows=29456101, average_rows=16266600)
    assert s["J4_1_2"] == dict(machines=4, most_rows=781176+266620, average_rows=777806+265442)         # a join reads from two sides
    assert stages(None) == {} == stages("nothing of the kind")


def test_the_lineage_of_the_pipeline():
    q = business.queries()
    for table in (*b.LANDING, *b.WORK):
        assert q.columns[table] == [*b.COLUMNS[table], *b.PARTS[table]], table           # the queries name their columns as the tables do
    assert q.order()[0] == "ods_tb_behavior" and set(q.columns) == {*b.LANDING, *b.WORK, *look.TABLES.values()}
    assert q.origin("ads_tb_funnel", "bought") >= {("behavior_log", "btag"), ("behavior_log", "time_stamp")}
    assert "ads_tb_ad_daily" not in q.impact("behavior_log") and {"ads_tb_ad_daily", "ads_tb_segment"} <= set(q.impact("adv_raw_sample"))
    assert set(q.impact("user_profile")) == {"ads_tb_segment"} and set(q.impact("adv_ad_feature", "cate_id")) == {"dwd_tb_impression", "ads_tb_ad_daily"}


def test_the_reports_come_down(built, odps, tmp_path, monkeypatch):
    """The totals and the busiest categories, row by row what the cloud has."""
    monkeypatch.setattr(reports, "TOP", 7)
    reports.fetch(built, tmp_path/"files", QUIET)
    with duckdb.connect(str(reports.load(tmp_path/"files", tmp_path/"taobao.duckdb")), read_only=True) as con:
        for table in b.REPORTS:
            columns = ", ".join([*b.PARTS[table], *b.COLUMNS[table]])
            here = {tuple(str(x) for x in r) for r in con.execute(f"select {columns} from {table}").fetchall()}
            there = {tuple(str(x) for x in r) for r in odps.con.execute(f"select {columns} from {table}").fetchall()}
            assert here and here <= there and (len(here) < len(there)) == (table in reports.BUSY), table
        top = [c for c, in odps.con.execute("""select category from ads_tb_traffic_daily where category <> '全部' group by 1 order by sum(pv) desc, 1 limit 7""").fetchall()]
        for table in ("ads_tb_traffic_daily", "ads_tb_funnel"):
            assert {c for c, in con.execute(f"select distinct category from {table}").fetchall()} == {"全部", *top}
        assert con.execute("select count(*) from ads_tb_retention where back_7 is null").fetchone() == (7,)
        assert con.execute("select max(dt) from ads_tb_traffic_daily").fetchone() == (dt.date(2017, 5, 13),)


def test_the_second_business_uses_the_same_program(built, tmp_path):
    """The reports in a file of their own, and the agent's tools on it."""
    from shop import faults
    from shop.agent import SCHEMA_ONLY, Agent
    from shop.tools import Tools
    reports.fetch(built, tmp_path/"files", QUIET)
    reports.load(tmp_path/"files", tmp_path/"taobao.duckdb")
    con = faults.connect(db=tmp_path/"taobao.duckdb")
    tools = Tools(con, None, {}, business.queries(), checks=checks)
    assert tools.check_quality()["problems"] == "没有发现问题" and "error" in tools.check_quality("dws_order")
    assert tools.get_lineage("user_profile", "down")["reports"] == ["ads_tb_segment"]
    text = Agent(None, tools, SCHEMA_ONLY, business.TAOBAO).system
    assert "今天是 2017-05-14" in text and "ads_tb_funnel(" in text and "dws_order" not in text
    con.close()
    with duckdb.connect(str(tmp_path/"taobao.duckdb")) as con:
        con.execute("delete from ads_tb_retention where dt = '2017-05-02'")
        con.execute("insert into ads_tb_segment select * from ads_tb_segment limit 1")
    con = faults.connect(db=tmp_path/"taobao.duckdb")
    found = Tools(con, None, {}, business.queries(), checks=checks).check_quality(day="2017-05")["problems"]
    assert {(p["rule"], p.get("table")) for p in found} == {("数据缺失", "ads_tb_retention"), ("数据重复", "ads_tb_segment"), ("数据缺失", None)}    # None: May 14 to 31
    con.close()


def test_the_documents_of_the_second_business(built, tmp_path):
    """Every entry names tables and columns that exist, and its queries run. Whether they hold is a question for the real reports."""
    from shop import docs
    entries, columns = docs.read(business.TAOBAO.knowledge), business.queries().columns
    assert len(entries) > 30 and {"rule.not_available", "rule.date_range"} <= {e.id for e in entries}
    for e in entries:
        for table, _, column in (s.partition(".") for s in e.sources):
            assert table in columns and (not column or column in columns[table]), e.id
        for id in re.findall(r"\b(?:metric|table|rule|change|runbook|event)\.\w+", e.text):
            assert id in {x.id for x in entries}, (e.id, id)
    reports.fetch(built, tmp_path/"files", QUIET)
    with duckdb.connect(str(reports.load(tmp_path/"files", tmp_path/"taobao.duckdb")), read_only=True) as con:
        assert docs.contradicted(con, business.TAOBAO.knowledge) == {"rule.top_categories": ["和数据不符"]}          # the made-up log has only 60 categories


def test_the_questions_of_the_second_business(built, tmp_path):
    from eval import score, taobao_make
    from fake import Clerk
    from shop import docs, tools
    reports.fetch(built, tmp_path/"files", QUIET)
    taobao_make.main(tmp_path, tmp_path/"files", reports.load(tmp_path/"files", tmp_path/"taobao.duckdb"))
    asked = [json.loads(line) for name in ("taobao_dev", "taobao_test") for line in (tmp_path/f"{name}.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(asked) == 40 == len({q["question"] for q in asked}) == len({q["id"] for q in asked}) and not any("{" in q["question"] for q in asked)
    known = {e.id for e in docs.read(business.TAOBAO.knowledge)} | {"get_lineage", "check_quality"}
    for q in asked:
        assert q["docs"] and set(q["docs"]) <= known, q["id"]
        assert set((q["causes"] or {}).get("need", [])) <= set(tools.CAUSES) and q["kind"] in score.KINDS
        assert score.judge(q, dict(Clerk.gold(q), answer="……", evidence=q["docs"][:1])) == dict(right=True, parts=score.judge(q, dict(Clerk.gold(q), evidence=[]))["parts"], sourced=True), q["id"]
        silent = dict(status="answered", value="", causes=[], tables=[], evidence=[])
        assert not score.judge(q, silent)["right"], q["id"]
    tables = {q["id"]: set(q["tables"]) for q in asked if q["tables"]}
    assert tables == {"p08": {"ads_tb_segment"}, "q16": {"ads_tb_funnel"}, "q24": {"ads_tb_ad_daily"}, "q25": {"ads_tb_traffic_daily", "ads_tb_retention", "ads_tb_segment"}}


def test_the_real_reports_carry_the_documents_and_the_questions(tmp_path):
    """The files that came down from MaxCompute: every document holds, and the locked questions are what they give."""
    from eval import lock, taobao_make
    from shop import docs, faults
    db = reports.load(reports.FILES, tmp_path/"taobao.duckdb")
    assert docs.doubtful(faults.connect(db=db), business.TAOBAO.knowledge, business.queries()) == {}
    taobao_make.main(tmp_path, reports.FILES, db)
    for name in ("taobao_dev", "taobao_test"):
        assert (tmp_path/f"{name}.jsonl").read_text(encoding="utf-8") == (taobao_make.HERE/f"{name}.jsonl").read_text(encoding="utf-8"), name
    assert lock.changed("taobao_questions") == [] == lock.changed("taobao_program")


def test_the_numbers_of_the_comparisons():
    """results/big.json is what the records give, and the criteria that need no model are met."""
    from report import big
    read = lambda path: json.loads((big.ROOT/path).read_text(encoding="utf-8"))
    steps = read("big/runs/official.json")["steps"]
    out = big.results(read("big/runs/compare.json"), steps["每一行的去处"], steps["抽 1% 用户核对"])
    assert json.loads(json.dumps(out)) == read("results/big.json") and all(c["met"] for c in out["criteria"].values())
    assert out["rows"]["ods_tb_behavior"]["raw"] == 723268134 and out["comparisons"]["merge"]["direct"]["billed"] > 3*out["comparisons"]["merge"]["shared"]["billed"]


def test_the_first_evening(tmp_path, monkeypatch):
    odps = Odps()
    cloud = Cloud(odps, tmp_path/"scanned.json", limit=1e9)
    monkeypatch.setattr(sample, "WHO", "uid % 4 = 1")
    out = first.first(cloud, tmp_path/"runs", tmp_path/"rows", QUIET)
    assert out["errors"] == {} and out["check"] == (42, 0) and len(out["steps"]) == 10 and out["steps"]["ads_tb_funnel"]["stages"]["R2_1"]["machines"] == 25
    assert out["rows"]["ods_tb_behavior"]["raw"] == out["rows"]["ods_tb_behavior"]["landed"]
    assert {p.name for p in (tmp_path/"runs").iterdir()} == {"look.json", "check.json", "trial.json", "sample.json"}

    real = odps.run_sql

    def sometimes(sql, hints=None):
        if "ads_tb_funnel" in sql and "insert" in sql:
            raise RuntimeError("ODPS-0130161: parse exception near grouping")
        return real(sql, hints)
    monkeypatch.setattr(odps, "run_sql", sometimes)
    out = first.first(cloud, tmp_path/"again", tmp_path/"rows", QUIET)
    assert set(out["errors"]) == {"ads_tb_funnel", "抽样核对"} and len(out["steps"]) == 9 and "grouping" in out["errors"]["ads_tb_funnel"]


def test_the_first_evening_without_access(tmp_path, monkeypatch):
    odps = Odps()
    monkeypatch.setattr(odps, "get_table", lambda *a, **k: 1/0)
    out = first.first(Cloud(odps, tmp_path/"scanned.json"), tmp_path/"runs", tmp_path/"rows", QUIET)
    assert out["steps"] == {} and "error" in json.loads((tmp_path/"runs"/"look.json").read_text(encoding="utf-8"))["tables"]["behavior"]
