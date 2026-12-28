"""Finds document entries for a question: words (BM25) and meaning (vectors) side by side in Milvus, joined by rank, then reranked."""
import hashlib
import json
import logging
import os
import shutil
import tempfile
import threading
import warnings
import zlib

from . import DATA

warnings.filterwarnings("ignore", category=SyntaxWarning)       # jieba still writes "\." in its patterns
logging.getLogger("jieba").setLevel(logging.ERROR)
WIDE = 20                                                       # how many candidates each way brings
TITLE = 3                                                       # words of the title count this much more than those of the text
STOP = ("的 了 是 在 和 与 或 也 都 就 要 有 没有 怎么 什么 哪 哪些 多少 为什么 算 不 能 吗 呢 请 帮 我 看看 一下 这 那 "
        "， 。 ？ 、 ； ： （ ） “ ”").split()


def by_letters(texts, size=512):
    """Vectors without a model, from pairs of letters. For tests and for a computer without a key."""
    out = []
    for text in texts:
        v = [0.]*size
        for pair in zip(text.lower(), text.lower()[1:]):
            v[zlib.crc32("".join(pair).encode()) % size] += 1
        length = sum(x*x for x in v)**.5 or 1.
        out.append([x/length for x in v])
    return out


def remembered(texts, embed, name, folder=DATA/"vectors"):
    """Vectors of the documents, asked for once per text and model."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder/f"{name}.json"
    known = json.loads(path.read_text()) if path.exists() else {}
    keys = [hashlib.sha256(t.encode()).hexdigest()[:20] for t in texts]
    new = {k: t for k, t in zip(keys, texts) if k not in known}
    if new:
        known |= {k: [round(x, 6) for x in v] for k, v in zip(new, embed(list(new.values())))}
        path.write_text(json.dumps(known))
    return [known[k] for k in keys]


class Index:
    def __init__(self, entries, model=None):
        from pymilvus import DataType, Function, FunctionType, MilvusClient
        self.entries, self.model, self.lock = {e.id: e for e in entries}, model, threading.Lock()
        self.embed = model.embed if hasattr(model, "embed") else by_letters
        texts = [self.words(e) for e in entries]
        vectors = remembered(texts, self.embed, "bailian") if hasattr(model, "embed") else self.embed(texts)
        for name in ("no_proxy", "NO_PROXY"):       # the store runs on this computer; no proxy may get in between
            os.environ[name] = ",".join(dict.fromkeys(filter(None, [*os.environ.get(name, "").split(","), "127.0.0.1", "localhost"])))
        self.folder = tempfile.mkdtemp(prefix="shop-milvus-")
        self.client = MilvusClient(f"{self.folder}/docs.db")
        s = self.client.create_schema(auto_id=False, enable_dynamic_field=False)
        s.add_field("id", DataType.VARCHAR, is_primary=True, max_length=100)
        s.add_field("text", DataType.VARCHAR, max_length=8000, enable_analyzer=True, analyzer_params={
            "tokenizer": "jieba", "filter": [{"type": "stop", "stop_words": STOP}]})
        s.add_field("sparse", DataType.SPARSE_FLOAT_VECTOR)
        s.add_field("dense", DataType.FLOAT_VECTOR, dim=len(vectors[0]))
        s.add_function(Function(name="bm25", function_type=FunctionType.BM25, input_field_names=["text"], output_field_names=["sparse"]))
        i = self.client.prepare_index_params()
        i.add_index("dense", index_type="FLAT", metric_type="COSINE")
        i.add_index("sparse", index_type="SPARSE_INVERTED_INDEX", metric_type="BM25")
        self.client.create_collection("docs", schema=s, index_params=i)
        self.client.insert("docs", [dict(id=e.id, text=f"{e.title} "*TITLE+t, dense=v) for e, t, v in zip(entries, texts, vectors)])

    @staticmethod
    def words(entry):
        return f"{entry.title}\n{entry.prose}\n{' '.join(entry.sources)}"

    def candidates(self, query, way="both"):
        """Entry ids by one way or by both joined with reciprocal ranks."""
        from pymilvus import AnnSearchRequest, RRFRanker
        vector = self.embed([query])[0] if way != "words" else None
        ask = dict(words=("sparse", query), meaning=("dense", vector))
        with self.lock:
            if way != "both":
                hits = self.client.search("docs", data=[ask[way][1]], anns_field=ask[way][0], limit=WIDE, output_fields=["id"])
            else:
                hits = self.client.hybrid_search("docs", [AnnSearchRequest(data=[d], anns_field=f, param={}, limit=WIDE)
                                                          for f, d in ask.values()], RRFRanker(60), limit=WIDE, output_fields=["id"])
        return [h["id"] for h in hits[0]]

    def search(self, query, k=5, way=None, rerank=True):
        """[(entry, score)], best first. Without a model for vectors the words alone find more than the makeshift does."""
        ids = self.candidates(query, way or ("both" if hasattr(self.model, "embed") else "words"))
        if rerank and hasattr(self.model, "rerank"):
            return [(self.entries[ids[place]], score) for place, score in self.model.rerank(query, [self.words(self.entries[i]) for i in ids], k)]
        return [(self.entries[i], 1/(60+n)) for n, i in enumerate(ids[:k], 1)]

    def close(self):
        self.client.close()
        shutil.rmtree(self.folder, ignore_errors=True)
