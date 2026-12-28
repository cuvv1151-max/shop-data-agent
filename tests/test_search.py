import pytest

from shop import docs, search


@pytest.mark.parametrize("question, entry", [
    ("财务月报的收入怎么算", "metric.income"), ("GMV 包含运费吗", "metric.gmv"), ("复购率怎么算", "metric.repeat_rate"), ("金额单位是什么", "rule.currency"),
    ("运营日报和财务月报为什么对不上", "runbook.gmv_vs_income"), ("卡车司机罢工", "event.truck_strike"), ("有没有转化率", "rule.not_available"),
    ("A 级卖家的门槛什么时候改的", "change.level_2018"), ("邮编关联不上", "rule.zip_pad"), ("改一张表会影响哪些报表", "runbook.impact")])
def test_words_alone_find_the_entry(index, question, entry):
    assert entry in [e.id for e, _ in index.search(question, 5)]


class Model:
    """Vectors from pairs of letters, and a second look that likes short texts."""
    asked = 0

    def embed(self, texts):
        self.asked += len(texts)
        return search.by_letters(texts)

    def rerank(self, query, texts, n):
        return sorted(((k, 1/len(t)) for k, t in enumerate(texts)), key=lambda x: -x[1])[:n]


def test_words_and_meaning_are_joined_and_looked_at_again(tmp_path, monkeypatch):
    monkeypatch.setattr(search, "remembered", lambda texts, embed, name: embed(texts))
    model, entries = Model(), docs.read()[:40]
    index = search.Index(entries, model)
    try:
        assert model.asked == 40
        both = index.candidates("下单量怎么算")
        assert set(index.candidates("下单量怎么算", "words")[:3]) <= set(both) and "metric.orders" in both[:5]
        found = index.search("下单量怎么算", 5)
        assert len(found) == 5 and [s for _, s in found] == sorted((s for _, s in found), reverse=True)
        assert [e.id for e, _ in index.search("下单量怎么算", 5, rerank=False)] == both[:5]
    finally:
        index.close()


def test_vectors_are_asked_for_once(tmp_path):
    model = Model()
    first = search.remembered(["甲", "乙"], model.embed, "x", tmp_path)
    assert search.remembered(["乙", "甲", "丙"], model.embed, "x", tmp_path)[:2] == first[::-1] and model.asked == 3
