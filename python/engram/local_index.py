import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from engram.ingest import _exclude, _git
from engram.retrieval import Document, Retriever, exact, fuse_candidate_ranks, identifier_lexical, source_identifier_lexical

MAX_FETCH_BYTES = 128 * 1024
_COMMIT = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
_DIGEST = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class SymbolEntry:
    id: str
    name: str
    path: str
    start_line: int
    end_line: int
    description: str
    identifiers: tuple[str, ...]

    def citation(self, repository: str, revision: str) -> dict:
        return {
            "repository": repository, "revision": revision, "symbol_id": self.id, "symbol": self.name,
            "path": self.path, "start_line": self.start_line, "end_line": self.end_line,
        }


class LocalRepository:
    def __init__(self, name: str, checkout: Path, manifest: Path):
        data = json.loads(manifest.read_bytes())
        if not isinstance(data, dict) or data.get("status") != "REVIEW_REQUIRED" or data.get("upload_performed") is not False:
            raise ValueError(f"{name}: require a completed local review manifest.")
        revision = data.get("revision")
        if not isinstance(revision, str) or not _COMMIT.fullmatch(revision):
            raise ValueError(f"{name}: invalid pinned commit.")
        if _git(checkout, "rev-parse", "--show-prefix").strip():
            raise ValueError(f"{name}: checkout must be a Git repository root.")
        if _git(checkout, "rev-parse", "--verify", f"{revision}^{{commit}}").decode("ascii").strip() != revision:
            raise ValueError(f"{name}: pinned commit unavailable.")
        graph = data.get("graph")
        if not isinstance(graph, dict) or graph.get("version") != 1 or graph.get("revision") != revision:
            raise ValueError(f"{name}: missing or incompatible structural graph.")
        self.name = name
        self.checkout = checkout
        self.revision = revision
        self.manifest_modified = datetime.fromtimestamp(manifest.stat().st_mtime, timezone.utc).isoformat()
        self.files: dict[str, tuple[str, int]] = {}
        self.symbols: dict[str, SymbolEntry] = {}
        self.file_ids: dict[str, str] = {}
        self.file_paths: dict[str, str] = {}
        self.structural: list[dict] = []
        self.unresolved: list[dict] = []
        for item in data["files"]:
            path, digest, size = item["path"], item["sha256"], item["bytes"]
            clean = PurePosixPath(path)
            if (not path or clean.is_absolute() or clean.as_posix() != path or "\\" in path
                    or not _DIGEST.fullmatch(digest) or type(size) is not int or size < 0
                    or _exclude(clean, b"100644", b"blob", size) or path in self.files):
                raise ValueError(f"{name}: invalid file inventory.")
            if "parse_status" not in item:
                self.files[path] = (digest, size)
        node_ids: set[str] = set()
        for node in graph["nodes"]:
            node_id, path = node["id"], node["path"]
            if not isinstance(node_id, str) or node_id in node_ids:
                raise ValueError(f"{name}: invalid or duplicate graph node.")
            node_ids.add(node_id)
            if node["kind"] == "file":
                self.file_paths[node_id] = path
                if path in self.files:
                    self.file_ids[path] = node_id
                continue
            start, end = node["start_line"], node["end_line"]
            if path not in self.files or type(start) is not int or type(end) is not int or not 1 <= start <= end:
                raise ValueError(f"{name}: symbol lacks valid source provenance.")
            identifiers = node.get("source_identifiers", [])
            if not isinstance(identifiers, list) or not all(isinstance(value, str) for value in identifiers):
                raise ValueError(f"{name}: invalid source identifiers.")
            self.symbols[node_id] = SymbolEntry(
                node_id, node["name"], path, start, end,
                node.get("functional_descriptor", {}).get("description", ""), tuple(identifiers),
            )
        for edge in graph["edges"]["structural"]:
            if edge["kind"] in {"imports", "calls", "defines"} and edge["source"] in node_ids and edge["target"] in node_ids:
                self.structural.append(edge)
        for reference in graph["unresolved"]:
            if reference["kind"] in {"imports", "calls"} and reference["source"] in node_ids:
                self.unresolved.append(reference)

    def source(self, symbol: SymbolEntry, start: int | None = None, end: int | None = None) -> dict:
        start = symbol.start_line if start is None else start
        end = symbol.end_line if end is None else end
        if not symbol.start_line <= start <= end <= symbol.end_line:
            raise ValueError("Requested lines must be within the indexed symbol.")
        entry = _git(self.checkout, "ls-tree", "-l", "-z", self.revision, "--", f":(literal){symbol.path}")
        if entry.count(b"\0") != 1 or not entry.endswith(b"\0"):
            raise ValueError("Pinned file is unavailable.")
        metadata, raw_path = entry[:-1].split(b"\t", 1)
        mode, kind, oid, raw_size = metadata.split()
        digest, expected_size = self.files[symbol.path]
        if (raw_path.decode("utf-8") != symbol.path or not raw_size.isdigit() or int(raw_size) != expected_size
                or _exclude(PurePosixPath(symbol.path), mode, kind, expected_size)):
            raise ValueError("Pinned file is not the indexed regular source file.")
        blob = _git(self.checkout, "cat-file", "blob", oid.decode("ascii"))
        if len(blob) != expected_size or hashlib.sha256(blob).hexdigest() != digest:
            raise ValueError("Pinned source differs from the review manifest.")
        text = blob.decode("utf-8-sig")
        boundary = r"\r\n|[\n\r]" if symbol.path.endswith(".py") else r"\r\n|[\n\r\u2028\u2029]"
        offsets = [0, *(match.end() for match in re.finditer(boundary, text))]
        if end > len(offsets) or offsets[end - 1] == len(text):
            raise ValueError("Indexed line range is not present in the pinned file.")
        selected = text[offsets[start - 1]:offsets[end] if end < len(offsets) else len(text)]
        if len(selected.encode("utf-8")) > MAX_FETCH_BYTES:
            raise ValueError("Source response exceeds the local limit; request a narrower line range.")
        return {
            **symbol.citation(self.name, self.revision), "start_line": start, "end_line": end,
            "file_sha256": digest, "source": selected,
        }

    def status(self) -> dict:
        try:
            head = _git(self.checkout, "rev-parse", "--verify", "HEAD").decode("ascii").strip()
        except ValueError:
            head = None
        return {
            "repository": self.name, "revision": self.revision, "checkout_head": head,
            "freshness": "unknown" if head is None else ("current" if head == self.revision else "pinned_older_or_different"),
            "manifest_modified_at": self.manifest_modified, "symbols": len(self.symbols),
            "body_identifiers": any(symbol.identifiers for symbol in self.symbols.values()),
        }

    def related(self, symbol: SymbolEntry, limit: int) -> dict:
        if not 1 <= limit <= 100:
            raise ValueError("Relationship limit must be between 1 and 100.")
        file_id = self.file_ids[symbol.path]

        def endpoint(node_id):
            entry = self.symbols.get(node_id)
            if entry is not None:
                return {"scope": "symbol", **entry.citation(self.name, self.revision)}
            return {"scope": "file", "path": self.file_paths[node_id]}

        edges = [
            {
                "kind": edge["kind"], "source": endpoint(edge["source"]), "target": endpoint(edge["target"]),
                "evidence": edge["evidence"], "resolution": edge["resolution"],
            }
            for edge in self.structural
            if edge["kind"] != "defines"
            and (edge["source"] in (symbol.id, file_id) or edge["target"] in (symbol.id, file_id))
        ]
        unresolved = [
            {key: reference[key] for key in ("kind", "reference", "evidence", "reason")}
            for reference in self.unresolved if reference["source"] == file_id
        ]
        return {
            **symbol.citation(self.name, self.revision),
            "scope_note": "File-scoped references are not attributed to the requested function.",
            "structural": edges[:limit], "structural_total": len(edges),
            "unresolved": unresolved[:limit], "unresolved_total": len(unresolved),
        }


class LocalIndex:
    def __init__(self, config: Path, semantic: Retriever | None = None):
        data = json.loads(config.read_bytes())
        self.repositories: dict[str, LocalRepository] = {}
        for entry in data["repositories"]:
            name = entry["name"]
            if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", name) or name in self.repositories:
                raise ValueError("Repository names must be safe and unique.")
            self.repositories[name] = LocalRepository(
                name, (config.parent / entry["checkout"]).resolve(), (config.parent / entry["manifest"]).resolve(),
            )
        if not self.repositories:
            raise ValueError("Configure at least one explicitly approved repository.")
        self.semantic = semantic

    def repository(self, name: str) -> LocalRepository:
        if name not in self.repositories:
            raise ValueError("Repository is not configured in this local index.")
        return self.repositories[name]

    def symbol(self, name: str, symbol_id: str) -> tuple[LocalRepository, SymbolEntry]:
        repo = self.repository(name)
        if symbol_id not in repo.symbols:
            raise ValueError("Symbol is not indexed in the requested repository.")
        return repo, repo.symbols[symbol_id]

    def search(self, query: str, repository: str | None, limit: int) -> dict:
        if not query.strip() or len(query) > 512 or not 1 <= limit <= 20:
            raise ValueError("Enter a nonblank query of at most 512 characters and a limit of 1 to 20.")
        repositories = [self.repository(repository)] if repository is not None else list(self.repositories.values())
        docs: list[Document] = []
        locations: dict[str, tuple[LocalRepository, SymbolEntry]] = {}
        for repo in repositories:
            for entry in repo.symbols.values():
                doc_id = f"{repo.name}:{entry.id}"
                locations[doc_id] = (repo, entry)
                docs.append(Document(doc_id, entry.name, entry.path, entry.description, source_identifiers=entry.identifiers))
        direct = exact(query, docs, limit=limit)
        if direct:
            results = []
            for hit in direct:
                repo, entry = locations[hit.document.id]
                repo.source(entry, entry.start_line, entry.start_line)
                results.append({**entry.citation(repo.name, repo.revision), "match": "verified_direct_match"})
            return {"status": "verified_direct_match", "strategy": "exact_identifier_or_path", "results": results}
        if self.semantic is not None:
            ranked = self.semantic(query, docs, limit=limit)
            strategy = "local_semantic"
        else:
            lexical = identifier_lexical(query, docs, limit=20)
            body = source_identifier_lexical(query, docs, limit=20)
            ranked = fuse_candidate_ranks(lexical, body, limit=limit)
            strategy = "lexical_rank_fusion"
        return {
            "status": "potentially_related" if ranked else "insufficient_evidence",
            "strategy": strategy,
            "results": [
                {**entry.citation(repo.name, repo.revision), "match": "potentially_related", "rank_score": hit.score,
                 "description": entry.description}
                for hit in ranked for repo, entry in [locations[hit.document.id]]
            ],
        }
