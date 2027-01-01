"""The results program and the separate check have to agree, and the check has to notice when somebody changes a log."""
import collections
import json
import random

import pytest
from fastapi.testclient import TestClient

from eval import score
from fake import Clerk
from report import after, check, replay, results


def made_up(folder, name="test"):
    """A complete test with made-up answers: right ones, refusals and answers without a source."""
    rng, asked = random.Random(3), score.questions(name)
    for arm, errs in (("schema", .5), ("first", .3), ("final", .1)):
        if arm not in results.TESTS[name]["arms"]:
            continue
        with open(folder/f"{arm}.jsonl", "w", encoding="utf-8", newline="\n") as f:
            for q in asked:
                for repeat in range(3):
                    wrong = rng.random() < errs
                    given = dict(dict(status="not_found", value="", causes=[], tables=[]) if wrong else Clerk.gold(q), answer="……",
                                 evidence=q["docs"][:1] if rng.random() < .95 else [])
                    f.write(json.dumps(dict(id=q["id"], repeat=repeat, question=q["question"], answer=given, events=[], seconds=1., yuan=.001), ensure_ascii=False)+"\n")
    (folder/"about.json").write_text("{}")


@pytest.mark.parametrize("name, criteria", [("test", ["答对", "依据", "查不到", "报警", "合并"]), ("taobao_test", ["答对"])])
def test_both_ways_to_count_agree(tmp_path, monkeypatch, capsys, name, criteria):
    monkeypatch.setattr(check, "locks", lambda parts: [])
    made_up(tmp_path, name)
    told = results.main(tmp_path, tmp_path/"test.json", name)
    assert [c["name"] for c in told["criteria"]] == criteria and told["criteria"][0]["passed"]
    assert check.main(tmp_path, tmp_path/"test.json", name)
    log = tmp_path/"final.jsonl"
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    right = next(r for r in rows if r["answer"]["status"] == "answered")
    right["answer"]["status"] = "failed"
    log.write_text("".join(json.dumps(r, ensure_ascii=False)+"\n" for r in rows), encoding="utf-8")
    assert not check.main(tmp_path, tmp_path/"test.json", name) and "final 答对" in capsys.readouterr().out


def test_a_query_may_only_differ_for_a_known_reason():
    many = lambda *rows: collections.Counter(rows)
    assert check.why_different("select a from t limit 1", many(("x",)), many(("y",))) and check.why_different("select a from t", many((.12345,)), many((.12351,)))
    assert check.why_different("select a from t", many((1.,)), many((2.,))) is None and check.why_different("select a from t", many(("x",)), many()) is None


@pytest.mark.parametrize("name, entry", [("test", "metric.income"), ("taobao_test", "metric.retention")])
def test_the_records_can_be_seen_on_the_page(name, entry):
    client, asked = TestClient(replay.create(name, pause=0)), score.questions(name)
    told = {r["id"]: r for r in score.records(replay.ROOT/"runs"/name)["final"] if r["repeat"] == 0}
    page = client.get("/").text
    assert page.count("<dd><button>") == len(asked)
    assert page.count("这一遍答错") == sum(not score.judge(q, told[q["id"]]["answer"])["right"] for q in asked)
    says = lambda question: [json.loads(part.removeprefix("data: ")) for part in client.post("/ask", json=dict(question=question)).text.strip().split("\n\n")]
    one = told[asked[0]["id"]]
    assert says(asked[0]["question"]) == [*one["events"], dict(kind="answer", seconds=one["seconds"], **one["answer"])]
    assert says("别的问题")[0]["kind"] == "error" and client.get(f"/entry/{entry}").status_code == 200 and client.get("/entry/nope").status_code == 404


def test_what_was_looked_at_afterwards(tmp_path):
    told = after.main(out=tmp_path/"after.json")
    assert (tmp_path/"after.json").read_text(encoding="utf-8") == (after.ROOT/"results"/"after.json").read_text(encoding="utf-8")
    asked = {q["id"]: q for q in score.questions("test")}
    for arm, rows in score.records(after.ROOT/"runs"/"test").items():
        right = sum(score.judge(asked[r["id"]], r["answer"])["right"] for r in rows)
        assert told[arm]["right_in_the_end"] == right == len(rows)-sum(told[arm]["reasons"].values()) and told[arm]["right_at_first"] <= len(rows)
