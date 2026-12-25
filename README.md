# mini-VS

A clean, lightweight code editor built with **pywing `0.1.5`** (Python backend + system WebView2) and **Monaco Editor** (Vite frontend, pure strict TypeScript).

Everything is installed from the published packages on **PyPI** (`pywing==0.1.5`) and **npm** (`@pywing/api@0.1.5`) — no framework source checkout or local path dependency required.

## Features

- **File tree sidebar**: lazy directory expand/collapse, New File / New Folder, **native OS context menu** (`menu.popup`) with New, Rename, Delete, Copy Path, and automatic refresh on external file changes via `watchdog` events.
- **Single-file Monaco editor**: light theme, syntax highlighting for Python, JS/TS, HTML, CSS, JSON, Markdown, Rust, Go, C/C++, Java, C#, SQL, shell, PowerShell, and more, plus minimap and `Ctrl+F` find widget.
- **Unsaved-close protection**: title-bar X / Alt+F4 uses pywing's cancelable `close-requested` event and closes with `close({ force: true })` only after you choose Save / Don't Save / Cancel. File → Quit and `Ctrl+Q` go through the same confirmation.
- **Native OS chrome & live menu state**: native system menu bar with display-only accelerator hints, `checked` toggles (Minimap, Word Wrap, Zen Mode), and live `menu.setChecked` / `menu.setEnabled` updates as file dirty/open state changes.
- **Native file dialogs**: Open File, Open Folder, and Save As via pywing's `dialogs` plugin; Save As works outside the current workspace too.
- **Quick Open & Command Palette**: `Ctrl+P` fuzzy file search (`>` switches to command mode) and `Ctrl+Shift+P` command palette.
- **Pure strict TypeScript frontend & typed IPC / events (pywing 0.1.5, Experimental)**: the entire frontend lives in strict TypeScript (`src/main.ts`, checked by `npm run typecheck` / `tsc --noEmit --strict`). Commands return plain dicts validated and serialized automatically by pywing from `BaseModel` / `TypedDict` / discriminated-union return annotations (`pyw types` maps them into clean TS types). Menu and file-watch events use `typed_event`. The frontend calls generated `api` and `events` from `src/generated/pywing.ts` **directly** (no hand-written `invoke` wrappers); `pyw dev` and `pyw build` regenerate types automatically.
- **Safe file handling via pywing's `fs` plugin**: `WorkspaceService` delegates containment, binary/UTF-8 checks, directory metadata, atomic temp-file writes with `expected_mtime` conflict detection, `mkdir` and recursive `delete` to `pywing.plugins.fs.FsPlugin` instances instead of hand-rolled file I/O. Because `FsPlugin` roots are fixed at construction, each opened workspace root gets its own sandbox instance; files chosen via native open/save dialogs are matched by an exact path allowlist before delegating. The `fs` plugin is intentionally not exposed as `plugin:fs` IPC commands so frontend code cannot widen roots or the allowlist.
- **WebView2 browser shortcuts off by default**: pywing 0.1.5 disables browser accelerators (print, native find, reload) natively outside debug mode, so mini-VS does not need page-level `Ctrl+R` / `F5` workarounds.
- **Signed automatic updates**: uses pywing's built-in `updater` plugin (`[plugins.updater]` in `pywing.toml`) with Ed25519-signed GitHub Releases manifests, background checks, and the built-in Sparkle-style update window. Open via **Help → Check for Updates…**, Command Palette `Check for Updates…` (calls `updater.openWindow()` from `@pywing/api`), or `plugin:updater|open_window`.
- **CLI argument**: `mini-vs.exe <folder-or-file>` opens a folder (and its first Python file) or a specific file from the command line.

## Measured footprint (Windows 11 x64, historical reference measured on `0.1.0rc1`)

Built from a clean build environment (without test packages like `pytest` in `.venv`):

| Metric | Measured on `0.1.0rc1` |
| --- | --- |
| Directory bundle size (`pyw build --bundle dir`) | **~34 MB** (includes standalone CPython 3.12 + Monaco) |
| ZIP size (`pyw build --bundle zip`) | **~12 MB** |
| Process tree private memory (launcher + Python + WebView2) | **~220 MB** private bytes (~461 MB RSS) |
| Startup to native window / bridge + file opened | **~0.5–1.0 s / ~2.1–3.4 s** |
| Clean window close to full process exit | **~0.4–0.5 s**, zero leftover processes |

## Getting started (from PyPI / npm)

Prerequisites:

- **Python 3.12+** (Windows is primary; macOS Beta / Linux Preview supported by pywing)
- **Node.js / npm**

```
git clone https://github.com/r1cardohj/mini-vs.git
cd mini-vs
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate  # macOS / Linux
pip install "pywing[updater]==0.1.5"
npm install
pyw dev
```

To open a specific folder from the packaged executable:

```
./dist/mini-vs-fast/mini-vs.exe /path/to/project
```

## Packaging

```
pyw build --bundle dir        # standalone directory bundle in dist/
pyw build --bundle zip        # ZIP portable archive (Windows/macOS)
pyw build --bundle installer  # Windows Inno Setup installer (requires Inno Setup 6)
```

`pyproject.toml` declares the app version (`project.version`) and `watchdog` dependency so Inno `AppVersion`, signed update manifests, and bundled file-watching stay consistent.

Note: keep test-only dependencies (`pytest` etc.) out of the build virtual environment (install them with uv/pip only when running tests). pywing's fastbuild scans shipped Python sources for imports and prunes unused packages, and keeping `.venv` lean also keeps direct dependency collection clean.

## Releasing with automatic updates

`pywing.toml` configures `[plugins.updater]` with the GitHub Releases directory feed (`https://github.com/r1cardohj/mini-vs/releases/latest/download/`) and the update public key. The signing private key lives **outside the repo** (`PYWING_UPDATE_PRIVATE_KEY` in CI secrets, or `PYWING_UPDATE_PRIVATE_KEY_FILE` locally).

1. Generate keys once with `pyw update-keygen --out-dir ~/.pywing/keys/mini-vs` (already configured in `pywing.toml` and the `PYWING_UPDATE_PRIVATE_KEY` repo secret).
2. Bump `project.version` in `pyproject.toml` (and add a `## <version>` section to `CHANGELOG.md` for release notes and the update window's notes panel).
3. Push an annotated tag `v<version>`:

   ```
   git tag -a v0.1.0 -m "mini-VS 0.1.0"
   git push origin v0.1.0
   ```

`.github/workflows/release.yml` builds the Windows Inno installer on a clean `pywing[updater]==0.1.5` environment with `PYWING_UPDATE_REQUIRE_KEY=1`, then runs `pyw update-publish` (uploads installer first and `update-windows-x64.json` last into a draft release, then publishes atomically so `releases/latest/download/` never serves partial files). Packaged apps auto-check on startup (`auto_check = true`) and install in place, relaunching into the new version.

## Keyboard shortcuts

| Action | Shortcut |
| --- | --- |
| Quick Open file (or type `>` for commands) | `Ctrl+P` |
| Command Palette | `Ctrl+Shift+P` |
| Find in current file | `Ctrl+F` |
| Open File / Open Folder | `Ctrl+O` / `Ctrl+Shift+O` |
| Save / Save As | `Ctrl+S` / `Ctrl+Shift+S` |
| Close current file (with unsaved check) | `Ctrl+W` |
| Quit (with unsaved check) | `Ctrl+Q` |
| Toggle word wrap | `Alt+Z` |
| Toggle Zen Mode | `F11` |

Outside debug mode, WebView2 browser accelerator keys are disabled by pywing 0.1.5 itself (`browser_accelerator_keys=False`); mini-VS handles application shortcuts in a single capture-phase `keydown` listener.

## Backend commands & file API

`src-pywing/workspace.py` keeps editor policy (workspace root list, exact dialog-approved file allowlist, name validation, ignore-pruned Quick Open/search, rename and Python runner) and delegates core file operations to `FsPlugin`:

- **Delegated to `pywing.plugins.fs.FsPlugin`:** `read_dir` (file tree), `read_text`, `write_text` (atomic write + `expected_mtime`), `exists`, `mkdir`, `delete` (recursive; refuses deleting sandbox roots).
- **Editor-specific adapters (kept small):** `set_workspace`, `allow_paths`, `create_file` (no-clobber wrapper around plugin write), `rename_path` (fs plugin has no rename yet), `list_all_files` and `search_files` (need `node_modules`/`.venv` pruning that `fs.read_dir` does not provide), and `run_python` / `stop_run` / `is_running` (subprocess streaming via `emit`).
- Built-in IPC surface: `set_workspace`, `list_dir`, `list_all_files`, `read_file`, `write_file`, `allow_paths`, `create_file`, `create_dir`, `rename_path`, `delete_path`, `search_files`, `run_python`, `stop_run`, `is_running`.

## Tests

```
# Use an isolated test environment so .venv stays free of pytest
uv run --no-project --python 3.12 --with pytest --with "pywing[updater]==0.1.5" --with watchdog python -m pytest tests -q
```

## License

MIT
