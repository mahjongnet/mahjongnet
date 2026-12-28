import os
import re
import tempfile

# Set before mahjongnet is imported anywhere.
_tmp = tempfile.mkdtemp(prefix="mahjongnet-test-")
os.environ.update({
    "MAHJONGNET_CONFIG": os.path.join(_tmp, "none.toml"),
    "MAHJONGNET_DB": os.path.join(_tmp, "test.db"),
    "MAHJONGNET_BASE_URL": "http://testserver",
    "MAHJONGNET_SECRET": "test-secret",
    "MAHJONGNET_OPEN_SIGNUPS": "true",                               # test_invites.py is about closed servers
    "MAHJONGNET_OPEN_CLUBS": "true",
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PASSWORD = "red dragon 13"


class Browser(TestClient):
    """Fills in the hidden part of forms."""

    def submit(self, path, **data):
        csrf = re.search(r'name="csrf" value="([^"]+)"', self.get("/").text)[1]
        return self.post(path, data={"csrf": csrf, **data})


@pytest.fixture
def browser():
    from mahjongnet import ratelimit
    from mahjongnet.app import app
    from mahjongnet.db import Base, engine, init_db
    from mahjongnet import models  # noqa: F401
    Base.metadata.drop_all(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("PRAGMA user_version=0")
    init_db()
    for limiter in vars(ratelimit).values():
        if isinstance(limiter, ratelimit.Limiter):
            limiter.clear()
    opened = []

    def open_(name=None):
        b = Browser(app, follow_redirects=False)
        b.__enter__()
        opened.append(b)
        if name:
            assert b.submit("/register", username=name, password=PASSWORD).status_code == 303
        return b
    yield open_
    for b in opened:
        b.__exit__(None, None, None)
