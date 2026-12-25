import "./style.css";
import * as monaco from "monaco-editor/esm/vs/editor/editor.api.js";
import "monaco-editor/esm/vs/editor/editor.all.js";
import "monaco-editor/min/vs/editor/editor.main.css";
import editorWorker from "monaco-editor/esm/vs/editor/editor.worker.js?worker&inline";

import "monaco-editor/esm/vs/basic-languages/python/python.contribution.js";
import "monaco-editor/esm/vs/basic-languages/javascript/javascript.contribution.js";
import "monaco-editor/esm/vs/basic-languages/typescript/typescript.contribution.js";
import "monaco-editor/esm/vs/basic-languages/html/html.contribution.js";
import "monaco-editor/esm/vs/basic-languages/css/css.contribution.js";
import "monaco-editor/esm/vs/basic-languages/markdown/markdown.contribution.js";
import "monaco-editor/esm/vs/basic-languages/yaml/yaml.contribution.js";
import "monaco-editor/esm/vs/basic-languages/xml/xml.contribution.js";
import "monaco-editor/esm/vs/basic-languages/rust/rust.contribution.js";
import "monaco-editor/esm/vs/basic-languages/go/go.contribution.js";
import "monaco-editor/esm/vs/basic-languages/cpp/cpp.contribution.js";
import "monaco-editor/esm/vs/basic-languages/java/java.contribution.js";
import "monaco-editor/esm/vs/basic-languages/csharp/csharp.contribution.js";
import "monaco-editor/esm/vs/basic-languages/shell/shell.contribution.js";
import "monaco-editor/esm/vs/basic-languages/sql/sql.contribution.js";
import "monaco-editor/esm/vs/basic-languages/dockerfile/dockerfile.contribution.js";
import "monaco-editor/esm/vs/basic-languages/ini/ini.contribution.js";
import "monaco-editor/esm/vs/basic-languages/powershell/powershell.contribution.js";

import { invoke, listen, whenBridgeReady, dialogs, clipboard, menu, getCurrentWindow, updater } from "@pywing/api";

const currentWin = getCurrentWindow();

self.MonacoEnvironment = {
  getWorker() {
    return new editorWorker();
  },
};

monaco.languages.register({ id: "json", extensions: [".json"], aliases: ["JSON", "json"] });
monaco.languages.setMonarchTokensProvider("json", {
  tokenizer: {
    root: [
      [/"([^"\\]|\\.)*"\s*:/, "key"],
      [/"(?:[^"\\]|\\.)*"/, "string"],
      [/\b(true|false|null)\b/, "keyword"],
      [/-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/, "number"],
      [/[{}[\],]/, "delimiter.bracket"],
      [/:/, "delimiter"],
      [/\s+/, "white"],
    ],
  },
});

const EXT_LANG = {
  ".py": "python",
  ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript",
  ".ts": "typescript", ".tsx": "typescript",
  ".html": "html", ".htm": "html",
  ".css": "css",
  ".json": "json",
  ".md": "markdown",
  ".yml": "yaml", ".yaml": "yaml",
  ".xml": "xml",
  ".rs": "rust",
  ".go": "go",
  ".c": "cpp", ".h": "cpp", ".cpp": "cpp", ".cc": "cpp", ".hpp": "cpp",
  ".java": "java",
  ".cs": "csharp",
  ".sh": "shell", ".bash": "shell", ".ps1": "powershell",
  ".sql": "sql",
  ".ini": "ini", ".cfg": "ini", ".toml": "ini",
};
const LANG_LABEL = {
  python: "Python", javascript: "JavaScript", typescript: "TypeScript", html: "HTML",
  css: "CSS", json: "JSON", markdown: "Markdown", yaml: "YAML", xml: "XML", rust: "Rust",
  go: "Go", cpp: "C/C++", java: "Java", csharp: "C#", shell: "Shell", sql: "SQL",
  ini: "Config", powershell: "PowerShell", dockerfile: "Dockerfile", plaintext: "Plain Text",
};

function langForPath(p) {
  const e = ("." + (String(p).split(".").pop() || "")).toLowerCase();
  return EXT_LANG[e] || "plaintext";
}

function baseName(p) {
  const parts = String(p).split(/[\\/]/);
  return parts[parts.length - 1] || p;
}

function dirName(p) {
  const parts = String(p).split(/[\\/]/);
  parts.pop();
  return parts.join("\\") || p;
}

function normKey(p) {
  return String(p).replace(/\//g, "\\").replace(/\\+$/, "").toLowerCase();
}

const $ = (id) => document.getElementById(id);

function toast(message, isError = false) {
  const el = document.createElement("div");
  el.className = "toast" + (isError ? " error" : "");
  el.textContent = String(message);
  $("toast-container").appendChild(el);
  setTimeout(() => el.remove(), 3600);
}

function formatError(err) {
  if (!err) return "Unknown error";
  return err.message || String(err);
}

function setStatus(text) {
  $("status-msg").textContent = text || "Ready";
}

function showPrompt(title, defaultValue = "") {
  return new Promise((resolve) => {
    const backdrop = $("prompt-modal");
    const input = $("prompt-input");
    $("prompt-title").textContent = title;
    input.value = defaultValue;
    backdrop.classList.remove("hidden");
    setTimeout(() => { input.focus(); input.select(); }, 20);
    const finish = (val) => {
      backdrop.classList.add("hidden");
      $("prompt-ok").onclick = null;
      $("prompt-cancel").onclick = null;
      input.onkeydown = null;
      resolve(val);
    };
    $("prompt-ok").onclick = () => finish(input.value.trim() || null);
    $("prompt-cancel").onclick = () => finish(null);
    input.onkeydown = (e) => {
      if (e.key === "Enter") { e.preventDefault(); finish(input.value.trim() || null); }
      if (e.key === "Escape") { e.preventDefault(); finish(null); }
    };
  });
}

let activeChoiceModal = false;

function showChoiceModal({ title, message, choices }) {
  if (activeChoiceModal) return Promise.resolve(null);
  activeChoiceModal = true;
  return new Promise((resolve) => {
    const backdrop = $("confirm-modal");
    const buttonsHost = $("confirm-buttons");
    $("confirm-title").textContent = title;
    $("confirm-message").textContent = message;
    buttonsHost.innerHTML = "";
    backdrop.classList.remove("hidden");

    let settled = false;
    const finish = (value) => {
      if (settled) return;
      settled = true;
      backdrop.classList.add("hidden");
      activeChoiceModal = false;
      document.removeEventListener("keydown", onKeyDown, true);
      resolve(value);
    };
    const onKeyDown = (e) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      const fallback = choices.find((c) => c.value === "cancel") || choices[0];
      finish(fallback ? fallback.value : null);
    };
    document.addEventListener("keydown", onKeyDown, true);

    let focusIndex = choices.findIndex((c) => c.autofocus);
    choices.forEach((choice, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = choice.primary ? "primary-btn" : "secondary-btn";
      btn.textContent = choice.label;
      btn.onclick = () => finish(choice.value);
      buttonsHost.appendChild(btn);
      if (focusIndex < 0 && idx === 0) focusIndex = 0;
    });
    const buttons = [...buttonsHost.children];
    setTimeout(() => buttons[focusIndex]?.focus(), 20);
  });
}

// ---------------- Monaco ----------------
monaco.editor.defineTheme("mini-vs-light", {
  base: "vs",
  inherit: true,
  rules: [],
  colors: {
    "editor.background": "#ffffff",
    "editor.lineHighlightBackground": "#f5f8fc",
    "editorLineNumber.foreground": "#a0a0a0",
    "editorLineNumber.activeForeground": "#333333",
  },
});

const editor = monaco.editor.create($("editor-host"), {
  model: null,
  theme: "mini-vs-light",
  fontSize: 14,
  fontFamily: '"Cascadia Code", Consolas, "JetBrains Mono", monospace',
  fontLigatures: true,
  minimap: { enabled: true },
  automaticLayout: true,
  tabSize: 4,
  insertSpaces: true,
  smoothScrolling: true,
  scrollBeyondLastLine: false,
  cursorBlinking: "smooth",
  padding: { top: 8 },
});

const state = {
  rootPath: null,
  expanded: new Set(),
  treeChildren: new Map(),
  currentFile: null, // { path, name, mtime, model, savedVersionId, dirty, language, isUntitled }
  untitledCounter: 0,
  wordWrap: false,
  minimapOn: true,
  zenMode: false,
  bridgeReady: false,
};

// ---------------- File tree ----------------
async function setWorkspace(path) {
  const info = await invoke("set_workspace", { path });
  state.rootPath = info.root;
  state.expanded = new Set([normKey(info.root)]);
  state.treeChildren.set(normKey(info.root), info.entries);
  localStorage.setItem("minivs:workspace", info.root);
  $("tree-empty").classList.add("hidden");
  $("tree-wrap").classList.remove("hidden");
  $("tree-root-title").textContent = baseName(info.root).toUpperCase();
  $("tree-root-title").title = info.root;
  await renderTree();
  setStatus(`Folder: ${info.root}`);
}

async function refreshTree() {
  if (!state.rootPath) return;
  try {
    state.treeChildren.set(normKey(state.rootPath), await invoke("list_dir", { path: state.rootPath }));
    for (const key of [...state.expanded]) {
      const known = findLoadedPath(key);
      if (known && normKey(known) !== normKey(state.rootPath)) {
        try {
          state.treeChildren.set(key, await invoke("list_dir", { path: known }));
        } catch {
          state.expanded.delete(key);
        }
      }
    }
    await renderTree();
  } catch {}
}

function findLoadedPath(key) {
  for (const list of state.treeChildren.values()) {
    for (const e of list) {
      if (normKey(e.path) === key) return e.path;
    }
  }
  return null;
}

async function renderTree() {
  const container = $("tree");
  container.innerHTML = "";
  if (!state.rootPath) return;
  container.appendChild(await buildTreeItem({ name: baseName(state.rootPath), path: state.rootPath, is_dir: true, ext: "" }, 0));
}

async function buildTreeItem(entry, depth) {
  const wrap = document.createElement("div");
  const key = normKey(entry.path);
  const row = document.createElement("div");
  row.className = "tree-item" + (state.currentFile?.path && normKey(state.currentFile.path) === key ? " selected" : "");
  row.style.paddingLeft = `${depth * 14 + 10}px`;
  row.title = entry.path;

  const chev = document.createElement("span");
  chev.className = "tree-chevron";
  chev.textContent = entry.is_dir ? (state.expanded.has(key) ? "▾" : "▸") : "";
  row.appendChild(chev);

  const name = document.createElement("span");
  name.className = "tree-name";
  name.textContent = entry.name;
  row.appendChild(name);

  row.onclick = async (e) => {
    e.stopPropagation();
    if (entry.is_dir) {
      await toggleDir(entry);
    } else {
      await openFile(entry.path);
    }
  };
  row.oncontextmenu = (e) => {
    e.preventDefault();
    e.stopPropagation();
    showTreeMenu(e.clientX, e.clientY, entry);
  };
  wrap.appendChild(row);

  if (entry.is_dir && state.expanded.has(key)) {
    let children = state.treeChildren.get(key);
    if (!children) {
      try {
        children = await invoke("list_dir", { path: entry.path });
        state.treeChildren.set(key, children);
      } catch {
        children = [];
      }
    }
    const sub = document.createElement("div");
    for (const child of children) {
      sub.appendChild(await buildTreeItem(child, depth + 1));
    }
    wrap.appendChild(sub);
  }
  return wrap;
}

async function toggleDir(entry) {
  const key = normKey(entry.path);
  if (state.expanded.has(key)) {
    state.expanded.delete(key);
  } else {
    state.expanded.add(key);
    if (!state.treeChildren.has(key)) {
      state.treeChildren.set(key, await invoke("list_dir", { path: entry.path }));
    }
  }
  await renderTree();
}

function selectedDirForNew() {
  if (!state.rootPath) return null;
  // If a file is open and inside workspace, create next to it by default? Use root for predictability.
  return state.rootPath;
}

async function newFileFlow(parentDir = null) {
  if (!state.rootPath) await openFolderFlow(false);
  const parent = parentDir || state.rootPath;
  if (!parent) { toast("Open a folder first", true); return; }
  const name = await showPrompt("New File Name (e.g. script.py)");
  if (!name) return;
  try {
    const created = await invoke("create_file", { parent_dir: parent, name });
    state.expanded.add(normKey(parent));
    await refreshTree();
    await openFile(created.path);
  } catch (err) {
    toast(formatError(err), true);
  }
}

async function newFolderFlow(parentDir = null) {
  if (!state.rootPath) await openFolderFlow(false);
  const parent = parentDir || state.rootPath;
  if (!parent) { toast("Open a folder first", true); return; }
  const name = await showPrompt("New Folder Name");
  if (!name) return;
  try {
    await invoke("create_dir", { parent_dir: parent, name });
    state.expanded.add(normKey(parent));
    await refreshTree();
  } catch (err) {
    toast(formatError(err), true);
  }
}

async function showTreeMenu(x, y, entry) {
  const baseDir = entry.is_dir ? entry.path : dirName(entry.path);
  const isRoot = normKey(entry.path) === normKey(state.rootPath || "");
  const items = [
    { id: "new-file", label: "New File Here…" },
    { id: "new-folder", label: "New Folder Here…" },
    null,
    { id: "rename", label: "Rename…" },
  ];
  if (!isRoot) items.push(null, { id: "delete", label: "Delete" });
  items.push(null, { id: "copy-path", label: "Copy Path" });

  let picked = null;
  try {
    picked = await menu.popup(items, { x, y });
  } catch (err) {
    toast(formatError(err), true);
    return;
  }
  if (!picked) return;

  try {
    if (picked === "new-file") {
      await newFileFlow(baseDir);
    } else if (picked === "new-folder") {
      await newFolderFlow(baseDir);
    } else if (picked === "rename") {
      if (!(await confirmUnsavedAction())) return;
      const name = await showPrompt("Rename to", entry.name);
      if (!name || name === entry.name) return;
      const res = await invoke("rename_path", { path: entry.path, new_name: name });
      if (state.currentFile?.path && normKey(state.currentFile.path) === normKey(entry.path)) {
        await openFile(res.path);
      }
      await refreshTree();
    } else if (picked === "delete") {
      const answer = await showChoiceModal({
        title: "Delete",
        message: `Delete "${entry.name}"? This cannot be undone.`,
        choices: [
          { label: "Cancel", value: "cancel", autofocus: true },
          { label: "Delete", value: "delete", primary: true },
        ],
      });
      if (answer !== "delete") return;
      await invoke("delete_path", { path: entry.path });
      await refreshTree();
    } else if (picked === "copy-path") {
      await clipboard.writeText(entry.path);
    }
  } catch (err) {
    toast(formatError(err), true);
  }
}

// ---------------- Single-file editor ----------------
function syncNativeMenuState() {
  const hasFile = Boolean(state.currentFile);
  menu.setEnabled("save", hasFile).catch(() => {});
  menu.setEnabled("save-as", hasFile).catch(() => {});
  menu.setEnabled("close-file", hasFile).catch(() => {});
  menu.setChecked("toggle-wrap", state.wordWrap).catch(() => {});
  menu.setChecked("toggle-minimap", state.minimapOn).catch(() => {});
  menu.setChecked("zen", state.zenMode).catch(() => {});
}

function updateWindowTitle() {
  const cur = state.currentFile;
  const dirty = cur?.dirty ? "• " : "";
  const name = cur ? cur.name : "mini-VS";
  const title = cur ? `${dirty}${name} - mini-VS` : "mini-VS";
  document.title = title;
  currentWin.setTitle(title).catch(() => {});
  $("status-file").textContent = cur ? (cur.path || cur.name) + (cur.dirty ? " (unsaved)" : "") : "No file open";
  syncNativeMenuState();
}

function showWelcomeIfNeeded() {
  const hasModel = Boolean(state.currentFile);
  $("welcome").classList.toggle("hidden", hasModel);
  $("editor-host").classList.toggle("hidden", !hasModel);
}

function promptUnsavedChoice(fileName) {
  return showChoiceModal({
    title: "Unsaved Changes",
    message: `"${fileName}" has unsaved changes.`,
    choices: [
      { label: "Cancel", value: "cancel", autofocus: true },
      { label: "Don't Save", value: "discard" },
      { label: "Save", value: "save", primary: true },
    ],
  });
}

async function confirmUnsavedAction() {
  const cur = state.currentFile;
  if (!cur || !cur.dirty) return true;
  const choice = await promptUnsavedChoice(cur.name);
  if (choice === "save") return saveCurrent();
  if (choice === "discard") {
    cur.savedVersionId = cur.model.getAlternativeVersionId();
    cur.dirty = false;
    updateWindowTitle();
    return true;
  }
  return false;
}

async function openFile(path, line = null, column = 1) {
  if (state.currentFile?.path && normKey(state.currentFile.path) === normKey(path)) {
    editor.focus();
    if (line != null) revealAt(line, column);
    return true;
  }
  try {
    if (!(await confirmUnsavedAction())) return false;
    const info = await invoke("read_file", { path });
    if (state.currentFile?.model && !state.currentFile.model.isDisposed()) {
      state.currentFile.model.dispose();
    }
    const language = langForPath(info.path);
    const model = monaco.editor.createModel(info.content, language, monaco.Uri.file(info.path));
    const cur = {
      path: info.path,
      name: info.name,
      mtime: info.mtime,
      model,
      savedVersionId: model.getAlternativeVersionId(),
      dirty: false,
      language,
      isUntitled: false,
    };
    model.onDidChangeContent(() => {
      const dirty = model.getAlternativeVersionId() !== cur.savedVersionId;
      if (dirty !== cur.dirty) {
        cur.dirty = dirty;
        updateWindowTitle();
        renderTree();
      }
    });
    state.currentFile = cur;
    editor.setModel(model);
    showWelcomeIfNeeded();
    updateWindowTitle();
    $("status-lang").textContent = LANG_LABEL[language] || language;
    editor.focus();
    if (line != null) revealAt(line, column);
    renderTree();
    setStatus(`Opened ${info.name}`);
    return true;
  } catch (err) {
    toast(`Open failed: ${formatError(err)}`, true);
    return false;
  }
}

function revealAt(line, column) {
  editor.revealLineInCenter(line);
  editor.setPosition({ lineNumber: line, column: column || 1 });
  editor.focus();
}

async function closeCurrentFile() {
  if (!(await confirmUnsavedAction())) return false;
  if (state.currentFile?.model && !state.currentFile.model.isDisposed()) state.currentFile.model.dispose();
  state.currentFile = null;
  editor.setModel(null);
  showWelcomeIfNeeded();
  updateWindowTitle();
  $("status-lang").textContent = "Plain Text";
  renderTree();
  return true;
}

async function saveCurrent(force = false) {
  const cur = state.currentFile;
  if (!cur) return false;
  if (cur.isUntitled) return saveAsCurrent();
  if (!cur.dirty && !force) { setStatus("No changes to save"); return true; }
  try {
    const res = await invoke("write_file", {
      path: cur.path,
      content: cur.model.getValue(),
      expected_mtime: cur.mtime,
      force: Boolean(force),
    });
    cur.mtime = res.mtime;
    cur.savedVersionId = cur.model.getAlternativeVersionId();
    cur.dirty = false;
    updateWindowTitle();
    setStatus(`Saved ${cur.name}`);
    return true;
  } catch (err) {
    const msg = formatError(err);
    if (msg.includes("CONFLICT:")) {
      const answer = await showChoiceModal({
        title: "File Changed on Disk",
        message: `${cur.name} changed on disk since it was opened. Overwrite the disk version?`,
        choices: [
          { label: "Cancel", value: "cancel", autofocus: true },
          { label: "Overwrite", value: "overwrite", primary: true },
        ],
      });
      if (answer === "overwrite") return saveCurrent(true);
      return false;
    }
    toast(`Save failed: ${msg}`, true);
    return false;
  }
}

async function saveAsCurrent() {
  const cur = state.currentFile;
  if (!cur) return false;
  try {
    const defaultPath = cur.path || (state.rootPath ? `${state.rootPath}\\untitled.py` : undefined);
    const chosen = await dialogs.saveFile({ title: "Save As", defaultPath });
    if (!chosen) return false;
    await invoke("allow_paths", { paths: [chosen] });
    const res = await invoke("write_file", { path: chosen, content: cur.model.getValue(), force: true });
    cur.path = res.path || chosen;
    cur.name = baseName(cur.path);
    cur.mtime = res.mtime;
    cur.isUntitled = false;
    cur.savedVersionId = cur.model.getAlternativeVersionId();
    cur.dirty = false;
    updateWindowTitle();
    await refreshTree();
    setStatus(`Saved to ${cur.path}`);
    return true;
  } catch (err) {
    toast(`Save As failed: ${formatError(err)}`, true);
    return false;
  }
}

async function openFolderFlow(openFirst = true) {
  try {
    const dir = await dialogs.pickDirectory({ title: "Open Folder" });
    if (!dir) return;
    await setWorkspace(dir);
    if (openFirst && !state.currentFile) {
      const all = await invoke("list_all_files", { path: state.rootPath, max_files: 100 });
      const first = all.find((p) => p.endsWith(".py")) || all[0];
      if (first) await openFile(first);
    }
  } catch (err) {
    toast(`Open Folder failed: ${formatError(err)}`, true);
  }
}

async function openFileFlow() {
  try {
    const file = await dialogs.openFile({ title: "Open File" });
    if (!file) return;
    await invoke("allow_paths", { paths: [file] });
    await openFile(file);
  } catch (err) {
    toast(`Open File failed: ${formatError(err)}`, true);
  }
}

function toggleWordWrap() {
  state.wordWrap = !state.wordWrap;
  editor.updateOptions({ wordWrap: state.wordWrap ? "on" : "off" });
  syncNativeMenuState();
}

function toggleMinimap() {
  state.minimapOn = !state.minimapOn;
  editor.updateOptions({ minimap: { enabled: state.minimapOn } });
  syncNativeMenuState();
}

function toggleZenMode() {
  state.zenMode = !state.zenMode;
  document.querySelector(".status-bar").classList.toggle("hidden", state.zenMode);
  $("sidebar").classList.toggle("hidden", state.zenMode);
  syncNativeMenuState();
}

async function requestAppQuit() {
  if (!(await confirmUnsavedAction())) return false;
  await currentWin.close({ force: true });
  return true;
}

const MENU_ACTIONS = {
  "open-file": () => openFileFlow(),
  "open-folder": () => openFolderFlow(true),
  "new-file": () => newFileFlow(),
  "new-folder": () => newFolderFlow(),
  save: () => saveCurrent(),
  "save-as": () => saveAsCurrent(),
  "close-file": () => closeCurrentFile(),
  "quit-app": () => requestAppQuit(),
  undo: () => editor.trigger("menu", "undo", null),
  redo: () => editor.trigger("menu", "redo", null),
  find: () => editor.getAction("actions.find")?.run(),
  "toggle-wrap": () => toggleWordWrap(),
  "toggle-minimap": () => toggleMinimap(),
  zen: () => toggleZenMode(),
  "check-updates": () => updater.openWindow(),
  about: () => showChoiceModal({
    title: "About mini-VS",
    message: `mini-VS ${state.appVersion || "0.1.0"} — file tree editor built with pywing ${state.pywingVersion || "0.1.2"} and Monaco.`,
    choices: [{ label: "OK", value: "ok", primary: true, autofocus: true }],
  }),
};

// ---------------- Quick Open & Command Palette ----------------
const PALETTE_COMMANDS = [
  { title: "Open File…", sub: "Ctrl+O", run: () => openFileFlow() },
  { title: "Open Folder…", sub: "Ctrl+Shift+O", run: () => openFolderFlow(true) },
  { title: "New File in Workspace…", sub: "", run: () => newFileFlow() },
  { title: "New Folder in Workspace…", sub: "", run: () => newFolderFlow() },
  { title: "Save", sub: "Ctrl+S", run: () => saveCurrent() },
  { title: "Save As…", sub: "Ctrl+Shift+S", run: () => saveAsCurrent() },
  { title: "Find in Current File", sub: "Ctrl+F", run: () => runFindInEditor() },
  { title: "Toggle Word Wrap", sub: "Alt+Z", run: () => toggleWordWrap() },
  { title: "Toggle Minimap", sub: "", run: () => toggleMinimap() },
  { title: "Toggle Zen Mode", sub: "F11", run: () => toggleZenMode() },
  { title: "Close Current File", sub: "Ctrl+W", run: () => closeCurrentFile() },
  { title: "Check for Updates…", sub: "", run: () => updater.openWindow() },
  { title: "Quit mini-VS", sub: "Ctrl+Q", run: () => requestAppQuit() },
];

function runFindInEditor() {
  editor.focus();
  const action = editor.getAction("actions.find");
  if (action) action.run();
}

function fuzzyScore(query, text) {
  const q = query.toLowerCase().trim();
  const t = text.toLowerCase();
  if (!q) return 1;
  const direct = t.indexOf(q);
  if (direct >= 0) return 1000 - direct - t.length * 0.05;
  let qi = 0;
  for (let i = 0; i < t.length && qi < q.length; i++) if (t[i] === q[qi]) qi++;
  return qi === q.length ? 500 - t.length * 0.05 : -1;
}

let quickFiltered = [];
let quickIndex = 0;

async function openQuickOpen(commandMode = false) {
  if (!commandMode && !state.allFilesLoaded) await refreshQuickFiles();
  const input = $("quick-open-input");
  input.value = commandMode ? ">" : "";
  input.placeholder = "Type file name to open (type > for commands)";
  $("quick-open").classList.remove("hidden");
  renderQuick();
  setTimeout(() => {
    input.focus();
    const pos = input.value.length;
    input.setSelectionRange(pos, pos);
  }, 10);
}

async function refreshQuickFiles() {
  if (!state.rootPath) {
    state.allFiles = [];
    state.allFilesLoaded = true;
    return;
  }
  try {
    state.allFiles = await invoke("list_all_files", { path: state.rootPath, max_files: 5000 });
  } catch {
    state.allFiles = [];
  }
  state.allFilesLoaded = true;
}
state.allFiles = [];
state.allFilesLoaded = false;

function closeQuickOpen() {
  $("quick-open").classList.add("hidden");
  editor.focus();
}

function renderQuick() {
  const raw = $("quick-open-input").value;
  const isCmd = raw.startsWith(">");
  const q = isCmd ? raw.slice(1).trim() : raw.trim();
  if (isCmd) {
    quickFiltered = PALETTE_COMMANDS
      .filter((c) => fuzzyScore(q, c.title) >= 0)
      .map((c) => ({ name: c.title, sub: c.sub, run: c.run }));
  } else if (!state.rootPath) {
    quickFiltered = [{ name: "Open a folder to search files…", sub: "Ctrl+Shift+O", run: () => openFolderFlow(false) }];
  } else {
    quickFiltered = state.allFiles
      .map((f) => ({ f, score: fuzzyScore(q, baseName(f)) + fuzzyScore(q, f) * 0.2 }))
      .filter((x) => x.score >= 0)
      .sort((a, b) => b.score - a.score)
      .slice(0, 80)
      .map(({ f }) => ({ name: baseName(f), sub: f, run: () => openFile(f) }));
  }
  quickIndex = 0;
  const list = $("quick-open-list");
  list.innerHTML = "";
  if (quickFiltered.length === 0) {
    const empty = document.createElement("div");
    empty.className = "quick-item";
    empty.textContent = "No matching items";
    list.appendChild(empty);
    return;
  }
  quickFiltered.forEach((item, idx) => {
    const row = document.createElement("div");
    row.className = "quick-item" + (idx === 0 ? " active" : "");
    const n = document.createElement("div");
    n.className = "q-name";
    n.textContent = item.name;
    row.appendChild(n);
    if (item.sub) {
      const s = document.createElement("div");
      s.className = "q-sub";
      s.textContent = item.sub;
      row.appendChild(s);
    }
    row.onclick = () => { closeQuickOpen(); item.run(); };
    list.appendChild(row);
  });
}

function moveQuick(delta) {
  if (!quickFiltered.length) return;
  quickIndex = (quickIndex + delta + quickFiltered.length) % quickFiltered.length;
  [...$("quick-open-list").children].forEach((el, i) => el.classList.toggle("active", i === quickIndex));
}

function execQuick() {
  const item = quickFiltered[quickIndex];
  if (!item) return;
  closeQuickOpen();
  item.run();
}

const quickInput = $("quick-open-input");
quickInput.addEventListener("input", renderQuick);
quickInput.addEventListener("keydown", (e) => {
  e.stopPropagation();
  if (e.key === "ArrowDown") { e.preventDefault(); moveQuick(1); }
  else if (e.key === "ArrowUp") { e.preventDefault(); moveQuick(-1); }
  else if (e.key === "Enter") { e.preventDefault(); execQuick(); }
  else if (e.key === "Escape") { e.preventDefault(); closeQuickOpen(); }
});
$("quick-open").addEventListener("mousedown", (e) => { if (e.target.id === "quick-open") closeQuickOpen(); });

// pywing 0.1.1 disables WebView2 browser accelerators by default outside debug mode;
// handle app shortcuts once in capture phase without manual print/reload hacks.
function handleDesktopShortcut(e) {
  if (e.key === "Escape" && !$("quick-open").classList.contains("hidden")) {
    e.preventDefault();
    e.stopPropagation();
    closeQuickOpen();
    return;
  }
  const ctrl = e.ctrlKey || e.metaKey;
  const key = e.key.toLowerCase();
  if (!ctrl && e.altKey && !e.shiftKey && key === "z") {
    e.preventDefault(); e.stopPropagation();
    toggleWordWrap();
    return;
  }
  if (!ctrl && e.key !== "F11") return;

  if (ctrl && e.shiftKey && key === "p") {
    e.preventDefault(); e.stopPropagation();
    openQuickOpen(true);
  } else if (ctrl && !e.shiftKey && key === "p") {
    e.preventDefault(); e.stopPropagation();
    openQuickOpen(false);
  } else if (ctrl && !e.shiftKey && key === "f") {
    e.preventDefault(); e.stopPropagation();
    runFindInEditor();
  } else if (ctrl && !e.shiftKey && key === "s") {
    e.preventDefault(); e.stopPropagation();
    saveCurrent();
  } else if (ctrl && e.shiftKey && key === "s") {
    e.preventDefault(); e.stopPropagation();
    saveAsCurrent();
  } else if (ctrl && e.shiftKey && key === "o") {
    e.preventDefault(); e.stopPropagation();
    openFolderFlow(true);
  } else if (ctrl && !e.shiftKey && key === "o") {
    e.preventDefault(); e.stopPropagation();
    openFileFlow();
  } else if (ctrl && !e.shiftKey && key === "w") {
    e.preventDefault(); e.stopPropagation();
    closeCurrentFile();
  } else if (ctrl && !e.shiftKey && key === "q") {
    e.preventDefault(); e.stopPropagation();
    requestAppQuit();
  } else if (e.key === "F11") {
    e.preventDefault(); e.stopPropagation();
    toggleZenMode();
  }
}
window.addEventListener("keydown", handleDesktopShortcut, true);

MENU_ACTIONS.commands = () => openQuickOpen(true);
MENU_ACTIONS["quick-open"] = () => openQuickOpen(false);

editor.onDidChangeCursorPosition((ev) => {
  $("status-pos").textContent = `Ln ${ev.position.lineNumber}, Col ${ev.position.column}`;
});

$("btn-open-folder").onclick = () => openFolderFlow(true);
$("welcome-open-folder").onclick = () => openFolderFlow(true);
$("welcome-open-file").onclick = () => openFileFlow();
$("btn-new-file").onclick = () => newFileFlow();
$("btn-new-folder").onclick = () => newFolderFlow();
$("btn-refresh-tree").onclick = () => refreshTree();

async function boot() {
  showWelcomeIfNeeded();
  try {
    await whenBridgeReady(15000);
    state.bridgeReady = true;
    setStatus("Ready");
    const info = await invoke("app_info", {});
    state.pywingVersion = info.pywing;
    state.appVersion = info.version || "0.1.0";
    $("welcome-meta").textContent = `pywing ${info.pywing} · Python ${info.python} · ${info.os}${info.frozen ? " (packaged)" : " (dev)"}`;
    syncNativeMenuState();

    window.__minivs = { state, openFile, saveCurrent, setWorkspace, invoke, editor, requestAppQuit };

    let closePromptOpen = false;
    await listen("close-requested", (event) => {
      if (!state.currentFile?.dirty) return; // clean: bridge auto-confirms close
      event.preventDefault(); // synchronous: keep window open for our HTML modal
      if (closePromptOpen) return;
      closePromptOpen = true;
      requestAppQuit()
        .catch((err) => toast(formatError(err), true))
        .finally(() => { closePromptOpen = false; });
    });

    await listen("mini-menu", (ev) => {
      const fn = MENU_ACTIONS[ev?.payload?.action];
      if (fn) {
        try { fn(); } catch (err) { toast(formatError(err), true); }
      }
    });

    // Auto-refresh the file tree on filesystem events from watchdog.
    let refreshTimer = null;
    await listen("mini-fs-changed", () => {
      clearTimeout(refreshTimer);
      refreshTimer = setTimeout(() => refreshTree(), 150);
    });

    try {
      const start = await invoke("startup_target", {});
      if (start?.kind === "dir") {
        await setWorkspace(start.path);
        const all = await invoke("list_all_files", { path: start.path, max_files: 300 });
        const first = all.find((p) => p.endsWith(".py")) || all[0];
        if (first) await openFile(first);
      } else if (start?.kind === "file") {
        try { await setWorkspace(start.parent); } catch {}
        await openFile(start.path);
      } else {
        const last = localStorage.getItem("minivs:workspace");
        if (last) {
          try { await setWorkspace(last); } catch { localStorage.removeItem("minivs:workspace"); }
        }
      }
    } catch (err) {
      console.warn("startup skipped", err);
    }
  } catch (err) {
    setStatus("Bridge error");
    $("welcome-meta").textContent = `Bridge error: ${formatError(err)}`;
  }
}

boot();
