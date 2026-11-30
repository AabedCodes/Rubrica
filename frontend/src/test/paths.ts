/**
 * A `file:` URL as a filesystem path, without @types/node's fileURLToPath.
 *
 * On Windows, `new URL("file:///C:/x").pathname` is "/C:/x", which no tool can
 * open; drop the slash before a drive letter. Percent-escapes (spaces in
 * "Rubrica 2" style folder names) are decoded. Found by E on #17.
 */
export function fileUrlToPath(url: URL): string {
  const path = decodeURIComponent(url.pathname);
  return /^\/[A-Za-z]:\//.test(path) ? path.slice(1) : path;
}
