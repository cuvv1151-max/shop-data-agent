"""The access to MaxCompute: the AccessKey of a sub-account and the project. It is kept in the file of the other key, in your home folder and
outside this repository. The region of the project is found by asking all regions that have the public tables.

    python -m big.key            # a small window asks for it; if it is there already, only the connection is tried
    python -m big.key --again    # asks again
"""
import json
import re
import sys

from shop import key

REGIONS = {"cn-beijing": "华北2（北京）", "cn-hangzhou": "华东1（杭州）", "cn-shanghai": "华东2（上海）", "cn-shenzhen": "华南1（深圳）",
           "cn-zhangjiakou": "华北3（张家口）", "cn-wulanchabu": "华北6（乌兰察布）", "cn-chengdu": "西南1（成都）"}


def read():
    """dict(id, secret, project, region) or None."""
    return json.loads(key.FILE.read_text(encoding="utf-8")).get("maxcompute") if key.FILE.exists() else None


def problem(id, secret, project):
    """What is wrong with the look of the input, or None."""
    if not re.fullmatch(r"LTAI\w{8,}", id, re.ASCII):
        return "AccessKey ID 应该以 LTAI 开头"
    if not re.fullmatch(r"\w{20,}", secret, re.ASCII):
        return "AccessKey Secret 是一串 30 位左右的字母和数字"
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{2,27}", project):
        return "项目名称以字母开头，只有字母、数字和下划线"


def connect(id, secret, project, region):
    from odps import ODPS
    return ODPS(id, secret, project, endpoint=f"https://service.{region}.maxcompute.aliyun.com/api")


def locate(id, secret, project, open=connect):
    """(the region of the project, "") or ("", what to change)."""
    others, silent = [], []
    for region, name in REGIONS.items():
        try:
            odps = open(id, secret, project, region)
            if odps.exist_project(project):
                return region, ""
        except Exception as error:
            text = f"{type(error).__name__} {error}"
            if "ODPS-04100" in text or "AccessKeyId" in text:
                return "", "AccessKey 不对，或者被停用了。检查 ID 和 Secret 是不是 shopdata 这个子账号的，有没有复制全"
            if "ODPS-0420095" in text or "NoPermission" in text or "Authorization" in text:
                return "", f"项目在{name}，但这个子账号还不是它的成员。在 项目管理 → 角色权限 里加进 super_administrator，等一分钟再点保存"
            silent.append(name)
            continue
        try:                                                    # to help with a mistyped name; not every account may ask this
            others += [p.name for p in odps.list_projects(max_items=20)]
        except Exception:
            pass
    if len(silent) == len(REGIONS):
        return "", "连不上阿里云，检查一下网络"
    return "", f"七个地域都没有叫 {project} 的项目。"+(f"这个账号能看到的项目：{'、'.join(sorted(set(others))[:6])}" if others else
                                             "去 MaxCompute 控制台的 项目管理 里看“项目名称”这一列，左上角的地域要选对")


def main(open=connect):
    given = read()
    if given and "--again" not in sys.argv:
        region, wrong = locate(given["id"], given["secret"], given["project"], open)
        if region:
            key.save(maxcompute=dict(given, region=region))
            print(f"连上了：项目 {given['project']}，在{REGIONS[region]}")
            return
        print(f"现在存的连不上：{wrong}")
    given, found = given or dict(id="", secret="", project=""), {}

    def check(id, secret, project):
        if wrong := problem(id, secret, project):
            return wrong
        found["region"], wrong = locate(id, secret, project, open)
        return wrong
    id, secret, project = key.ask("MaxCompute", [("AccessKey ID", False, given["id"]), ("AccessKey Secret", True, given["secret"]),
                                                 ("项目名称", False, given["project"])], check)
    key.save(maxcompute=dict(id=id, secret=secret, project=project, region=found["region"]))
    print(f"连上了：项目 {project}，在{REGIONS[found['region']]}。密钥只存在这台电脑的用户文件夹里")


if __name__ == "__main__":
    main()
