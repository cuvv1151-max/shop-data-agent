"""Where the key for the model lives: a file in your home folder, outside this repository, or two environment variables.

    python -m shop.key            # a small window asks for it; nothing happens if a key is there already
    python -m shop.key --again    # replaces the key
"""
import getpass
import json
import os
import re
import sys
from pathlib import Path

FILE = Path.home()/".shop-data-agent.json"


def read():
    """(key, workspace) or (None, None)."""
    saved = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    return os.environ.get("DASHSCOPE_API_KEY") or saved.get("key"), os.environ.get("DASHSCOPE_WORKSPACE") or saved.get("workspace")


def problem(key, workspace):
    """What is wrong with the input, or None."""
    if not re.fullmatch(r"sk-[\w.-]{8,}", key, re.ASCII):
        return "密钥应该以 sk- 开头，中间没有空格"
    if workspace and not re.fullmatch(r"[\w-]+", workspace, re.ASCII):
        return "业务空间 ID 只有字母、数字和短横线"


def save(**given):
    """Adds to what the file has already."""
    saved = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    FILE.write_text(json.dumps(saved | given), encoding="utf-8")
    try:
        FILE.chmod(0o600)
    except OSError:
        pass


def window(title, labels, problem):
    """Asks in a window of its own, so that lines pasted into the console after this command cannot end up in the key.
    labels: (text, whether to hide what is typed, what stands there at first); problem(*values) says what is wrong, or None."""
    import tkinter as tk
    root, given = tk.Tk(), []
    root.title(title)
    root.attributes("-topmost", True)
    frame = tk.Frame(root, padx=24, pady=20)
    frame.pack()
    fields = []
    for row, (label, hidden, first) in enumerate(labels):
        tk.Label(frame, text=label).grid(row=row, column=0, sticky="e", padx=(0, 12), pady=6)
        fields.append(tk.Entry(frame, width=52, show="●" if hidden else ""))
        fields[-1].insert(0, first)
        fields[-1].grid(row=row, column=1, pady=6)
    say = tk.Label(frame, text="用 Ctrl+V 粘贴。只存在这台电脑的用户文件夹里，不进仓库。")
    say.grid(row=len(labels), column=0, columnspan=2, pady=(10, 14))

    def done(event=None):
        values = tuple(f.get().strip() for f in fields)
        say.config(text="正在检查……", fg="#000000")
        root.update()
        if wrong := problem(*values):
            say.config(text=wrong, fg="#b3261e")
        else:
            given[:] = values
            root.destroy()
    tk.Button(frame, text="保存", width=12, command=done).grid(row=len(labels)+1, column=0, columnspan=2)
    root.bind("<Return>", done)
    fields[0].focus_force()
    root.mainloop()
    return tuple(given) or None


def console(title, labels, problem):
    """The same in the console, for a computer without windows."""
    print(f"{title}：粘贴时屏幕上不会显示密钥，粘贴后直接回车。")
    values = tuple((getpass.getpass if hidden else input)(f"{label}{f'，直接回车就用 {first}' if first else ''}：").strip() or first for label, hidden, first in labels)
    if wrong := problem(*values):
        raise SystemExit(f"{wrong}。什么都没有保存。")
    return values


def ask(title, labels, problem):
    try:
        given = window(title, labels, problem)
    except Exception:                       # no tkinter, or no screen
        given = console(title, labels, problem)
    if not given:
        raise SystemExit("窗口关掉了，没有保存。再运行一次这条命令。")
    return given


def main():
    if read()[0] and "--again" not in sys.argv:
        print("已经有密钥了。要换的话运行 python -m shop.key --again")
        return
    key, workspace = ask("百炼密钥", [("API Key", True, ""), ("业务空间 ID（没有就空着）", False, "")], problem)
    save(key=key, workspace=workspace)
    print("密钥已保存在这台电脑的用户文件夹里。")


if __name__ == "__main__":
    main()
