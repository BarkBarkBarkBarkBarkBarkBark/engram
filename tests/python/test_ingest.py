import json
import subprocess

import pytest

from engram import ingest
from engram.structural_graph import build_graph, python_structure


def _commit(repo):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], stderr=subprocess.DEVNULL).decode().strip()

    git("init")
    (repo / "app.py").write_text("def example():\n    return 'synthetic text'\n", encoding="utf-8")
    (repo / "view.ts").write_text("export function example() {}\n", encoding="utf-8")
    (repo / ".env.py").write_text("do not scan\n", encoding="utf-8")
    git("add", "--", ".env.py", "app.py", "view.ts")
    git("-c", "user.name=Engram test", "-c", "user.email=test@example.invalid", "commit", "-m", "fixture")
    return git("rev-parse", "HEAD")


def test_dry_run_uses_the_commit_and_never_puts_source_text_in_the_manifest(tmp_path, monkeypatch):
    repo = tmp_path / "source"
    repo.mkdir()
    revision = _commit(repo)
    (repo / "app.py").write_text("dirty worktree\n", encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    which = ingest.shutil.which
    monkeypatch.setattr(ingest.shutil, "which", lambda name: "gitleaks" if name == "gitleaks" else which(name))

    def scanner(_exe, directory):
        candidates = sorted(path.read_bytes() for path in directory.iterdir())
        assert candidates == [b"def example():\n    return 'synthetic text'\n", b"export function example() {}\n"]
        return True

    monkeypatch.setattr(ingest, "_scan", scanner)
    ingest.dry_run(repo, revision, manifest, "gitleaks")
    contents = manifest.read_text(encoding="utf-8")
    data = json.loads(contents)
    assert data["status"] == "REVIEW_REQUIRED"
    assert data["candidate_files"] == {".py": 1, ".ts": 1}
    assert data["excluded_files"] == {"excluded_path": 1}
    assert data["files"][0]["symbols"] == [
        {"name": "example", "kind": "function", "start_line": 1, "end_line": 2}
    ]
    assert data["files"][1]["symbols"] == [
        {"name": "example", "kind": "function", "start_line": 1, "end_line": 1}
    ]
    assert len(data["graph"]["edges"]["structural"]) == 2
    assert "synthetic text" not in contents and "dirty worktree" not in contents


def test_blocked_scan_never_extracts_symbols_or_lists_candidate_paths(tmp_path, monkeypatch):
    repo = tmp_path / "source"
    repo.mkdir()
    revision = _commit(repo)
    monkeypatch.setattr(ingest.shutil, "which", lambda _: "gitleaks")
    monkeypatch.setattr(ingest, "_scan", lambda *_: False)
    manifest = tmp_path / "manifest.json"
    data = ingest.dry_run(repo, revision, manifest, "gitleaks")
    assert data["status"] == "BLOCKED_SECRET_SCAN"
    assert data["files"] == []
    assert data["upload_performed"] is False
    assert "graph" not in data


def test_missing_scanner_fails_without_writing_manifest(tmp_path, monkeypatch):
    repo = tmp_path / "source"
    repo.mkdir()
    revision = _commit(repo)
    monkeypatch.setattr(ingest.shutil, "which", lambda _: None)
    manifest = tmp_path / "manifest.json"
    with pytest.raises(ValueError, match="Gitleaks was not found"):
        ingest.dry_run(repo, revision, manifest, "gitleaks")
    assert not manifest.exists()


def test_body_identifiers_are_opt_in_and_skip_literals_and_nested_functions(tmp_path):
    source = (
        "def outer(record):\n"
        "    def helper():\n"
        "        return ignored()\n"
        "    return record.total + len('literalBody')\n"
    )
    default, _ = python_structure(source)
    enriched, _ = python_structure(source, include_source_identifiers=True)
    by_name = {symbol["name"]: symbol for symbol in enriched}
    assert "source_identifiers" not in default[0]
    assert by_name["outer"]["source_identifiers"] == ["len", "record", "total"]
    assert by_name["helper"]["source_identifiers"] == ["ignored"]

    script = tmp_path / "source.ts"
    script.write_text(
        "export function outer(record: Model) {\n"
        "  const helper = () => ignored();\n"
        "  return (record as OtherModel).total + 'literalBody';\n"
        "}\n", encoding="utf-8",
    )
    (result,) = ingest._typescript_structure([script], include_source_identifiers=True)
    by_name = {symbol["name"]: symbol for symbol in result["symbols"]}
    assert by_name["outer"]["source_identifiers"] == ["helper", "record", "total"]
    assert by_name["helper"]["source_identifiers"] == ["ignored"]


def test_typescript_parser_extracts_tsx_without_import_resolution_and_marks_invalid_files(tmp_path):
    component = tmp_path / "0.tsx"
    component.write_text(
        'import { Button } from "./not-present";\n'
        'export interface Props { label: string }\n'
        'export const Panel = ({ label }: Props) => (\n'
        '  <Button>{label}</Button>\n'
        ');\n'
        'class Helper {\n'
        '  run() { return 1; }\n'
        '}\n'
        'Panel({ label: "example" });\n'
        'function invoke(Panel: () => void) { Panel(); }\n',
        encoding="utf-8",
    )
    invalid = tmp_path / "1.ts"
    invalid.write_text("export function missing(\n", encoding="utf-8")
    parsed, unparsed = ingest._typescript_structure([component, invalid])
    assert parsed == {
        "symbols": [
            {"name": "Props", "kind": "interface", "start_line": 2, "end_line": 2},
            {"name": "Panel", "kind": "function", "start_line": 3, "end_line": 5, "functional_evidence": {"return_value": [3]}},
            {"name": "Helper", "kind": "class", "start_line": 6, "end_line": 8},
            {"name": "run", "kind": "method", "start_line": 7, "end_line": 7, "functional_evidence": {"return_value": [7]}},
            {"name": "invoke", "kind": "function", "start_line": 10, "end_line": 10, "functional_evidence": {}},
        ],
        "references": [
            {"kind": "imports", "reference": "./not-present", "line": 1, "target_symbol": None},
            {"kind": "calls", "reference": "Panel", "line": 9, "target_symbol": 1},
            {"kind": "calls", "reference": "Panel", "line": 10, "target_symbol": None},
        ],
    }
    assert unparsed == {"parse_status": "unparsed"}


def test_graph_resolves_only_unique_snapshot_targets_and_retains_unresolved_calls():
    files = {
        "pkg/main.py": python_structure("from .helper import run\nimport external\nrun()\n"),
        "pkg/helper.py": python_structure("def run(): pass\n"),
        "ui/index.ts": ([], [
            {"kind": "imports", "reference": "./component", "line": 1, "target_symbol": None},
            {"kind": "imports", "reference": "./component.tsx", "line": 2, "target_symbol": None},
        ]),
        "ui/component.ts": ([], []),
        "ui/component.tsx": ([], []),
    }
    graph = build_graph("revision", files)
    assert graph == build_graph("revision", files)
    edges = graph["edges"]
    assert edges["functional_similarity"] == edges["semantic_association"] == []
    assert [(edge["kind"], edge["target"]) for edge in edges["structural"]] == [
        ("imports", "revision:file:pkg/helper.py"),
        ("defines", "revision:symbol:pkg/helper.py:0"),
        ("imports", "revision:file:ui/component.tsx"),
    ]
    assert [(entry["reference"], entry["reason"]) for entry in graph["unresolved"]] == [
        ("external", "not_resolved"), ("run", "not_resolved"), ("./component", "ambiguous_snapshot_path")
    ]
