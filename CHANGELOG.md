# Changelog

## 0.1.2

- Adopt pywing 0.1.3 typed IPC and typed events: file open/save commands use validated Pydantic models, and menu/file-tree events use `typed_event` with generated TypeScript clients (`pyw types`).
- Types are auto-regenerated during `pyw dev` and `pyw build`, and checked in CI with `pyw types --check` and `tsc`.

## 0.1.1

- Verified automatic in-place update from mini-VS 0.1.0 using the built-in pywing update window over GitHub Releases.
- Improved About dialog to show the mini-VS application version.

## 0.1.0

- Initial mini-VS release built on pywing 0.1.2 with signed automatic updates and the built-in Sparkle-style update window.
- File tree, safe file writes, native menus, and unsaved-close confirmation powered by pywing built-ins (`fs`, `menu`, `close-requested`) and `@pywing/api` 0.1.2.
