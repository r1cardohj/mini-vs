"""Editor workspace policy built on pywing's sandboxed ``fs`` plugin.

File containment, UTF-8/binary checks, atomic writes with ``expected_mtime``,
mkdir and delete are delegated to ``pywing.plugins.fs.FsPlugin``. Each workspace
root gets its own ``FsPlugin`` instance because plugin roots are fixed at
construction time. Native-dialog-approved standalone files are matched against
an exact allowlist before delegating to a parent-scoped ``FsPlugin`` instance.

The ``fs`` plugin is intentionally NOT enabled in ``pywing.toml``: it is only
used internally here so frontend code cannot bypass the exact-file allowlist.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from pywing.plugins.fs import FsPlugin, fs as make_fs_plugin

MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_SEARCH_FILE_BYTES = 2 * 1024 * 1024
_FS_MAX_ENTRIES = 100_000

IGNORED_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        "dist",
        "dist-frontend",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "build",
        "target",
        ".next",
        ".cache",
    }
)


def is_ignored(name: str) -> bool:
    return name in IGNORED_DIRS or name.endswith(".egg-info")


class WorkspaceError(ValueError):
    """User-facing workspace or file error."""


class WorkspaceService:
    def __init__(self, initial_roots: list[str] | None = None) -> None:
        self._roots: list[Path] = []
        self._root_plugins: dict[Path, FsPlugin] = {}
        self._parent_plugins: dict[Path, FsPlugin] = {}
        self._allowed_files: set[Path] = set()
        self._lock = threading.RLock()
        self._run_proc: subprocess.Popen[str] | None = None
        self._run_lock = threading.Lock()
        for item in initial_roots or ():
            self.add_root(item)

    def _new_plugin(self, directory: Path) -> FsPlugin:
        return make_fs_plugin(
            roots=[str(directory)],
            read=True,
            write=True,
            create_dirs=True,
            delete=True,
            max_file_bytes=MAX_FILE_BYTES,
            max_entries=_FS_MAX_ENTRIES,
        )

    def _parent_plugin(self, directory: Path) -> FsPlugin:
        with self._lock:
            plugin = self._parent_plugins.get(directory)
            if plugin is None:
                plugin = self._new_plugin(directory)
                self._parent_plugins[directory] = plugin
            return plugin

    def add_root(self, path: str) -> Path:
        resolved = self._resolve(path, must_exist=True)
        if not resolved.is_dir():
            raise WorkspaceError(f"not a directory: {resolved}")
        with self._lock:
            if resolved not in self._roots:
                self._roots.append(resolved)
                self._root_plugins[resolved] = self._new_plugin(resolved)
        return resolved

    def roots(self) -> list[str]:
        with self._lock:
            return [str(r) for r in self._roots]

    def _resolve(self, path: str, *, must_exist: bool = False) -> Path:
        if not isinstance(path, str) or not path.strip():
            raise WorkspaceError("empty path")
        try:
            return Path(path).expanduser().resolve(strict=must_exist)
        except OSError as exc:
            raise WorkspaceError(f"invalid or missing path: {path}") from exc

    def _root_for(self, resolved: Path) -> Path | None:
        with self._lock:
            roots = list(self._roots)
        matches = [
            root
            for root in roots
            if resolved == root or root in resolved.parents
        ]
        if not matches:
            return None
        return max(matches, key=lambda r: len(r.parts))

    def _plugin_for(self, path: str) -> tuple[FsPlugin, Path]:
        target = self._resolve(path)
        with self._lock:
            root = self._root_for(target)
            if root is not None:
                return self._root_plugins[root], target
            if target in self._allowed_files:
                return self._parent_plugin(target.parent), target
        raise PermissionError(f"path outside opened workspace/folders: {target}")

    def _root_plugin_for_child(self, parent_dir: str, name: str) -> tuple[FsPlugin, Path]:
        clean_name = self._validate_name(name)
        parent = self._resolve(parent_dir, must_exist=True)
        target = (parent / clean_name).resolve()
        with self._lock:
            root = self._root_for(target)
            if root is None or root not in target.parents:
                raise PermissionError(f"cannot create outside opened workspace: {target}")
            return self._root_plugins[root], target

    @staticmethod
    def _validate_name(name: str) -> str:
        clean = (name or "").strip()
        if not clean or clean in {".", ".."} or any(sep in clean for sep in ("/", "\\", "\x00")):
            raise WorkspaceError("name must be a single valid file or folder name")
        return clean

    def allow_files(self, paths: list[str]) -> list[str]:
        """Whitelist exact files chosen via native open/save dialogs (incl. new Save As)."""
        allowed: list[str] = []
        for raw in paths or ():
            target = self._resolve(str(raw))
            if target.exists() and target.is_dir():
                raise WorkspaceError(f"path is a directory: {target}")
            parent = target.parent.resolve(strict=True)
            if not parent.is_dir():
                raise WorkspaceError(f"parent directory does not exist: {parent}")
            resolved = Path(parent) / target.name
            with self._lock:
                self._allowed_files.add(resolved)
            allowed.append(str(resolved))
        return allowed

    def list_dir(self, path: str) -> list[dict[str, Any]]:
        plugin, directory = self._plugin_for(path)
        raw = plugin.read_dir(str(directory))
        entries: list[dict[str, Any]] = []
        for item in raw:
            is_dir = bool(item["is_dir"])
            if is_dir and is_ignored(item["name"]):
                continue
            entries.append(
                {
                    "name": item["name"],
                    "path": item["path"],
                    "ext": "" if is_dir else Path(item["path"]).suffix.lower(),
                    "is_dir": is_dir,
                    "size": 0 if is_dir else item["size"],
                    "mtime": item["mtime"],
                }
            )
        entries.sort(key=lambda item: (not item["is_dir"], item["name"].lower()))
        return entries

    def list_all_files(self, path: str, max_files: int = 3000) -> list[str]:
        # Editor-specific Quick Open listing with ignore-dir pruning (fs.read_dir
        # traverses all subdirectories without an ignore predicate).
        _plugin, root = self._plugin_for(path)
        if not root.is_dir():
            raise WorkspaceError(f"not a directory: {root}")
        found: list[str] = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if not is_ignored(d))
            for name in sorted(filenames):
                if name in {".DS_Store"} or name.endswith((".pyc", ".pyo", ".exe", ".dll", ".zip")):
                    continue
                found.append(str(Path(dirpath) / name))
                if len(found) >= max_files:
                    return found
        return found

    def read_file(self, path: str) -> dict[str, Any]:
        plugin, target = self._plugin_for(path)
        return plugin.read_text(str(target))

    def write_file(
        self, path: str, content: str, expected_mtime: float | None = None
    ) -> dict[str, Any]:
        plugin, target = self._plugin_for(path)
        try:
            return plugin.write_text(
                str(target),
                content,
                expected_mtime=expected_mtime,
                create_parents=True,
            )
        except ValueError as exc:
            if "changed on disk" in str(exc):
                raise WorkspaceError(f"CONFLICT: {exc}") from exc
            raise

    def create_file(self, parent_dir: str, name: str) -> dict[str, Any]:
        plugin, target = self._root_plugin_for_child(parent_dir, name)
        if plugin.exists(str(target)):
            raise WorkspaceError(f"already exists: {target.name}")
        saved = plugin.write_text(str(target), "", create_parents=False)
        return {
            "path": saved["path"],
            "name": Path(saved["path"]).name,
            "is_dir": False,
            "ext": Path(saved["path"]).suffix.lower(),
        }

    def create_dir(self, parent_dir: str, name: str) -> dict[str, Any]:
        plugin, target = self._root_plugin_for_child(parent_dir, name)
        created = plugin.mkdir(str(target), parents=True)
        return {
            "path": created["path"],
            "name": Path(created["path"]).name,
            "is_dir": True,
            "ext": "",
        }

    def rename_path(self, path: str, new_name: str) -> dict[str, Any]:
        # fs plugin does not expose rename yet; keep this small policy adapter.
        plugin, old = self._plugin_for(path)
        clean_name = self._validate_name(new_name)
        new_path = (old.parent / clean_name).resolve()
        if plugin.exists(str(new_path)):
            raise WorkspaceError(f"target already exists: {clean_name}")
        old.rename(new_path)
        with self._lock:
            if old in self._allowed_files:
                self._allowed_files.discard(old)
                self._allowed_files.add(new_path)
        return {"path": str(new_path), "name": new_path.name}

    def delete_path(self, path: str) -> None:
        plugin, target = self._plugin_for(path)
        plugin.delete(str(target), recursive=True)

    def search_files(
        self, path: str, query: str, case_sensitive: bool = False, max_results: int = 300
    ) -> dict[str, Any]:
        _plugin, root = self._plugin_for(path)
        if not isinstance(query, str) or not query:
            raise WorkspaceError("search query must be non-empty")
        max_results = max(1, min(int(max_results or 300), 2000))
        flags = 0 if case_sensitive else re.IGNORECASE
        pattern = re.compile(re.escape(query), flags)
        results: list[dict[str, Any]] = []
        truncated = False
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if not is_ignored(d))
            for name in sorted(filenames):
                file_path = Path(dirpath) / name
                try:
                    if file_path.stat().st_size > MAX_SEARCH_FILE_BYTES:
                        continue
                    raw = file_path.read_bytes()
                    if b"\x00" in raw[:8192]:
                        continue
                    text = raw.decode("utf-8", errors="replace")
                except OSError:
                    continue
                for lineno, line in enumerate(text.splitlines(), start=1):
                    match = pattern.search(line)
                    if not match:
                        continue
                    preview = line.strip()
                    if len(preview) > 220:
                        preview = preview[:217] + "..."
                    results.append(
                        {
                            "path": str(file_path),
                            "name": file_path.name,
                            "line": lineno,
                            "column": match.start() + 1,
                            "preview": preview,
                        }
                    )
                    if len(results) >= max_results:
                        truncated = True
                        break
                if truncated:
                    break
            if truncated:
                break
        return {"results": results, "truncated": truncated}

    def run_python(self, path: str, emit_fn: Callable[[str, Any], Any]) -> dict[str, Any]:
        _plugin, target = self._plugin_for(path)
        if target.suffix.lower() != ".py" or not target.is_file():
            raise WorkspaceError("run target must be an existing .py file")
        self.stop_run()
        with self._run_lock:
            proc = subprocess.Popen(
                [sys.executable, "-u", str(target)],
                cwd=str(target.parent),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            self._run_proc = proc
        emit_fn("mini-run-output", {"stream": "system", "text": f"$ python {target.name}\n"})

        def pump(stream: Any, label: str) -> None:
            try:
                for line in iter(stream.readline, ""):
                    emit_fn("mini-run-output", {"stream": label, "text": line})
            except Exception:
                pass
            finally:
                try:
                    stream.close()
                except Exception:
                    pass

        out_thread = threading.Thread(target=pump, args=(proc.stdout, "stdout"), daemon=True)
        err_thread = threading.Thread(target=pump, args=(proc.stderr, "stderr"), daemon=True)
        out_thread.start()
        err_thread.start()

        def wait_proc() -> None:
            code = proc.wait()
            out_thread.join(timeout=2)
            err_thread.join(timeout=2)
            with self._run_lock:
                if self._run_proc is proc:
                    self._run_proc = None
            emit_fn("mini-run-exit", {"code": code})

        threading.Thread(target=wait_proc, daemon=True).start()
        return {"pid": proc.pid}

    def stop_run(self) -> bool:
        with self._run_lock:
            proc = self._run_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                time.sleep(0.1)
                if proc.poll() is None:
                    proc.kill()
            except OSError:
                pass
            return True
        return False

    def is_running(self) -> bool:
        with self._run_lock:
            proc = self._run_proc
        return proc is not None and proc.poll() is None

    def shutdown(self) -> None:
        self.stop_run()
