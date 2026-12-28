"""The access to MaxCompute: the AccessKey of a sub-account, the project and the region. It is kept in the file of the other key, in
your home folder and outside this repository.

    python -m big.key            # a small window asks for it; nothing happens if it is there already
    python -m big.key --again    # replaces it
"""
import json
import re
import sys

from shop import key


def read():
    """dict(id, secret, project, region) or None."""
    return json.loads(key.FILE.read_text(encoding="utf-8")).get("maxcompute") if key.FILE.exists() else None


def problem(id, secret, project, region):
    if not re.fullmatch(r"LTAI\w{8,}", id, re.ASCII):
        return "AccessKey ID 应该以 LTAI 开头"
    if not re.fullmatch(r"\w{20,}", secret, re.ASCII):
        return "AccessKey Secret 是一串 30 位左右的字母和数字"
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,27}", project):
        return "项目名称以小写字母开头，只有小写字母、数字和下划线"
    if not re.fullmatch(r"cn-[a-z0-9-]+", region):
        return "地域写成 cn-beijing 这样"


def main():
    if read() and "--again" not in sys.argv:
        print("MaxCompute 的密钥已经有了。要换的话运行 python -m big.key --again")
        return
    names = ("id", "secret", "project", "region")
    given = key.ask("MaxCompute", [("AccessKey ID", False, ""), ("AccessKey Secret", True, ""), ("项目名称", False, ""), ("地域（北京不用改）", False, "cn-beijing")], problem)
    key.save(maxcompute=dict(zip(names, given)))
    print("MaxCompute 的密钥已保存在这台电脑的用户文件夹里。")


if __name__ == "__main__":
    main()
