import httpx
import pytest
from fastapi import FastAPI

from app.entrypoints import dashboard


def client(build):
    app = FastAPI()
    dashboard.mount(app, build)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


@pytest.fixture
def build(tmp_path):
    (tmp_path / "_app/immutable").mkdir(parents=True)
    (tmp_path / "index.html").write_text("<p>shell</p>")
    (tmp_path / "_app/immutable/a.js").write_text("1")
    return tmp_path


@pytest.mark.parametrize("path", ["/admin/", "/admin/unggah", "/admin/data/5b0c"])
async def test_every_route_gets_the_shell(build, path):
    r = await client(build).get(path)
    assert r.status_code == 200 and "shell" in r.text
    assert r.headers["cache-control"] == "no-cache" and r.headers["x-frame-options"] == "DENY"


async def test_assets_are_cached_and_missing_ones_are_404(build):
    c = client(build)
    assert "immutable" in (await c.get("/admin/_app/immutable/a.js")).headers["cache-control"]
    for path in ("_app/immutable/old.js", "tidak-ada.png"):
        assert (await c.get(f"/admin/{path}")).status_code == 404
    assert (await c.get("/admin/..%2f..%2fetc/passwd")).text in ("<p>shell</p>", "Not Found", '{"detail":"Not Found"}')


async def test_api_starts_without_a_build(tmp_path):
    r = await client(tmp_path / "belum-ada").get("/admin/")
    assert r.status_code == 503 and "README" in r.text
