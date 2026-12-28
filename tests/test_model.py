"""The calls to the service, against a small imitation of it on this computer."""
import http.server
import json
import threading

import pytest

from shop import key
from shop.model import Bailian, OverBudget, Purse


class Service(http.server.BaseHTTPRequestHandler):
    seen = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.seen.append((self.path, self.headers["Authorization"], body))
        if body.get("stream"):
            return self.pieces(body)
        if self.path.endswith("/chat/completions"):
            call = dict(id="c1", type="function", function=dict(name="run_sql", arguments='{"sql": "select 1"}'))
            out = dict(id="x", object="chat.completion", created=0, model=body["model"], usage=dict(prompt_tokens=1000, completion_tokens=100, total_tokens=1100),
                       choices=[dict(index=0, finish_reason="tool_calls", message=dict(role="assistant", content="", tool_calls=[call]))])
        elif self.path.endswith("/embeddings"):
            out = dict(object="list", model=body["model"], usage=dict(prompt_tokens=10, total_tokens=10),
                       data=[dict(object="embedding", index=k, embedding=[float(len(t)), 1.]) for k, t in enumerate(body["input"])][::-1])
        else:
            out = dict(results=[dict(index=1, relevance_score=.9), dict(index=0, relevance_score=.2)][:body["top_n"]], usage=dict(total_tokens=20))
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def pieces(self, body):
        """The same call, cut into pieces the way a stream brings it."""
        delta = lambda **d: dict(id="x", object="chat.completion.chunk", created=0, model=body["model"], choices=[dict(index=0, delta=d, finish_reason=None)])
        call = lambda **f: dict(index=0, id=f.pop("id", None), type="function", function=f)
        out = [delta(role="assistant", content=None, reasoning_content="先想一想"), delta(tool_calls=[call(id="c1", name="run_sql", arguments="")]),
               delta(tool_calls=[call(arguments='{"sql": ')]), delta(tool_calls=[call(arguments='"select 1"}')]),
               dict(id="x", object="chat.completion.chunk", created=0, model=body["model"], choices=[], usage=dict(prompt_tokens=1000, completion_tokens=300, total_tokens=1300))]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write("".join(f"data: {json.dumps(o)}\n\n" for o in out).encode()+b"data: [DONE]\n\n")

    def log_message(self, *a):
        pass


@pytest.fixture
def model(tmp_path):
    Service.seen.clear()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Service)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield Bailian(secret="sk-test-only", base=f"http://127.0.0.1:{server.server_port}", purse=Purse(tmp_path/"cost.json", .01))
    server.shutdown()


def test_a_reply_with_a_tool_call(model):
    reply = model.chat([dict(role="user", content="数一数")], [dict(type="function", function=dict(name="run_sql", parameters={}))], seed=2)
    assert reply.calls == [("c1", "run_sql", '{"sql": "select 1"}')] and reply.tokens == (1000, 100)
    assert reply.message()["tool_calls"][0]["function"]["name"] == "run_sql"
    path, secret, body = Service.seen[0]
    assert path == "/compatible-mode/v1/chat/completions" and secret == "Bearer sk-test-only"
    assert (body["temperature"], body["seed"], body["enable_thinking"]) == (0, 2, False)


def test_a_model_that_thinks_first_answers_in_pieces(model):
    model.thinking = True
    reply = model.chat([dict(role="user", content="数一数")], [dict(type="function", function=dict(name="run_sql", parameters={}))])
    assert reply.calls == [("c1", "run_sql", '{"sql": "select 1"}')] and reply.tokens == (1000, 300) and reply.text == ""
    assert Service.seen[0][2]["enable_thinking"] and Service.seen[0][2]["stream_options"] == {"include_usage": True}


def test_vectors_come_back_in_order(model):
    assert [v[0] for v in model.embed(["甲"*k for k in range(1, 24)])] == list(range(1, 24)) and len(Service.seen) == 3


def test_reranking(model):
    assert model.rerank("问", ["甲", "乙"], 2) == [(1, .9), (0, .2)] and Service.seen[0][0] == "/compatible-api/v1/reranks"


def test_the_purse_stops_at_its_limit(model):
    for _ in range(16):
        model.chat([], [])
    assert model.purse.spent == pytest.approx(16*(1000*.4+100*2.4)/1e6)
    with pytest.raises(OverBudget):
        model.chat([], [])
    assert Purse(model.purse.path, 1).spent == model.purse.spent        # the next program knows it too


def test_the_key_stays_out_of_the_repository(tmp_path, monkeypatch):
    from shop import ROOT
    assert ROOT not in key.FILE.parents
    monkeypatch.setattr(key, "FILE", tmp_path/"key.json")
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    monkeypatch.delenv("DASHSCOPE_WORKSPACE", raising=False)
    assert key.read() == (None, None)
    key.save(key="sk-0123456789", workspace="llm-1")
    key.save(maxcompute=dict(project="x"))
    assert key.read() == ("sk-0123456789", "llm-1")
    assert key.problem("sk-0123456789", "") is None and key.problem("0123456789", "") and key.problem("sk-0123 456789", "") and key.problem("sk-0123456789", "a b")
