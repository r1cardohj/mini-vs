"""Unit tests for mini-VS workspace service."""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src-pywing"))

from workspace import WorkspaceError, WorkspaceService  # noqa: E402


@pytest.fixture
def service(tmp_path: Path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "hello.py").write_text('print("hello world")\n', encoding="utf-8")
    (tmp_path / "README.md").write_text("# Demo\nhello\n", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "junk.js").write_text("hello junk\n", encoding="utf-8")
    svc = WorkspaceService([str(tmp_path)])
    return svc, tmp_path


def test_list_dir_sorts_dirs_first_and_ignores_noise(service):
    svc, _ = service
    entries = svc.list_dir(svc.roots()[0])
    names = [e["name"] for e in entries]
    assert "node_modules" not in names
    assert names[0] == "src"
    assert "README.md" in names


def test_read_write_and_atomic_mtime_guard(service):
    svc, root = service
    target = root / "src" / "hello.py"
    info = svc.read_file(str(target))
    assert 'print("hello world")' in info["content"]
    saved = svc.write_file(str(target), 'print("updated")\n', info["mtime"])
    assert saved["mtime"] >= info["mtime"]
    with pytest.raises(WorkspaceError, match="CONFLICT"):
        svc.write_file(str(target), "stale write\n", info["mtime"] - 10)


def test_paths_outside_workspace_rejected(service, tmp_path):
    svc, _ = service
    outside = tmp_path.parent / "outside-secret.txt"
    outside.write_text("secret", encoding="utf-8")
    try:
        with pytest.raises(PermissionError):
            svc.read_file(str(outside))
        with pytest.raises(PermissionError):
            svc.write_file(str(outside), "overwrite")
        allowed = svc.allow_files([str(outside)])
        assert str(outside.resolve()) in allowed
        assert svc.read_file(str(outside))["content"] == "secret"
    finally:
        outside.unlink(missing_ok=True)


def test_create_rename_delete_and_root_protection(service):
    svc, root = service
    created = svc.create_file(str(root), "notes.txt")
    d = svc.create_dir(str(root), "docs")
    assert Path(created["path"]).is_file()
    assert Path(d["path"]).is_dir()
    renamed = svc.rename_path(created["path"], "notes2.txt")
    assert Path(renamed["path"]).name == "notes2.txt"
    with pytest.raises(WorkspaceError):
        svc.create_file(str(root), "bad/name.txt")
    with pytest.raises(PermissionError, match="root"):
        svc.delete_path(str(root))
    svc.delete_path(renamed["path"])
    assert not Path(renamed["path"]).exists()


def test_save_as_new_file_outside_workspace_uses_exact_allowlist(service, tmp_path, tmp_path_factory):
    svc, root = service
    outside_dir = tmp_path_factory.mktemp("outside-workspace")
    assert root not in outside_dir.parents
    target = outside_dir / "saved-as.py"
    sibling = outside_dir / "sibling.txt"
    sibling.write_text("private sibling", encoding="utf-8")

    with pytest.raises(PermissionError):
        svc.write_file(str(target), "print('before allow')\n")

    allowed = svc.allow_files([str(target)])
    assert allowed == [str(target.resolve())]
    saved = svc.write_file(str(target), "print('saved')\n")
    assert Path(saved["path"]).is_file()
    assert svc.read_file(str(target))["content"] == "print('saved')\n"

    with pytest.raises(PermissionError):
        svc.read_file(str(sibling))
    with pytest.raises(PermissionError):
        svc.write_file(str(sibling), "overwrite")

    svc.delete_path(str(target))
    assert not target.exists()
    assert sibling.read_text(encoding="utf-8") == "private sibling"
    assert root.is_dir()


def test_delegates_io_to_pywing_fs_plugin(service, monkeypatch):
    from pywing.plugins.fs import FsPlugin

    calls = {"read": 0, "write": 0, "list": 0, "mkdir": 0, "delete": 0}
    orig_read = FsPlugin.read_text
    orig_write = FsPlugin.write_text
    orig_list = FsPlugin.read_dir
    orig_mkdir = FsPlugin.mkdir
    orig_delete = FsPlugin.delete

    def read_spy(self, *args, **kwargs):
        calls["read"] += 1
        return orig_read(self, *args, **kwargs)

    def write_spy(self, *args, **kwargs):
        calls["write"] += 1
        return orig_write(self, *args, **kwargs)

    def list_spy(self, *args, **kwargs):
        calls["list"] += 1
        return orig_list(self, *args, **kwargs)

    def mkdir_spy(self, *args, **kwargs):
        calls["mkdir"] += 1
        return orig_mkdir(self, *args, **kwargs)

    def delete_spy(self, *args, **kwargs):
        calls["delete"] += 1
        return orig_delete(self, *args, **kwargs)

    monkeypatch.setattr(FsPlugin, "read_text", read_spy)
    monkeypatch.setattr(FsPlugin, "write_text", write_spy)
    monkeypatch.setattr(FsPlugin, "read_dir", list_spy)
    monkeypatch.setattr(FsPlugin, "mkdir", mkdir_spy)
    monkeypatch.setattr(FsPlugin, "delete", delete_spy)

    svc, root = service
    assert svc.list_dir(str(root))
    created = svc.create_file(str(root), "delegated.py")
    svc.write_file(created["path"], "value = 1\n")
    svc.read_file(created["path"])
    d = svc.create_dir(str(root), "delegated-dir")
    svc.delete_path(d["path"])
    svc.delete_path(created["path"])

    assert calls == {"read": 1, "write": 2, "list": 1, "mkdir": 1, "delete": 2}


def test_search_ignores_node_modules(service):
    svc, root = service
    result = svc.search_files(str(root), "hello")
    paths = {r["path"] for r in result["results"]}
    assert str(root / "src" / "hello.py") in paths
    assert str(root / "README.md") in paths
    assert all("node_modules" not in p for p in paths)
    hits = [r for r in result["results"] if r["path"].endswith("README.md")]
    assert hits[0]["line"] == 2


def test_run_python_streams_output_and_exit(service):
    svc, root = service
    script = root / "task.py"
    script.write_text('import sys\nprint("out-line")\nprint("err-line", file=sys.stderr)\n', encoding="utf-8")
    received: list[tuple[str, object]] = []
    done = threading.Event()

    def emit_fn(event, payload):
        received.append((event, payload))
        if event == "mini-run-exit":
            done.set()

    svc.run_python(str(script), emit_fn)
    assert done.wait(timeout=15)
    outputs = "".join(p["text"] for e, p in received if e == "mini-run-output" and isinstance(p, dict))
    assert "out-line" in outputs and "err-line" in outputs
    exits = [p["code"] for e, p in received if e == "mini-run-exit"]
    assert exits == [0]
