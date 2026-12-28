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


def save(key, workspace):
    FILE.write_text(json.dumps(dict(key=key, workspace=workspace)), encoding="utf-8")
    try:
        FILE.chmod(0o600)
    except OSError:
        pass


def window():
    """Asks in a window of its own, so that lines pasted into the console after this command cannot end up in the key."""
    import tkinter as tk
    root, given = tk.Tk(), []
    root.title("百炼密钥")
    root.attributes("-topmost", True)
    frame = tk.Frame(root, padx=24, pady=20)
    frame.pack()
    fields = []
    for row, (label, hidden) in enumerate([("API Key", "●"), ("业务空间 ID（没有就空着）", "")]):
        tk.Label(frame, text=label).grid(row=row, column=0, sticky="e", padx=(0, 12), pady=6)
        fields.append(tk.Entry(frame, width=52, show=hidden))
        fields[-1].grid(row=row, column=1, pady=6)
    say = tk.Label(frame, text="用 Ctrl+V 粘贴。只存在这台电脑的用户文件夹里，不进仓库。")
    say.grid(row=2, column=0, columnspan=2, pady=(10, 14))

    def done(event=None):
        key, workspace = (f.get().strip() for f in fields)
        if wrong := problem(key, workspace):
            say.config(text=wrong, fg="#b3261e")
        else:
            given[:] = key, workspace
            root.destroy()
    tk.Button(frame, text="保存", width=12, command=done).grid(row=3, column=0, columnspan=2)
    root.bind("<Return>", done)
    fields[0].focus_force()
    root.mainloop()
    return tuple(given) or None


def console():
    """The same in the console, for a computer without windows."""
    print("粘贴时屏幕上不会显示，粘贴后直接回车。")
    key = getpass.getpass("百炼 API Key：").strip()
    workspace = input("业务空间 ID（没有就直接回车）：").strip()
    if wrong := problem(key, workspace):
        raise SystemExit(f"{wrong}。什么都没有保存。")
    return key, workspace


def main():
    if read()[0] and "--again" not in sys.argv:
        print("已经有密钥了。要换的话运行 python -m shop.key --again")
        return
    try:
        given = window()
    except Exception:                       # no tkinter, or no screen
        given = console()
    if not given:
        raise SystemExit("窗口关掉了，没有保存。再运行一次这条命令。")
    save(*given)
    print("密钥已保存在这台电脑的用户文件夹里。")


if __name__ == "__main__":
    main()
