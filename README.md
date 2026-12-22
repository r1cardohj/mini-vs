# mini-VS

A clean, lightweight code editor built with **[pywing `0.1.0rc1`](https://github.com/r1cardohj/pywing)** (Python backend + system WebView2) and **[Monaco Editor](https://microsoft.github.io/monaco-editor/)** (Vite frontend).

Everything is installed from the published RC packages on **PyPI** (`pywing==0.1.0rc1`) and **npm** (`@pywing/api@0.1.0-rc.1`) — no framework source checkout or local path dependency required.

![mini-VS screenshot](screenshot.png)

## Features

- **File tree sidebar**: lazy directory expand/collapse, New File / New Folder, right-click context menu (New, Rename, Delete, Copy Path), and automatic refresh on external file changes via `watchdog` events.
- **Single-file Monaco editor**: light theme, syntax highlighting for Python, JS/TS, HTML, CSS, JSON, Markdown, Rust, Go, C/C++, Java, C#, SQL, shell, PowerShell, and more, plus minimap and `Ctrl+F` find widget.
- **Native OS chrome**: standard Windows title bar and native system menu bar (`pywing.Menu` / `pywing.MenuItem`), with menu clicks bridged to the editor through `emit` events.
- **Native file dialogs**: Open File, Open Folder, and Save As via pywing's `dialogs` plugin.
- **Quick Open & Command Palette**: `Ctrl+P` fuzzy file search (`>` switches to command mode) and `Ctrl+Shift+P` command palette, plus desktop-shortcut interception in the page so WebView2 doesn't open browser print/find dialogs.
- **Safe file handling**: writes go through atomic temp-file replacement with `mtime` conflict detection; file operations are scoped to opened workspace roots or files chosen in native dialogs.
- **CLI argument**: `mini-vs.exe <folder-or-file>` opens a folder (and its first Python file) or a specific file from the command line.

## Measured footprint (Windows 11 x64, RC `0.1.0rc1`)

Built from a clean build environment (without test packages like `pytest` in `.venv`):

| Metric | Measured |
| --- | --- |
| Directory bundle size (`pyw build --bundle dir`) | **~34 MB** (includes standalone CPython 3.12 + Monaco) |
| ZIP size (`pyw build --bundle zip`) | **~12 MB** |
| Process tree private memory (launcher + Python + WebView2) | **~220 MB** private bytes (~461 MB RSS) |
| Startup to native window / bridge + file opened | **~0.5–1.0 s / ~2.1–3.4 s** |
| Clean window close to full process exit | **~0.4–0.5 s**, zero leftover processes |

## Getting started (from PyPI / npm RC)

Prerequisites:
- **Python 3.12+** (Windows, macOS, or Linux — Linux Preview requires GTK 3 + WebKitGTK 4.1)
- **Node.js / npm**

```bash
git clone https://github.com/r1cardohj/mini-vs.git
cd mini-vs
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate  # macOS / Linux
pip install "pywing==0.1.0rc1"
npm install
pyw dev
```

To open a specific folder from the packaged executable:

```bash
./dist/mini-vs-fast/mini-vs.exe /path/to/project
```

## Packaging

```bash
pyw build --bundle dir        # standalone directory bundle in dist/
pyw build --bundle zip        # ZIP portable archive (Windows/macOS)
pyw build --bundle installer  # Windows Inno Setup installer (requires Inno Setup 6)
```

Note: keep test-only dependencies (`pytest` etc.) out of the build virtual environment (install them with uv/pip only when running tests), because fastbuild scans installed distributions in the build environment to collect dependencies.

## Keyboard shortcuts

| Action | Shortcut |
| --- | --- |
| Quick Open file (or type `>` for commands) | `Ctrl+P` |
| Command Palette | `Ctrl+Shift+P` |
| Find in current file | `Ctrl+F` |
| Open File / Open Folder | `Ctrl+O` / `Ctrl+Shift+O` |
| Save / Save As | `Ctrl+S` / `Ctrl+Shift+S` |
| Toggle word wrap | `Alt+Z` |
| Toggle Zen Mode | `F11` |

Browser-default accelerators such as `Ctrl+P` print, `Ctrl+R`/`F5` page reload are intercepted at page capture phase.

## Backend commands & file API

File read/write is **not** a pre-baked framework plugin in pywing — pywing's built-in file-related plugin is `dialogs` (native path pickers). mini-VS implements its own sandboxed Python service in `src-pywing/workspace.py` and exposes it with `@command` functions in `src-pywing/main.py`:

- `set_workspace`, `list_dir`, `list_all_files` — workspace & directory browsing
- `read_file`, `write_file` — UTF-8 read and atomic write with optional `expected_mtime`
- `create_file`, `create_dir`, `rename_path`, `delete_path` — file/folder management
- `search_files` — workspace text search

## Tests

```bash
# Install pytest separately without polluting the build env, or install in dev env
python -m pytest tests -q
```

## License

MIT
