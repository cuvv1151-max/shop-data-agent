"""The nine source tables: real orders of the Brazilian marketplace Olist, 2016 to 2018, published by Olist under the
MIT licence at github.com/olist/work-at-olist-data. Fetched at one commit, checked file by file, never put into this repository.

    python -m shop.data          # about 45 MB to data/source, once
"""
import hashlib
import io
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from . import DATA

REPO, COMMIT = "olist/work-at-olist-data", "d9e49802f3e92d09ee94ab9ccc5e457f207a8959"
SOURCE = DATA/"source"
FILES = {   # table: (file, SHA-256)
    "ods_customers": ("olist_customers_dataset.csv", "c26c17f59f3027a6a0dbeb8f1fa373c38f3323ecc84f225a8f4820e5bb288df8"),
    "ods_geolocation": ("olist_geolocation_dataset.csv", "b514f6fc991b9566aeba02aa5d67e2c3630f034b60a0e05aa0d082a3b66d88d6"),
    "ods_order_items": ("olist_order_items_dataset.csv", "4f6abdbbc94036d0df4a76fa0520c072e31a40119d70f7f370fba1e2285d2bcb"),
    "ods_order_payments": ("olist_order_payments_dataset.csv", "61674868ed7b872aac3dcd95bf774448a88f6426b183f21be55f75af021ffdec"),
    "ods_order_reviews": ("olist_order_reviews_dataset.csv", "012b61c7593e34f51fa614efdf802b9c7056ce6aae5307ddb93236e7cfc797d7"),
    "ods_orders": ("olist_orders_dataset.csv", "8df58ef3d2d7e9944010f7beecd9b75367f5588ec6e3c91cec19ae3345ef9ecf"),
    "ods_products": ("olist_products_dataset.csv", "3e6569628a17fbc75fd206ee357b59e20364b9afa90f5b6cd5b4d624c58aa9cc"),
    "ods_sellers": ("olist_sellers_dataset.csv", "31eb9bd50d684526a78f2389413ce61841e97692de7b828fe7d956b534586312"),
    "ods_category_names": ("product_category_name_translation.csv", "a81f0d1f27b27e7293f761bc79e3ce8f348ee39c4b3ed3e49bde38f478586278"),
}


def wrong(folder=SOURCE):
    """The files that are missing or are not the published ones."""
    bad = []
    for name, sha in FILES.values():
        path = Path(folder)/name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            bad.append(name)
    return bad


def by_zip(folder):
    url = f"https://codeload.github.com/{REPO}/zip/{COMMIT}"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "shop-data-agent"}), timeout=60) as answer:
        archive = zipfile.ZipFile(io.BytesIO(answer.read()))
    for name, _ in FILES.values():
        member = next(m for m in archive.namelist() if m.endswith("/datasets/"+name))
        (folder/name).write_bytes(archive.read(member))


def by_git(folder):
    with tempfile.TemporaryDirectory() as temp:
        run = lambda *a: subprocess.run(["git", "-c", "core.autocrlf=false", *a], check=True, cwd=temp, capture_output=True)
        run("init", "-q", "copy")
        run("-C", "copy", "fetch", "-q", "--depth", "1", f"https://github.com/{REPO}", COMMIT)
        run("-C", "copy", "checkout", "-q", "FETCH_HEAD", "--", "datasets")
        for name, _ in FILES.values():
            (folder/name).write_bytes((Path(temp)/"copy"/"datasets"/name).read_bytes())


def fetch(folder=SOURCE):
    folder = Path(folder)
    if not wrong(folder):
        return folder
    folder.mkdir(parents=True, exist_ok=True)
    print("下载 Olist 的公开订单数据，约 45 MB ……", flush=True)
    for way in (by_zip, by_git):
        try:
            way(folder)
        except Exception as error:      # the next way may still work
            print(f"  {way.__name__} 没成功：{type(error).__name__}", flush=True)
        if not wrong(folder):
            print("  下载完成，9 个文件都和官方的一致", flush=True)
            return folder
    raise SystemExit(f"下载没有成功，缺少或不对的文件：{wrong(folder)}。检查网络后重新运行。")


if __name__ == "__main__":
    fetch(*sys.argv[1:2])
