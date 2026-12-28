import assert from "node:assert/strict";
import test from "node:test";
import { searchStatus, sourceUrl, validUuid } from "../../apps/web/lib/contract";

test("lexical matches are leads, not verified implementations", () => {
  assert.equal(searchStatus("complete", 1), "RELATED_ONLY");
  assert.equal(searchStatus("complete", 0), "INCOMPLETE");
  assert.equal(searchStatus("complete", 0, true), "NO_MATCH");
});

test("citations point to a pinned GitHub revision and reject unsafe paths", () => {
  const revision = "a".repeat(40);
  assert.equal(sourceUrl("https://github.com/a/b", revision, "src/file name.py", 2, 4), `https://github.com/a/b/blob/${revision}/src/file%20name.py#L2-L4`);
  assert.equal(sourceUrl("https://github.com/a/b", revision, "../secret", 1, 1), null);
  assert.equal(sourceUrl("https://example.com/a/b", revision, "file.py", 1, 1), null);
});

test("incomplete or stale sources never imply absence", () => {
  assert.equal(searchStatus("incomplete", 0), "INCOMPLETE");
  assert.equal(searchStatus("stale", 2), "STALE");
});

test("scope identifiers must be UUIDs", () => {
  assert.equal(validUuid("00000000-0000-0000-0000-000000000001"), true);
  assert.equal(validUuid("not-a-uuid"), false);
});
