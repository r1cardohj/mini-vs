import { api, events } from "./generated/pywing";

export function readFileTyped(path: string) {
  return api.readFile({ path });
}

export function writeFileTyped(
  path: string,
  content: string,
  expectedMtime?: number | null,
  force?: boolean
) {
  return api.writeFile({
    path,
    content,
    expected_mtime: expectedMtime ?? null,
    force: Boolean(force),
  });
}

export function onMiniMenu(handler: (action: string) => void) {
  return events.miniMenu.on((payload) => handler(payload.action));
}

export function onMiniFsChanged(handler: (root: string) => void) {
  return events.miniFsChanged.on((payload) => handler(payload.root));
}
