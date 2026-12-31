"""A long run on MaxCompute, step by step. What goes wrong is written down with its reason, and the rest goes on; only when the connection stays away the
whole run stops. Started again, it goes on where it stopped."""
import json
import traceback
from pathlib import Path

from .cloud import OverLimit, broken


def write(path, what):
    """A JSON file, whole or not at all, even when the window is closed half way."""
    new = path.with_suffix(".new")
    new.write_text(json.dumps(what, ensure_ascii=False, indent=1)+"\n", encoding="utf-8", newline="\n")
    new.replace(path)


class Steps:
    def __init__(self, cloud, path, say=print):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.cloud, self.path, self.say = cloud, path, say
        self.out = json.loads(path.read_text(encoding="utf-8")) if path.exists() else dict(steps={})
        self.out["errors"] = {}

    def save(self):
        write(self.path, self.out)

    def __call__(self, name, work, keep=True):
        """What a step returns, or None if it failed. With keep, the result goes into the file, and a step that is there is not done again."""
        if keep and name in self.out["steps"]:
            return self.out["steps"][name]
        try:
            result = work()
            if keep:
                self.out["steps"][name] = result
            return result
        except OverLimit:
            raise
        except Exception as error:
            if broken(error):
                raise SystemExit("\n网络一直连不上，先停在这里。等网络好了，把同一块命令再贴一次，会从停下的地方接着跑")
            ours = [f for f in traceback.extract_tb(error.__traceback__) if Path(f.filename).parent.name in ("big", "shop")]
            self.out["errors"][name] = self.cloud.explain(error)+(f"（{Path(ours[-1].filename).name} 第 {ours[-1].lineno} 行）" if ours else "")
            self.say(f"  {name}：没跑成，{self.out['errors'][name][:200]}", flush=True)
        finally:
            self.out["billed"] = self.cloud.billed
            self.save()
