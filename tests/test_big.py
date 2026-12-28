"""The work on MaxCompute, rehearsed on this computer with a small made-up copy of the tables."""
import json

import pytest

from big import key, look
from big.cloud import Cloud, OverLimit
from odps_fake import Odps


@pytest.fixture(scope="module")
def odps():
    return Odps()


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
    cloud, real = Cloud(odps, tmp_path/"scanned.json"), odps.execute_sql

    def sometimes(sql, hints=None):
        if "percentile_approx" in sql:
            raise RuntimeError("ODPS-0130161: account LTAI0123456789 has no such function")
        return real(sql, hints)
    monkeypatch.setattr(odps, "execute_sql", sometimes)
    cloud.secret = "LTAI0123456789"
    assert look.look(cloud, tmp_path/"look.json", lambda *a, **k: None) == 2
    out = json.loads((tmp_path/"look.json").read_text(encoding="utf-8"))["queries"]
    assert "***" in out["广告信息：价格"]["error"] and "LTAI" not in json.dumps(out) and "rows" in out["行为：最热的类目"]


def test_the_limit(odps, tmp_path):
    cloud = Cloud(odps, tmp_path/"scanned.json", limit=2.5)
    cloud.run("a", "select 1 as x")
    cloud.run("b", "select 1 as x")
    with pytest.raises(OverLimit):
        cloud.run("c", "select 1 as x")
    assert cloud.run("d", "-- 说明\ncreate table free_of_charge (x bigint)")["billed"] == 0 and cloud.billed == 2


def test_the_access_is_looked_at_before_it_is_saved():
    good = ("LTAI5tAbCdEfGh123456", "abcdefghij0123456789ABCDEFGHIJ", "taobao_log", "cn-beijing")
    assert key.problem(*good) is None
    for place, bad in enumerate(("AKID123456789", "short", "Taobao-Log", "北京")):
        assert key.problem(*good[:place], bad, *good[place+1:])
