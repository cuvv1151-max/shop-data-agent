import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shop import build, data, docs, faults, search
from shop.lineage import Queries
from shop.tools import Tools


@pytest.fixture(scope="session", autouse=True)
def warehouse():
    """The warehouse, made from the public files if it is not there yet."""
    if not build.DB.exists():
        data.fetch()
        build.build(say=lambda *a: None)


@pytest.fixture
def con():
    with faults.connect() as c:
        yield c


@pytest.fixture(scope="session")
def queries():
    return Queries()


@pytest.fixture(scope="session")
def index():
    """The documents, searched by words alone: no model is needed for that."""
    out = search.Index(docs.read())
    yield out
    out.close()


@pytest.fixture
def tools(con, index, queries):
    return Tools(con, index, {}, queries)
