"""Tests for mini-VS typed IPC commands and typed events."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src-pywing"))

import main  # noqa: E402
from pywing.commands import CommandRegistry  # noqa: E402
from pywing.events import EMITTER  # noqa: E402
from pywing.ipc import IpcRouter  # noqa: E402
from pywing.typed_events import get_typed_events  # noqa: E402


def test_file_content_and_write_result_models_match_service_shapes():
    fc = main.FileContent.model_validate(
        {"path": "/tmp/a.py", "name": "a.py", "content": "x", "size": 1, "mtime": 123.0}
    )
    assert fc.content == "x"
    wr = main.WriteResult.model_validate({"path": "/tmp/a.py", "size": 1, "mtime": 124.5})
    assert wr.size == 1


def test_typed_read_and_write_commands_over_router(tmp_path: Path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    f = workspace / "demo.py"
    f.write_bytes(b"print('hi')\n")
    main.SERVICE.add_root(str(workspace))

    registry = CommandRegistry()
    registry.register("read_file", main.read_file)
    registry.register("write_file", main.write_file)
    router = IpcRouter(registry)

    ok = router.handle_message({"id": 1, "cmd": "read_file", "args": {"path": str(f)}})
    assert ok["ok"] is True
    assert ok["result"]["content"] == "print('hi')\n"
    assert set(ok["result"]) == {"path", "name", "content", "size", "mtime"}

    # Wrong parameter type fails before WorkspaceService is touched.
    bad = router.handle_message({"id": 2, "cmd": "read_file", "args": {"path": 123}})
    assert bad["ok"] is False
    assert bad.get("code") == "validation_error"
    assert bad["details"]["issues"][0]["path"][0] == "path"

    write_ok = router.handle_message(
        {
            "id": 3,
            "cmd": "write_file",
            "args": {"path": str(f), "content": "print('bye')\n", "force": True},
        }
    )
    assert write_ok["ok"] is True
    assert set(write_ok["result"]) == {"path", "size", "mtime"}
    assert f.read_text(encoding="utf-8") == "print('bye')\n"


def test_typed_events_declared_and_emit_validated_payload():
    events = get_typed_events()
    assert events["mini-menu"].payload_type is main.MenuActionPayload
    assert events["mini-fs-changed"].payload_type is main.FsChangedPayload
    assert isinstance(main.MenuActionEvent.payload_type, type) and issubclass(
        main.MenuActionEvent.payload_type, BaseModel
    )

    captured = []
    EMITTER.set_transport(lambda target, msg: captured.append((target, msg)))
    try:
        main.MenuActionEvent.emit({"action": "save"})
        main.FsChangedEvent.emit({"root": str(Path.cwd())})
    finally:
        EMITTER.set_transport(None)
    assert captured[0][0] is None
    assert captured[0][1] == {"event": "mini-menu", "payload": {"action": "save"}}
    assert captured[1][1]["event"] == "mini-fs-changed"
    assert "root" in captured[1][1]["payload"]
