export type SourceState = "complete" | "stale" | "incomplete";

export function searchStatus(state: SourceState, count: number, exact = false) {
  if (state === "stale") return "STALE";
  if (state !== "complete") return "INCOMPLETE";
  return count > 0 ? "RELATED_ONLY" : exact ? "NO_MATCH" : "INCOMPLETE";
}

export function validUuid(value: string | null): value is string {
  return value !== null && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value);
}

export function sourceUrl(repositoryUrl: string, revision: string, path: string, start: number, end: number): string | null {
  let url: URL;
  try {
    url = new URL(repositoryUrl);
  } catch {
    return null;
  }
  if (url.protocol !== "https:" || url.hostname !== "github.com" ||
      url.username || url.password || url.search || url.hash ||
      !/^[0-9a-f]{40}$/i.test(revision) ||
      path.split("/").some(part => !part || part === "." || part === "..")) return null;
  const encodedPath = path.split("/").map(encodeURIComponent).join("/");
  return `${url.origin}${url.pathname.replace(/\/$/, "")}/blob/${revision}/${encodedPath}#L${start}-L${end}`;
}
