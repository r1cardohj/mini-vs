"""Sandboxed workspace file operations, search, run, and watch for mini-VS."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_SEARCH_FILE_BYTES = 2 * 1024 * 1024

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
        self._allowed_files: set[Path] = set()
        self._lock = threading.RLock()
        self._run_proc: subprocess.Popen[str] | None = None
        self._run_lock = threading.Lock()
        for item in initial_roots or ():
            self.add_root(item)

    def add_root(self, path: str) -> Path:
        resolved = self._resolve_existing(path)
        if not resolved.is_dir():
            raise WorkspaceError(f"not a directory: {resolved}")
        with self._lock:
            if resolved not in self._roots:
                self._roots.append(resolved)
        return resolved

    def roots(self) -> list[str]:
        with self._lock:
            return [str(r) for r in self._roots]

    def _resolve_existing(self, path: str) -> Path:
        if not path or not str(path).strip():
            raise WorkspaceError("empty path")
        try:
            return Path(path).expanduser().resolve(strict=True)
        except OSError as exc:
            raise WorkspaceError(f"path not found: {path}") from exc

    def _is_under_roots(self, resolved: Path) -> bool:
        with self._lock:
            roots = list(self._roots)
            allowed = set(self._allowed_files)
        for root in roots:
            try:
                resolved.relative_to(root)
                return True
            except ValueError:
                continue
        return resolved in allowed

    def _check_readable(self, resolved: Path) -> Path:
        if not self._is_under_roots(resolved):
            raise PermissionError(f"path outside opened workspace/folders: {resolved}")
        return resolved

    def _check_writable_parent(self, path_str: str) -> Path:
        target = Path(path_str).expanduser()
        try:
            resolved = target.resolve(strict=False)
        except OSError as exc:
            raise WorkspaceError(f"invalid path: {path_str}") from exc
        if resolved.exists():
            self._check_readable(resolved)
            return resolved
        parent = resolved.parent.resolve()
        if not self._is_under_roots(parent) and self._check_existing_parent_root(parent):
            return resolved
        if not self._is_under_roots(parent):
            raise PermissionError(f"cannot create outside opened workspace: {resolved}")
        return resolved

    def _check_existing_parent_root(self, parent: Path) -> bool:
        return self._is_under_roots(parent)

    def _allow_file(self, resolved: Path) -> None:
        with self._lock:
            self._allowed_files.add(resolved)

    def allow_files(self, paths: list[str]) -> list[str]:
        """Whitelist files explicitly chosen via the native open-file dialog."""
        allowed: list[str] = []
        for raw in paths or ():
            resolved = self._resolve_existing(str(raw))
            if resolved.is_file():
                self._allow_file(resolved)
                allowed.append(str(resolved))
        return allowed

    def list_dir(self, path: str) -> list[dict[str, Any]]:
        directory = self._check_readable(self._resolve_existing(path))
        if not directory.is_dir():
            raise WorkspaceError(f"not a directory: {directory}")
        entries: list[dict[str, Any]] = []
        try:
            children = list(directory.iterdir())
        except OSError as exc:
            raise WorkspaceError(f"cannot read directory: {exc}") from exc
        for child in children:
            try:
                if child.is_dir() and is_ignored(child.name):
                    continue
            except OSError:
                continue
            info: dict[str, Any] = {
                "name": child.name,
                "path": str(child),
                "ext": child.suffix.lower(),
            }
            try:
                is_dir = child.is_dir()
                info["is_dir"] = is_dir
                stat = child.stat()
                info["size"] = 0 if is_dir else stat.st_size
                info["mtime"] = stat.st_mtime
            except OSError:
                continue
            entries.append(info)
        entries.sort(key=lambda item: (not item["is_dir"], item["name"].lower()))
        return entries

    def list_all_files(self, path: str, max_files: int = 3000) -> list[str]:
        root = self._check_readable(self._resolve_existing(path))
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
        resolved = self._check_readable(self._resolve_existing(path))
        if not resolved.is_file():
            raise WorkspaceError(f"not a file: {resolved}")
        size = resolved.stat().st_size
        if size > MAX_FILE_BYTES:
            raise WorkspaceError(f"file too large ({size // 1024} KB); limit is 8 MB")
        raw = resolved.read_bytes()
        if b"\x00" in raw[:8192]:
            raise WorkspaceError("binary file is not editable in mini-VS")
        content = raw.decode("utf-8", errors="replace")
        return {
            "path": str(resolved),
            "name": resolved.name,
            "content": content,
            "size": size,
            "mtime": resolved.stat().st_mtime,
        }

    def write_file(
        self, path: str, content: str, expected_mtime: float | None = None
    ) -> dict[str, Any]:
        if not isinstance(content, str):
            raise WorkspaceError("content must be a string")
        raw = content.encode("utf-8")
        if len(raw) > MAX_FILE_BYTES * 2:
            raise WorkspaceError("content too large")
        resolved = self._check_writable_parent(path)
        if resolved.is_dir():
            raise WorkspaceError(f"path is a directory: {resolved}")
        if resolved.exists() and expected_mtime is not None:
            current_mtime = resolved.stat().st_mtime
            if abs(current_mtime - float(expected_mtime)) > 1e-3:
                raise WorkspaceError(
                    "CONFLICT: file changed on disk since it was opened. "
                    "Close and reopen it, or save again to overwrite."
                )
        resolved.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(resolved.parent), prefix=".minivs-", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(raw)
            os.replace(tmp_name, resolved)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        self._allow_file(resolved)
        stat = resolved.stat()
        return {"path": str(resolved), "size": stat.st_size, "mtime": stat.st_mtime}

    def create_file(self, parent_dir: str, name: str) -> dict[str, Any]:
        clean_name = self._validate_name(name)
        target = self._check_writable_parent(str(Path(parent_dir) / clean_name))
        if target.exists():
            raise WorkspaceError(f"already exists: {target.name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("", encoding="utf-8")
        self._allow_file(target)
        return {"path": str(target), "name": target.name, "is_dir": False, "ext": target.suffix.lower()}

    def create_dir(self, parent_dir: str, name: str) -> dict[str, Any]:
        clean_name = self._validate_name(name)
        target = self._check_writable_parent(str(Path(parent_dir) / clean_name))
        if target.exists():
            raise WorkspaceError(f"already exists: {target.name}")
        target.mkdir(parents=True)
        return {"path": str(target), "name": target.name, "is_dir": True, "ext": ""}

    @staticmethod
    def _validate_name(name: str) -> str:
        clean = (name or "").strip()
        if not clean or clean in {".", ".."} or any(sep in clean for sep in ("/", "\\", "\x00")):
            raise WorkspaceError("name must be a single valid file or folder name")
        return clean

    def rename_path(self, path: str, new_name: str) -> dict[str, Any]:
        old = self._check_readable(self._resolve_existing(path))
        clean_name = self._validate_name(new_name)
        new_path = self._check_writable_parent(str(old.parent / clean_name))
        if new_path.exists():
            raise WorkspaceError(f"target already exists: {clean_name}")
        old.rename(new_path)
        with self._lock:
            self._allowed_files.discard(old)
            self._allowed_files.add(new_path)
        return {"path": str(new_path), "name": new_path.name}
    def delete_path(self, path: str) -> None:
        target = self._check_readable(self._resolve_existing(path))
        with self._lock:
            if target in self._roots:
                raise WorkspaceError("cannot delete an opened workspace root")
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()

    def search_files(
        self, path: str, query: str, case_sensitive: bool = False, max_results: int = 300
    ) -> dict[str, Any]:
        root = self._check_readable(self._resolve_existing(path))
        if not isinstance(query, str) or not query:
            raise WorkspaceError("search query must be non-empty")
        max_results = max(1, min(int(max_results or 300), 2000))
        flags = 0 if case_sensitive else re.IGNORECASE
        try:
            pattern = re.compile(re.escape(query), flags)
        except re.error as exc:
            raise WorkspaceError(f"invalid search: {exc}") from exc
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
        target = self._check_readable(self._resolve_existing(path))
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
