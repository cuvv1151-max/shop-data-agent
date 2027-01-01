"""A test on the page once more, from its logs: every step and answer as it was, wrong ones too. Needs no key, no network and no warehouse.

    python -m report.replay                  # http://127.0.0.1:8001
    python -m report.replay taobao_test      # the questions about Taobao's logs
"""
import argparse
import html
import json
import re
import time

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse

from eval.score import judge, questions, records
from shop import ROOT, docs
from shop.business import find
from shop.web import PAGE, Question

TESTS = dict(test=("olist", "电商经营数据助手"), taobao_test=("taobao", "淘宝用户行为数据助手"))
STYLE = "<style>.ideas small { white-space: nowrap } @media (min-width: 861px) { .ideas dd { grid-column: 2 } }</style>"


def create(name="test", arm="final", pause=.7, folder=None):
    business, title = TESTS[name]
    app, entries = FastAPI(title="正式测试的记录"), {e.id: e for e in docs.read(find(business).knowledge)}
    asked = {q["question"]: q for q in questions(name)}
    told = {r["question"]: r for r in records(folder or ROOT/"runs"/name)[arm] if r["repeat"] == 0}

    def listed():
        out = []
        for kind in dict.fromkeys(q["kind"] for q in asked.values()):
            out.append(f"<dt>{kind}</dt>")
            for text, q in asked.items():
                if q["kind"] == kind:
                    wrong = "" if judge(q, told[text]["answer"])["right"] else " <small>这一遍答错</small>"
                    out.append(f"<dd><button>{html.escape(text)}</button>{wrong}</dd>")
        return "".join(out)

    @app.get("/", response_class=HTMLResponse)
    def page():
        text = PAGE.read_text(encoding="utf-8").replace("<h1>电商经营数据助手</h1>", f"<h1>{title}：正式测试的记录</h1>")
        text = text.replace("问一个经营数据的问题", "这里是回放，点下面的题").replace("</head>", STYLE+"</head>")
        return re.sub(r'(<dl class="ideas">).*?(</dl>)', lambda m: m[1]+listed()+m[2], text, count=1, flags=re.S)

    @app.get("/entry/{name}")
    def entry(name: str):
        if name not in entries:
            raise HTTPException(404, "没有这个条目")
        e = entries[name]
        return dict(id=e.id, title=e.title, text=e.text, sources=e.sources, file=e.file, doubtful=[])

    @app.post("/ask")
    def ask(q: Question):
        return StreamingResponse(steps(q.question.strip()), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    def steps(question):
        send = lambda event: f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        if question not in told:
            yield send(dict(kind="error", text="这里只能看正式测试的题。要问别的，填好密钥后运行 python -m shop.web。"))
            return
        for event in told[question]["events"]:
            time.sleep(pause if event["kind"] == "model" else 0)
            yield send(event)
        yield send(dict(kind="answer", seconds=told[question]["seconds"], **told[question]["answer"]))
    return app


if __name__ == "__main__":
    import uvicorn
    parser = argparse.ArgumentParser()
    parser.add_argument("test", nargs="?", choices=list(TESTS), default="test")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--arm", choices=["schema", "first", "final"], default="final")
    given = parser.parse_args()
    print(f"打开 http://127.0.0.1:{given.port} ，按 Ctrl+C 停止")
    uvicorn.run(create(given.test, given.arm), host="127.0.0.1", port=given.port, log_level="warning")
