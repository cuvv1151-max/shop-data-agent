"""The results program and the separate check have to agree, and the check has to notice when somebody changes a log."""
import json
import random

from eval import score
from fake import Clerk
from report import check, results


def made_up(folder):
    """A complete test with made-up answers: right ones, refusals and answers without a source."""
    rng, asked = random.Random(3), score.questions("test")
    for arm, errs in (("schema", .5), ("first", .3), ("final", .1)):
        with open(folder/f"{arm}.jsonl", "w", encoding="utf-8", newline="\n") as f:
            for q in asked:
                for repeat in range(3):
                    wrong = rng.random() < errs
                    given = dict(dict(status="not_found", value="", causes=[], tables=[]) if wrong else Clerk.gold(q), answer="……",
                                 evidence=q["docs"][:1] if rng.random() < .95 else [])
                    f.write(json.dumps(dict(id=q["id"], repeat=repeat, question=q["question"], answer=given, events=[], seconds=1., yuan=.001), ensure_ascii=False)+"\n")
    (folder/"about.json").write_text("{}")


def test_both_ways_to_count_agree(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(check, "locks", lambda: [])
    made_up(tmp_path)
    told = results.main(tmp_path, tmp_path/"test.json")
    assert [c["name"] for c in told["criteria"]] == ["答对", "依据", "查不到", "报警", "合并"] and told["criteria"][0]["passed"]
    assert check.main(tmp_path, tmp_path/"test.json")
    log = tmp_path/"final.jsonl"
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    right = next(r for r in rows if r["answer"]["status"] == "answered")
    right["answer"]["status"] = "failed"
    log.write_text("".join(json.dumps(r, ensure_ascii=False)+"\n" for r in rows), encoding="utf-8")
    assert not check.main(tmp_path, tmp_path/"test.json") and "final 答对" in capsys.readouterr().out
