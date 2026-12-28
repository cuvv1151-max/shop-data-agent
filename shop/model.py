"""The language model behind an interface like OpenAI's: chat with tools, embeddings, reranking, and a purse that stops at a limit.
By default Alibaba Cloud's Bailian with the open model qwen4-35b-a3b.

    python -m shop.model       # one question to each of the three, to see that the key works
"""
import dataclasses
import json
import os
import threading
import time

from . import DATA, key

CHAT, EMBED, RERANK = "qwen4-35b-a3b", "qwen3.7-text-embedding", "qwen3.7-text-rerank"
PRICES = {CHAT: (.4, 2.4), "qwen4-max": (10, 30), EMBED: (.5, 0), RERANK: (.5, 0)}      # yuan per million tokens in and out, Dec 2026
LIMIT = 50                                                                              # yuan for the whole project


class OverBudget(RuntimeError):
    pass


class Purse:
    """What has been spent, by list prices and without free quotas, kept in a file over all runs."""

    def __init__(self, path=DATA/"cost.json", limit=LIMIT):
        self.path, self.limit, self.lock = path, limit, threading.RLock()

    @property
    def spent(self):
        with self.lock:
            return json.loads(self.path.read_text())["yuan"] if self.path.exists() else 0.

    def ask(self):
        if self.spent >= self.limit:
            raise OverBudget(f"已经花了 {self.spent:.2f} 元，到了 {self.limit} 元的上限")

    def pay(self, model, tokens_in, tokens_out=0):
        a, b = PRICES.get(model, (0, 0))
        yuan = (tokens_in*a+tokens_out*b)/1e6
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(dict(yuan=round(self.spent+yuan, 6))))
        return yuan


@dataclasses.dataclass
class Reply:
    text: str
    calls: list             # [(id, name, arguments as the model wrote them)]
    tokens: tuple = (0, 0)
    yuan: float = 0.
    seconds: float = 0.

    def message(self):
        out = dict(role="assistant", content=self.text or "")
        if self.calls:
            out["tool_calls"] = [dict(id=i, type="function", function=dict(name=n, arguments=a)) for i, n, a in self.calls]
        return out


def gathered(chunks):
    """A reply that comes in pieces, put together. Open models that think first can only be asked this way."""
    text, calls, use = "", {}, None
    for chunk in chunks:
        use = chunk.usage or use
        for choice in chunk.choices:
            text += choice.delta.content or ""
            for piece in choice.delta.tool_calls or []:
                call = calls.setdefault(piece.index, ["", "", ""])
                call[0] = piece.id or call[0]
                call[1] = piece.function.name or call[1]
                call[2] += piece.function.arguments or ""
    return text, [tuple(c) for _, c in sorted(calls.items())], use


class Bailian:
    name = CHAT

    def __init__(self, model=CHAT, thinking=False, purse=None, secret=None, base=None):
        from openai import OpenAI
        saved, workspace = key.read()
        secret = secret or saved
        if not secret:
            raise SystemExit("还没有密钥，先运行：python -m shop.key")
        base = base or os.environ.get("SHOP_MODEL_URL") or (f"https://{workspace}.cn-beijing.maas.aliyuncs.com" if workspace else "https://dashscope.aliyuncs.com")
        self.name, self.thinking, self.purse = model, thinking, purse or Purse()
        self.client = OpenAI(api_key=secret, base_url=f"{base}/compatible-mode/v1", max_retries=6, timeout=120)
        self.ranker = OpenAI(api_key=secret, base_url=f"{base}/compatible-api/v1", max_retries=6, timeout=60)

    def chat(self, messages, tools, seed=0):
        self.purse.ask()
        start = time.perf_counter()
        pieces = dict(stream=True, stream_options=dict(include_usage=True)) if self.thinking else {}
        answer = self.client.chat.completions.create(model=self.name, messages=messages, tools=tools, temperature=0, seed=seed,
                                                     extra_body=dict(enable_thinking=self.thinking), **pieces)
        if pieces:
            text, calls, use = gathered(answer)
        else:
            said, use = answer.choices[0].message, answer.usage
            text, calls = said.content or "", [(c.id, c.function.name, c.function.arguments) for c in said.tool_calls or []]
        tokens = (use.prompt_tokens, use.completion_tokens) if use else (0, 0)
        return Reply(text, calls, tokens, self.purse.pay(self.name, *tokens), time.perf_counter()-start)

    def embed(self, texts):
        out = []
        for k in range(0, len(texts), 10):
            self.purse.ask()
            answer = self.client.embeddings.create(model=EMBED, input=texts[k:k+10], dimensions=1024)
            self.purse.pay(EMBED, answer.usage.total_tokens)
            out += [d.embedding for d in sorted(answer.data, key=lambda d: d.index)]
        return out

    def rerank(self, query, texts, n):
        """[(place in texts, score)], best first."""
        self.purse.ask()
        answer = self.ranker.post("/reranks", body=dict(model=RERANK, query=query, documents=texts, top_n=n), cast_to=object)
        self.purse.pay(RERANK, (answer.get("usage") or {}).get("total_tokens", 0))
        return [(r["index"], r["relevance_score"]) for r in answer["results"]]


def main():
    import openai
    model = Bailian()
    tool = dict(type="function", function=dict(name="add", description="两个数相加", parameters=dict(
        type="object", properties=dict(a=dict(type="number"), b=dict(type="number")), required=["a", "b"])))
    try:
        reply = model.chat([dict(role="user", content="用工具算 17 加 25")], [tool])
        print(f"对话和工具调用：{reply.calls or reply.text}，{reply.tokens[0]}+{reply.tokens[1]} token，{reply.seconds:.1f} 秒")
        print(f"向量：{len(model.embed(['订单'])[0])} 维")
        print(f"重排：{model.rerank('收入怎么算', ['天气很好', '财务月报的收入按签收日期'], 2)}")
    except openai.APIStatusError as error:
        why = {401: "密钥不对，运行 python -m shop.key --again 重新填", 403: "这个密钥没有权限用这个模型，或者账号还没开通", 404: "没有这个模型，或者业务空间 ID 填错了",
               429: "太频繁，或者额度用完了"}.get(error.status_code, "服务出错")
        raise SystemExit(f"没有通过：{why}（{error.status_code} {error.code or ''}）")
    except openai.APIConnectionError:
        raise SystemExit("没有通过：连不上百炼，看看网络；业务空间 ID 填错了也会这样")
    print(f"到现在一共花了 {model.purse.spent:.4f} 元（按标价，不算免费额度）")


if __name__ == "__main__":
    main()
