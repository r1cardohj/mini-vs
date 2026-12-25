"""mini-VS backend entry (src-pywing)."""

from __future__ import annotations

import os
import platform
import sys
import threading
from pathlib import Path
from typing import Any, Literal, TypedDict

from pydantic import BaseModel

from pywing import App, Menu, MenuItem, __version__ as pywing_version, command, emit, typed_event
from pywing.project import resolve_app_root

from workspace import WorkspaceService

HERE = Path(__file__).resolve()
ROOT = resolve_app_root(HERE)

SERVICE = WorkspaceService()


class FileContent(BaseModel):
    path: str
    name: str
    content: str
    size: int
    mtime: float


class WriteResult(BaseModel):
    path: str
    size: int
    mtime: float


class MenuActionPayload(BaseModel):
    action: str


class FsChangedPayload(BaseModel):
    root: str


class DirEntry(TypedDict):
    name: str
    path: str
    ext: str
    is_dir: bool
    size: int
    mtime: float


class CreatedEntry(TypedDict):
    path: str
    name: str
    is_dir: bool
    ext: str


class WorkspaceInfo(TypedDict):
    root: str
    roots: list[str]
    entries: list[DirEntry]


class WorkspaceRoots(TypedDict):
    roots: list[str]


class AppInfo(TypedDict):
    version: str
    pywing: str
    python: str
    os: str
    frozen: bool


class DirTarget(TypedDict):
    kind: Literal["dir"]
    path: str


class FileTarget(TypedDict):
    kind: Literal["file"]
    path: str
    parent: str


class AllowResult(TypedDict):
    allowed: list[str]


class RenameResult(TypedDict):
    path: str
    name: str


class SearchMatch(TypedDict):
    path: str
    name: str
    line: int
    column: int
    preview: str


class SearchResult(TypedDict):
    results: list[SearchMatch]
    truncated: bool


class RunStarted(TypedDict):
    pid: int


MenuActionEvent = typed_event("mini-menu", MenuActionPayload)
FsChangedEvent = typed_event("mini-fs-changed", FsChangedPayload)

_observer_lock = threading.Lock()
_observer: Any = None
_watch_root: Path | None = None


def _emit_safe(event: str, payload: Any) -> None:
    try:
        emit(event, payload)
    except Exception:
        pass


class _WatchHandler:
    """Watchdog handler that ignores noisy directories and debounces bursts."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.timer: threading.Timer | None = None
        self.lock = threading.Lock()

    def on_any_event(self, event: Any) -> None:
        src = str(getattr(event, "src_path", "") or "")
        dest = str(getattr(event, "dest_path", "") or "")
        combined = f"{src}\n{dest}"
        for noise in (".git", "node_modules", "__pycache__", ".venv", ".minivs-"):
            if noise in combined:
                return
        with self.lock:
            if self.timer is not None:
                self.timer.cancel()
            self.timer = threading.Timer(
                0.35, lambda: MiniFsChangedEvent.emit({"root": str(self.root)})
            )
            self.timer.daemon = True
            self.timer.start()


def _start_watcher(root_str: str) -> None:
    global _observer, _watch_root
    from watchdog.observers import Observer

    root = Path(root_str).resolve()
    with _observer_lock:
        if _watch_root == root and _observer is not None:
            return
        if _observer is not None:
            try:
                _observer.stop()
                _observer.join(timeout=2)
            except Exception:
                pass
            _observer = None
        obs = Observer()
        obs.schedule(_WatchHandler(root), str(root), recursive=True)
        obs.daemon = True
        obs.start()
        _observer = obs
        _watch_root = root


def _stop_watcher() -> None:
    global _observer, _watch_root
    with _observer_lock:
        if _observer is not None:
            try:
                _observer.stop()
                _observer.join(timeout=2)
            except Exception:
                pass
            _observer = None
        _watch_root = None


def _app_version() -> str:
    import json
    import tomllib

    info_file = ROOT / "updater-info.json"
    if info_file.is_file():
        try:
            data = json.loads(info_file.read_text(encoding="utf-8"))
            value = data.get("version")
            if isinstance(value, str) and value:
                return value
        except Exception:
            pass
    try:
        data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        value = (data.get("project") or {}).get("version")
        return str(value) if value else "0.1.0"
    except Exception:
        return "0.1.0"


@command
def app_info() -> AppInfo:
    import sys

    return {
        "version": _app_version(),
        "pywing": pywing_version,
        "python": platform.python_version(),
        "os": platform.system(),
        "frozen": bool(getattr(sys, "pywing_frozen", False)),
    }


@command
def startup_target() -> DirTarget | FileTarget | None:
    """Optional file or folder passed on the command line: mini-vs.exe <path>."""
    import sys

    args = [a for a in sys.argv[1:] if a and not a.startswith("-")]
    if not args:
        return None
    target = Path(args[0]).expanduser().resolve()
    if target.is_dir():
        return {"kind": "dir", "path": str(target)}
    if target.is_file():
        SERVICE.allow_files([str(target)])
        return {"kind": "file", "path": str(target), "parent": str(target.parent)}
    return None


@command
def set_workspace(path: str) -> WorkspaceInfo:
    resolved = SERVICE.add_root(path)
    try:
        _start_watcher(str(resolved))
    except Exception:
        pass
    return {"root": str(resolved), "roots": SERVICE.roots(), "entries": SERVICE.list_dir(str(resolved))}


@command
def get_workspace() -> WorkspaceRoots:
    return {"roots": SERVICE.roots()}


@command
def list_dir(path: str) -> list[DirEntry]:
    return SERVICE.list_dir(path)


@command
def list_all_files(path: str, max_files: int = 3000) -> list[str]:
    return SERVICE.list_all_files(path, max_files)


@command
def read_file(path: str) -> FileContent:
    return SERVICE.read_file(path)


@command
def allow_paths(paths: list[str]) -> AllowResult:
    return {"allowed": SERVICE.allow_files(paths)}


@command
def write_file(
    path: str,
    content: str,
    expected_mtime: float | None = None,
    force: bool = False,
) -> WriteResult:
    if force:
        expected_mtime = None
    return SERVICE.write_file(path, content, expected_mtime)


@command
def create_file(parent_dir: str, name: str) -> CreatedEntry:
    return SERVICE.create_file(parent_dir, name)


@command
def create_dir(parent_dir: str, name: str) -> CreatedEntry:
    return SERVICE.create_dir(parent_dir, name)


@command
def rename_path(path: str, new_name: str) -> RenameResult:
    return SERVICE.rename_path(path, new_name)


@command
def delete_path(path: str) -> bool:
    SERVICE.delete_path(path)
    return True


@command
def search_files(
    path: str, query: str, case_sensitive: bool = False, max_results: int = 300
) -> SearchResult:
    return SERVICE.search_files(path, query, case_sensitive, max_results)


@command
def run_python(path: str) -> RunStarted:
    return SERVICE.run_python(path, _emit_safe)


@command
def stop_run() -> bool:
    return SERVICE.stop_run()


@command
def is_running() -> bool:
    return SERVICE.is_running()


def _menu_emit(action: str):
    def _run() -> None:
        MenuActionEvent.emit({"action": action})

    return _run


def build_app_menu() -> Menu:
    return Menu(
        items=(
            MenuItem(
                "file",
                "File",
                submenu=Menu(
                    items=(
                        MenuItem("open-file", "Open File…", action=_menu_emit("open-file"), accelerator="Ctrl+O"),
                        MenuItem("open-folder", "Open Folder…", action=_menu_emit("open-folder"), accelerator="Ctrl+Shift+O"),
                        MenuItem("new-file", "New File…", action=_menu_emit("new-file")),
                        MenuItem("new-folder", "New Folder…", action=_menu_emit("new-folder")),
                        None,
                        MenuItem("save", "Save", action=_menu_emit("save"), enabled=False, accelerator="Ctrl+S"),
                        MenuItem("save-as", "Save As…", action=_menu_emit("save-as"), enabled=False, accelerator="Ctrl+Shift+S"),
                        None,
                        MenuItem("close-file", "Close File", action=_menu_emit("close-file"), enabled=False, accelerator="Ctrl+W"),
                        None,
                        # Routed through frontend unsaved-changes confirmation instead of raw quit.
                        MenuItem("quit-app", "Quit", action=_menu_emit("quit-app"), accelerator="Ctrl+Q"),
                    )
                ),
            ),
            MenuItem(
                "edit",
                "Edit",
                submenu=Menu(
                    items=(
                        MenuItem("undo", "Undo", action=_menu_emit("undo"), accelerator="Ctrl+Z"),
                        MenuItem("redo", "Redo", action=_menu_emit("redo"), accelerator="Ctrl+Y"),
                        None,
                        MenuItem("find", "Find…", action=_menu_emit("find"), accelerator="Ctrl+F"),
                        MenuItem("commands", "Command Palette…", action=_menu_emit("commands"), accelerator="Ctrl+Shift+P"),
                    )
                ),
            ),
            MenuItem(
                "view",
                "View",
                submenu=Menu(
                    items=(
                        MenuItem("toggle-wrap", "Toggle Word Wrap", action=_menu_emit("toggle-wrap"), accelerator="Alt+Z", checked=False),
                        MenuItem("toggle-minimap", "Toggle Minimap", action=_menu_emit("toggle-minimap"), checked=True),
                        MenuItem("zen", "Zen Mode", action=_menu_emit("zen"), accelerator="F11", checked=False),
                        MenuItem("quick-open", "Quick Open File…", action=_menu_emit("quick-open"), accelerator="Ctrl+P"),
                    )
                ),
            ),
            MenuItem(
                "help",
                "Help",
                submenu=Menu(
                    items=(
                        MenuItem("check-updates", "Check for Updates…", action=_menu_emit("check-updates")),
                        MenuItem("about", "About mini-VS", action=_menu_emit("about")),
                    )
                ),
            ),
        )
    )


def main() -> None:
    app = App(
        base_dir=ROOT,
        title="mini-VS",
        width=1200,
        height=760,
        url="pywing://localhost/",
        debug=os.environ.get("PYWING_DEV") == "1",
        background="#ffffff",
        menu=build_app_menu(),
    )
    try:
        app.run()
    finally:
        _stop_watcher()
        SERVICE.shutdown()


if __name__ == "__main__":
    main()
