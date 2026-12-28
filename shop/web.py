"""A page to ask on, and the same answers as a stream of steps for other programs.

    python -m shop.web        # http://127.0.0.1:8000
"""
import argparse
import dataclasses
import json
import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field

from .agent import FULL, Office
from .model import OverBudget

PAGE = Path(__file__).with_name("page.html")
AT_ONCE = 4                                 # questions answered side by side; more have to wait
WAY = dataclasses.replace(FULL, name="web", tools=(*FULL.tools, "draw_chart"), rules=FULL.rules+"""
- 结果是一串数的时候，比如按月、按州，另外用 draw_chart 画一张图。""")


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=300)


def create(office):
    app, room = FastAPI(title="电商经营数据助手"), threading.Semaphore(AT_ONCE)

    @app.get("/", response_class=HTMLResponse)
    def page():
        return PAGE.read_text(encoding="utf-8")

    @app.get("/health")
    def health():
        return dict(ok=True, documents=len(office.index.entries), doubtful=len(office.known), model=getattr(office.model, "name", None))

    @app.get("/entry/{name}")
    def entry(name: str):
        """One entry of the documents, for a click on a source."""
        if name not in office.index.entries:
            raise HTTPException(404, "没有这个条目")
        e = office.index.entries[name]
        return dict(id=e.id, title=e.title, text=e.text, sources=e.sources, file=e.file, doubtful=office.known.get(name, []))

    @app.post("/ask")
    def ask(asked: Question):
        """The steps one by one as server-sent events, the answer last."""
        return StreamingResponse(steps(asked.question), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    def steps(question):
        send = lambda event: f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        if office.model is None:
            yield send(dict(kind="error", text="还没有模型的密钥。先运行 python -m shop.key，再重新启动。"))
            return
        with room:
            agent = office.agent(WAY)
            try:
                for event in agent.stream(question):
                    yield send(event)
            except OverBudget as error:
                yield send(dict(kind="error", text=str(error)))
            except Exception as error:
                yield send(dict(kind="error", text=f"模型没有回应（{type(error).__name__}）。过一会儿再问一次。"))
            finally:
                agent.tools.con.close()
    return app


def main():
    import uvicorn

    from . import business, key
    from .model import Bailian
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--business", choices=["olist", "taobao"], default="olist")
    given = parser.parse_args()
    app = create(Office(Bailian() if key.read()[0] else None, business=business.find(given.business)))
    print(f"在浏览器里打开 http://127.0.0.1:{given.port}，按 Ctrl+C 停止", flush=True)
    uvicorn.run(app, host=given.host, port=given.port, log_level="warning")


if __name__ == "__main__":
    main()
