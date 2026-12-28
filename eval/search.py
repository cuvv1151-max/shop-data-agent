"""How often the right document is among the five that the agent gets to see, for each way of searching. Practice questions only.

    python -m eval.search runs/dev1        # runs/dev1/search.json
"""
import json
import sys
from pathlib import Path

from shop import docs
from shop.search import Index

from .score import questions

WAYS = {"关键词": ("words", False), "向量": ("meaning", False), "两种合并": ("both", False), "合并后重排": ("both", True)}


def recall(index, asked, ways=WAYS, k=5):
    """{way: share of questions with a right document among the first k, and the mean of 1/place}"""
    out = {}
    for name, (way, rerank) in ways.items():
        places = []
        for q in asked:
            ids = [e.id for e, _ in index.search(q["question"], k, way, rerank)]
            places.append(min((ids.index(d)+1 for d in q["docs"] if d in ids), default=None))
        out[name] = dict(found=sum(p is not None for p in places)/len(places), reciprocal=sum(1/p for p in places if p)/len(places),
                         missed=[q["id"] for q, p in zip(asked, places) if p is None])
    return out


def main():
    from shop.model import Bailian
    asked = questions("dev")
    result = recall(Index(docs.read(), Bailian()), asked)
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    (folder/"search.json").write_text(json.dumps(result, ensure_ascii=False, indent=1)+"\n", encoding="utf-8", newline="\n")
    for name, r in result.items():
        print(f"{name.ljust(12-len(name))}前 5 条里有正确的文档：{r['found']:.0%}，没找到的：{'、'.join(r['missed']) or '无'}")


if __name__ == "__main__":
    main()
