import io
import os

import pytest
from PIL import Image

from panixfiler import fsops
from panixfiler.app import create_app


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "root"
    (root / "sub").mkdir(parents=True)
    (root / "a.txt").write_bytes(b"\r\nhello\r\n")
    (root / "page.html").write_text("<script>alert(1)</script>")
    Image.new("RGB", (200, 100)).save(root / "1.png")
    Image.new("RGB", (10, 10)).save(root / "2.png")
    (tmp_path / "secret.txt").write_text("secret")
    return root


@pytest.fixture
def client(root, tmp_path):
    confirm_list = tmp_path / "confirm.txt"
    confirm_list.write_text("A\n*.raw\n", encoding="utf-8")
    app = create_app(root, confirm_list=confirm_list, cache_dir=tmp_path / "cache")
    client = app.test_client()
    client.environ_base["HTTP_X_CSRF_TOKEN"] = app.config["CSRF_TOKEN"]
    return client


def upload(client, path, data, mode="", dir=""):
    form = {"dir": dir, "path": path, "mode": mode, "file": (io.BytesIO(data), "x")}
    return client.post("/api/upload", data=form)


def test_pages(client):
    for url in ["/l/", "/l/sub", "/v/a.txt", "/v/1.png", "/thumb/1.png", "/raw/1.png"]:
        assert client.get(url).status_code == 200, url
    assert "/v/2.png" in client.get("/v/1.png").text
    assert client.get("/l/a.txt").status_code == 302


@pytest.mark.parametrize(
    "url", ["/raw/../secret.txt", "/raw/%2e%2e/secret.txt", "/v/sub/../../secret.txt"]
)
def test_traversal_is_blocked(client, url):
    assert client.get(url).status_code == 404


def test_symlink_outside_root_is_blocked(client, root, tmp_path):
    try:
        os.symlink(tmp_path / "secret.txt", root / "link.txt")
    except OSError:
        pytest.skip("Symlinks are not permitted on this machine")
    assert client.get("/raw/link.txt").status_code == 404


def test_html_is_not_rendered(client):
    response = client.get("/raw/page.html")
    assert response.headers["Content-Disposition"].startswith("attachment")
    assert response.headers["Content-Security-Policy"] == "sandbox"


def test_csrf_and_host(client):
    bad = client.post(
        "/api/delete", json={"items": ["a.txt"]}, headers={"X-CSRF-Token": "x"}
    )
    assert bad.status_code == 403
    assert client.get("/l/", headers={"Host": "evil.example"}).status_code == 400
    assert client.get("/l/", headers={"Host": "192.168.0.2:8000"}).status_code == 200


def test_save_keeps_newline_and_detects_conflict(client, root):
    mtime = str((root / "a.txt").stat().st_mtime_ns)
    data = {
        "path": "a.txt",
        "encoding": "utf-8",
        "newline": "crlf",
        "text": "\nbye\n",
        "mtime": mtime,
    }
    assert client.post("/api/save", json=data).status_code == 200
    assert (root / "a.txt").read_bytes() == b"\r\nbye\r\n"
    assert client.post("/api/save", json=data | {"mtime": "0"}).status_code == 409
    assert (
        client.post("/api/save", json=data | {"mtime": "0", "force": True}).status_code
        == 200
    )


def test_cp932_is_detected(root):
    (root / "s.txt").write_bytes("日本語".encode("cp932"))
    assert fsops.read_text(root / "s.txt") == ("日本語", "cp932", "\n")


def test_upload_check(client):
    files = [
        {"path": "a.txt", "size": 9},
        {"path": "d/A/x", "size": 1},
        {"path": "p.raw", "size": 1},
    ]
    result = client.post("/api/upload/check", json={"dir": "", "files": files}).json
    assert result["conflicts"] == [{"path": "a.txt", "same_size": True}]
    assert [c["name"] for c in result["confirm"]] == ["A", "p.raw"]


def test_upload_modes(client, root):
    assert upload(client, "new/deep/f.bin", b"123").json["status"] == "saved"
    assert (root / "new/deep/f.bin").read_bytes() == b"123"
    assert upload(client, "new/deep/f.bin", b"4").status_code == 400
    assert upload(client, "new/deep/f.bin", b"4", "skip").json["status"] == "skipped"
    assert upload(client, "new/deep/f.bin", b"456", "size").json["status"] == "skipped"
    assert upload(client, "new/deep/f.bin", b"45", "size").json["status"] == "saved"
    assert upload(client, "new/deep/f.bin", b"6", "overwrite").json["status"] == "saved"
    assert upload(client, "../out", b"1").status_code == 400
    assert not list(root.rglob(f"{fsops.TEMP_PREFIX}*"))


def test_move_copy_rename(client, root):
    def post(url, **data):
        return client.post(url, json=data)

    assert post("/api/copy", items=["a.txt"], dest="sub").json["results"][0]["ok"]
    assert not post("/api/move", items=["a.txt"], dest="sub").json["results"][0]["ok"]
    assert not post("/api/move", items=["sub"], dest="sub").json["results"][0]["ok"]
    assert not post("/api/move", items=[""], dest="sub").json["results"][0]["ok"]
    assert post("/api/rename", path="a.txt", name="b.txt").status_code == 200
    assert post("/api/rename", path="b.txt", name="../c").status_code == 400
    assert post("/api/rename", path="b.txt", name="page.html").status_code == 400
    assert post("/api/move", items=["b.txt"], dest="sub").json["results"][0]["ok"]
    assert (root / "sub/b.txt").exists()
    assert client.get("/api/dirs?path=").json == {"dirs": ["sub"]}


def test_delete_uses_trash(client, root, monkeypatch):
    trashed = []
    monkeypatch.setattr(fsops, "send2trash", trashed.append)
    result = client.post("/api/delete", json={"items": ["a.txt", "", "none"]}).json[
        "results"
    ]
    assert [r["ok"] for r in result] == [True, False, False]
    assert trashed == [root.resolve() / "a.txt"]
