"""The access to MaxCompute: the AccessKey of a sub-account and the project. It is kept in the file of the other key, in your home folder and
outside this repository. The region of the project is found by asking all regions that have the public tables.

    python -m big.key            # a small window asks for it; if it is there already, only the connection is tried
    python -m big.key --again    # asks again
"""
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import textwrap
from urllib.parse import urlsplit

from shop import key

HOST, WINDOWS = "aliyun.com", os.name == "nt"
REGIONS = {"cn-beijing": "华北2（北京）", "cn-hangzhou": "华东1（杭州）", "cn-shanghai": "华东2（上海）", "cn-shenzhen": "华南1（深圳）",
           "cn-zhangjiakou": "华北3（张家口）", "cn-wulanchabu": "华北6（乌兰察布）", "cn-chengdu": "西南1（成都）"}


def read():
    """dict(id, secret, project, region, direct) or None."""
    return json.loads(key.FILE.read_text(encoding="utf-8")).get("maxcompute") if key.FILE.exists() else None


def problem(id, secret, project):
    """What is wrong with the look of the input, or None."""
    if not re.fullmatch(r"LTAI\w{8,}", id, re.ASCII):
        return "AccessKey ID 应该以 LTAI 开头"
    if not re.fullmatch(r"\w{20,}", secret, re.ASCII):
        return "AccessKey Secret 是一串 30 位左右的字母和数字"
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{2,27}", project):
        return "项目名称以字母开头，只有字母、数字和下划线"


def connect(id, secret, project, region, direct=False):
    from odps import ODPS
    for name in ("no_proxy", "NO_PROXY") if direct else ():     # one and the same on Windows
        if HOST not in os.environ.get(name, ""):
            os.environ[name] = ",".join(filter(None, [os.environ.get(name), HOST]))
    return ODPS(id, secret, project, endpoint=address(region))


def address(region):
    return f"https://service.{region}.maxcompute.{HOST}/api"


def reach(region, direct):
    """None when the service answers anything at all, or what stands in the way. No key is sent."""
    import requests
    with requests.Session() as session:
        session.trust_env = not direct                          # False: neither the proxy of Windows nor the one in the environment
        try:
            session.get(address(region), timeout=(10, 15))
        except requests.RequestException as error:
            return f"{type(error).__name__}: {str(error).split('Caused by ')[-1]}"[:300]


def proxy():
    """The proxy that this computer names for the service, without a password that may stand in it."""
    from requests.utils import get_environ_proxies
    return re.sub(r"//.*@", "//", get_environ_proxies(address("cn-beijing")).get("https", "")) or "没有设置"


def taken_over():
    """What shows that a proxy program catches all connections of this computer, also those that pass by the proxy; or an empty text."""
    try:
        found = {a[4][0] for a in socket.getaddrinfo(urlsplit(address("cn-beijing")).hostname, 443, socket.AF_INET)}
    except OSError:
        found = set()
    if any(ipaddress.ip_address(a) in ipaddress.ip_network("198.18.0.0/15") for a in found):       # what such programs give out as addresses
        return "阿里云的域名被解析成了代理软件的假地址"
    if WINDOWS:
        listed = subprocess.run("ipconfig", capture_output=True).stdout.decode("ascii", "replace")
        if card := re.search(r"Mihomo|Clash|\bMeta\b|sing-box|v2ray|WireGuard", listed, re.I):
            return f"电脑上开着代理软件的虚拟网卡（{card[0]}）"
    return ""


def route(reach=reach, rounds=3):
    """(whether to pass by the proxy of this computer, "") or (None, what was tried). A proxy for other countries often stands in the way."""
    seen = {}
    for n in range(rounds):
        for direct in (True, False):
            for region in ("cn-beijing", "cn-hangzhou"):
                if not (wrong := reach(region, direct)):
                    return direct, ""
                seen[direct] = wrong
        print(f"  第 {n+1} 次没连上"+("，再试" if n+1 < rounds else ""), flush=True)
    sign = taken_over()
    advice = (f"{sign}，说明它的虚拟网卡模式（TUN）开着，所有流量都被它接管了。在代理软件里关掉虚拟网卡模式，代理模式选“规则”，再运行一次。" if sign else
              "完全退出代理软件，再运行一次。")
    return None, f"连不上阿里云，两条路各试了 {rounds} 次。\n  不走代理：{seen[True]}\n  走系统代理（{proxy()}）：{seen[False]}\n{advice}\n还不行就把这几行发给 Claude，里面没有密钥。"


def locate(id, secret, project, open=connect):
    """(the region of the project, "") or ("", what to change)."""
    others, strange = [], []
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
            for hidden in (secret, id, project):
                text = text.replace(hidden, "***")
            strange.append(f"{name}：{text[:240]}")
            continue
        try:                                                    # to help with a mistyped name; not every account may ask this
            others += [p.name for p in odps.list_projects(max_items=20)]
        except Exception:
            pass
    if len(strange) == len(REGIONS):
        return "", f"连上了阿里云，但每个地域都报错。{strange[0]}"
    return "", f"七个地域都没有叫 {project} 的项目。"+(f"这个账号能看到的项目：{'、'.join(sorted(set(others))[:6])}" if others else
                                             "去 MaxCompute 控制台的 项目管理 里看“项目名称”这一列，左上角的地域要选对")


def main(open=connect, reach=reach):
    direct, wrong = route(reach)
    if direct is None:
        raise SystemExit(wrong)
    if open is connect:
        from odps import options
        options.connect_timeout, options.retry_times = 10, 1    # seven regions are asked, so none of them for long
    try_all = lambda id, secret, project: locate(id, secret, project, lambda *where: open(*where, direct))
    given = read()
    if given and "--again" not in sys.argv:
        region, wrong = try_all(given["id"], given["secret"], given["project"])
        if region:
            key.save(maxcompute=dict(given, region=region, direct=direct))
            print(f"连上了：项目 {given['project']}，在{REGIONS[region]}{'，不走代理' if direct else ''}")
            return
        print(f"现在存的连不上：{wrong}", flush=True)
    given, found = given or dict(id="", secret="", project=""), {}

    def check(id, secret, project):
        if wrong := problem(id, secret, project):
            return wrong
        found["region"], wrong = try_all(id, secret, project)
        return "\n".join(textwrap.wrap(wrong, 56))              # it stands in the window
    id, secret, project = key.ask("MaxCompute", [("AccessKey ID", False, given["id"]), ("AccessKey Secret", True, given["secret"]),
                                                 ("项目名称", False, given["project"])], check)
    key.save(maxcompute=dict(id=id, secret=secret, project=project, region=found["region"], direct=direct))
    print(f"连上了：项目 {project}，在{REGIONS[found['region']]}。密钥只存在这台电脑的用户文件夹里")


if __name__ == "__main__":
    main()
