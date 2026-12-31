import hashlib
import json
import os
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import TypedDict

from engram.structural_graph import Reference, Symbol, build_graph, python_structure

CODE_SUFFIXES = {".py", ".ts", ".tsx"}
EXCLUDED_DIRS = {"node_modules", "vendor", "vendored", "dist", "build", "generated", "__pycache__", "secrets", "credentials"}
MAX_FILE_BYTES = 1024 * 1024
MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024


def _git(repo: Path, *args: str) -> bytes:
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1", GIT_OPTIONAL_LOCKS="0")
    result = subprocess.run(
        ["git", "-C", str(repo), "--no-pager", *args],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, timeout=30, check=False,
    )
    if result.returncode:
        raise ValueError(f"Git {args[0]} failed (exit {result.returncode}); no upload was attempted.")
    return result.stdout


def _exclude(path: PurePosixPath, mode: bytes, kind: bytes, size: int) -> str | None:
    if kind != b"blob" or mode not in (b"100644", b"100755"):
        return "non_regular"
    parts = [part.lower() for part in path.parts]
    if any(part.startswith(".") or part in EXCLUDED_DIRS for part in parts):
        return "excluded_path"
    name = path.name.lower()
    if re.search(r"(^|[._-])(env|credentials?|secrets?|private[._-]?keys?)([._-]|$)", name):
        return "excluded_path"
    if path.suffix not in CODE_SUFFIXES or name.endswith((".d.ts", ".generated.ts", ".generated.tsx", "_pb2.py")):
        return "unsupported_or_generated"
    if size > MAX_FILE_BYTES:
        return "oversized"
    return None


def _scan(scanner: str, staged: Path) -> bool:
    env = {name: value for name, value in os.environ.items() if not name.startswith("GITLEAKS_")}
    result = subprocess.run(
        [scanner, "dir", "--redact=100", "--ignore-gitleaks-allow", "--no-banner",
         "--exit-code=23", "--max-decode-depth=2", "--timeout=90", str(staged)],
        cwd=staged, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120, check=False,
    )
    if result.returncode == 23:
        return False
    if result.returncode:
        raise ValueError(f"Gitleaks did not complete successfully (exit {result.returncode}).")
    return True


class TypeScriptStructure(TypedDict, total=False):
    symbols: list[Symbol]
    references: list[Reference]
    parse_status: str


def _typescript_structure(files: list[Path], *, include_source_identifiers: bool = False) -> list[TypeScriptStructure]:
    if not files:
        return []
    node = shutil.which("node")
    if not node:
        raise ValueError("Node.js is required to parse TypeScript. Run npm ci from the Engram checkout.")
    env = {name: value for name, value in os.environ.items() if name not in ("NODE_OPTIONS", "NODE_PATH")}
    command = [node, str(Path(__file__).with_name("typescript_symbols.cjs"))]
    if include_source_identifiers:
        command.append("--source-identifiers")
    result = subprocess.run(
        command,
        input=json.dumps([str(file) for file in files]), encoding="utf-8",
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, timeout=90, check=False,
    )
    if result.returncode:
        raise ValueError("TypeScript extraction failed. Run npm ci from the Engram checkout and retry.")
    try:
        rows = json.loads(result.stdout)
    except ValueError as exc:
        raise ValueError("TypeScript extraction returned invalid output.") from exc
    if not isinstance(rows, list) or len(rows) != len(files) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("TypeScript extraction returned incomplete results.")
    return rows


def dry_run(
    repo: Path, revision: str, manifest: Path, scanner: str, *, include_source_identifiers: bool = False,
) -> dict[str, object]:
    if not re.fullmatch(r"[a-fA-F0-9]{40}|[a-fA-F0-9]{64}", revision):
        raise ValueError("Provide the full Git commit hash, not a branch or tag.")
    if _git(repo, "rev-parse", "--show-prefix").strip():
        raise ValueError("Select the root of the Git repository.")
    resolved = _git(repo, "rev-parse", "--verify", f"{revision}^{{commit}}").decode("ascii").strip()
    if resolved != revision.lower():
        raise ValueError("The supplied hash does not identify a commit directly.")
    if manifest.resolve().is_relative_to(repo.resolve()):
        raise ValueError("Write the manifest outside the source repository.")
    if manifest.exists():
        raise ValueError("The manifest already exists. Choose a new path.")
    executable = shutil.which(scanner)
    if not executable:
        raise ValueError("Gitleaks was not found. Install it or pass --gitleaks with the executable path.")
    scanner_path = str(Path(executable).resolve())

    tree = _git(repo, "ls-tree", "-r", "-l", "-z", resolved)
    files = []
    exclusions: Counter[str] = Counter()
    stats: Counter[str] = Counter()
    blocked = False
    total_bytes = 0
    with TemporaryDirectory(prefix="engram-scan-") as directory:
        staged = Path(directory)
        for entry in tree.split(b"\0"):
            if not entry:
                continue
            metadata, name = entry.split(b"\t", maxsplit=1)
            mode, kind, oid, raw_size = metadata.split()
            try:
                path = PurePosixPath(name.decode("utf-8"))
            except UnicodeDecodeError:
                exclusions["non_utf8_path"] += 1
                continue
            size = int(raw_size) if raw_size != b"-" else 0
            reason = _exclude(path, mode, kind, size)
            if reason:
                exclusions[reason] += 1
                continue
            data = _git(repo, "cat-file", "blob", oid.decode("ascii"))
            try:
                data.decode("utf-8-sig")
            except UnicodeDecodeError:
                exclusions["non_utf8"] += 1
                continue
            if b"\0" in data or data.startswith(b"version https://git-lfs.github.com/spec/v1\n"):
                exclusions["binary_or_lfs_pointer"] += 1
                continue
            total_bytes += len(data)
            if total_bytes > MAX_SNAPSHOT_BYTES:
                raise ValueError("Candidate source exceeds the dry-run size limit.")
            # Use generated filenames so repository paths cannot escape the scanner directory or affect its config.
            scan_path = staged / f"{len(files)}{path.suffix}"
            scan_path.write_bytes(data)
            files.append((path, scan_path, hashlib.sha256(data).hexdigest(), len(data)))
            stats[path.suffix] += 1

        blocked = bool(files) and not _scan(scanner_path, staged)
        inventory = []
        graph_files: dict[str, tuple[list[Symbol], list[Reference]]] = {}
        if not blocked:
            typescript = iter(_typescript_structure(
                [scan_path for path, scan_path, _, _ in files if path.suffix != ".py"],
                include_source_identifiers=include_source_identifiers,
            ))
            for path, scan_path, digest, size in files:
                location = path.as_posix()
                item: dict[str, object] = {"path": location, "sha256": digest, "bytes": size}
                symbols, references = [], []
                if path.suffix == ".py":
                    try:
                        symbols, references = python_structure(
                            scan_path.read_text(encoding="utf-8-sig"),
                            include_source_identifiers=include_source_identifiers,
                        )
                    except (SyntaxError, RecursionError):
                        item["parse_status"] = "unparsed"
                else:
                    extracted = next(typescript)
                    if "parse_status" in extracted:
                        item["parse_status"] = extracted["parse_status"]
                    symbols, references = extracted.get("symbols", []), extracted.get("references", [])
                if "parse_status" not in item:
                    item["symbols"] = [{key: value for key, value in symbol.items()
                                        if key not in ("functional_evidence", "source_identifiers")}
                                       for symbol in symbols]
                inventory.append(item)
                graph_files[location] = symbols, references

    result: dict[str, object] = {
        "revision": resolved,
        "status": "BLOCKED_SECRET_SCAN" if blocked else ("REVIEW_REQUIRED" if files else "NO_CANDIDATES"),
        "upload_performed": False,
        "candidate_files": dict(stats),
        "candidate_bytes": total_bytes,
        "excluded_files": dict(exclusions),
        "files": inventory,
    }
    if not blocked and graph_files:
        result["graph"] = build_graph(resolved, graph_files)
    with manifest.open("x", encoding="utf-8") as output:
        json.dump(result, output, indent=2)
        output.write("\n")
    return result
