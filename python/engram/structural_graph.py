import ast
import posixpath
import symtable
from collections import Counter
from pathlib import PurePosixPath
from typing import Literal, TypedDict

from engram.functional import describe, python_function_features


class SymbolLocation(TypedDict):
    name: str
    kind: str
    start_line: int
    end_line: int | None


class Symbol(SymbolLocation, total=False):
    functional_evidence: dict[str, list[int]]
    source_identifiers: list[str]


class Reference(TypedDict):
    kind: Literal["imports", "calls"]
    reference: str
    line: int
    target_symbol: int | None


def _python_reference(node: ast.expr) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return "<expression>"
    return ".".join([node.id, *reversed(parts)])


def python_structure(text: str, *, include_source_identifiers: bool = False) -> tuple[list[Symbol], list[Reference]]:
    tree = ast.parse(text)
    nodes = list(ast.walk(tree))
    module = symtable.symtable(text, "<source>", "exec")
    scopes: dict[tuple[str, int], list[symtable.SymbolTable]] = {}
    pending = module.get_children()
    rebound_globals = set()
    while pending:
        scope = pending.pop()
        scopes.setdefault((scope.get_name(), scope.get_lineno()), []).append(scope)
        rebound_globals.update(symbol.get_name() for symbol in scope.get_symbols()
                               if symbol.is_declared_global() and (symbol.is_assigned() or symbol.is_imported()))
        pending.extend(scope.get_children())
    imports = Counter(alias.asname or alias.name.split(".")[0] for alias in nodes if isinstance(alias, ast.alias))
    module_symbols = {symbol.get_name(): symbol for symbol in module.get_symbols()}
    json_bindings = {}
    if not imports["*"]:
        for statement in tree.body:
            if isinstance(statement, ast.Import):
                candidates = [(alias.asname or alias.name, "json") for alias in statement.names if alias.name == "json"]
            elif isinstance(statement, ast.ImportFrom) and statement.level == 0 and statement.module == "json":
                candidates = [(alias.asname or alias.name, alias.name) for alias in statement.names
                              if alias.name in ("loads", "dumps")]
            else:
                continue
            for name, operation in candidates:
                if imports[name] == 1 and not module_symbols[name].is_assigned() and name not in rebound_globals:
                    json_bindings[name] = operation
    open_symbol = module_symbols.get("open")
    builtin_open = not (imports["*"] or "open" in rebound_globals or (
        open_symbol and (open_symbol.is_assigned() or open_symbol.is_imported())
    ))

    symbols: list[Symbol] = []
    references: list[Reference] = []
    for node in nodes:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            symbol: Symbol = {
                "name": node.name,
                "kind": "class" if isinstance(node, ast.ClassDef) else "function",
                "start_line": node.lineno,
                "end_line": node.end_lineno,
            }
            if not isinstance(node, ast.ClassDef):
                identifiers: set[str] | None = set() if include_source_identifiers else None
                matching_scopes = scopes.get((node.name, node.lineno), [])
                globals_in_scope = {binding.get_name() for binding in matching_scopes[0].get_symbols()
                                    if binding.is_global()} if len(matching_scopes) == 1 else set()
                symbol["functional_evidence"] = python_function_features(
                    node.body, {name: op for name, op in json_bindings.items() if name in globals_in_scope},
                    builtin_open=builtin_open and "open" in globals_in_scope,
                    source_identifiers=identifiers,
                )
                if identifiers is not None:
                    symbol["source_identifiers"] = sorted(identifiers)
            symbols.append(symbol)
        elif isinstance(node, ast.Import):
            references.extend({"kind": "imports", "reference": alias.name, "line": node.lineno, "target_symbol": None}
                              for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            references.append({"kind": "imports", "reference": "." * node.level + (node.module or ""),
                               "line": node.lineno, "target_symbol": None})
        elif isinstance(node, ast.Call):
            references.append({"kind": "calls", "reference": _python_reference(node.func),
                               "line": node.lineno, "target_symbol": None})
    return symbols, references


def _import_candidates(path: str, reference: str) -> list[str]:
    parent = PurePosixPath(path).parent
    if path.endswith(".py"):
        level = len(reference) - len(reference.lstrip("."))
        if not level or level > len(parent.parts) + 1:
            return []
        enclosing = parent.parts[:len(parent.parts) - level + 1]
        module = reference[level:]
        base = PurePosixPath(*enclosing, *module.split("."))
        return [f"{base}.py", f"{base}/__init__.py"] if module else [(base / "__init__.py").as_posix()]
    if not reference.startswith(("./", "../")) or "\\" in reference:
        return []
    base = posixpath.normpath(posixpath.join(parent.as_posix(), reference))
    if base == ".." or base.startswith("../"):
        return []
    if base.endswith((".ts", ".tsx")):
        return [base]
    return [f"{base}.ts", f"{base}.tsx", f"{base}/index.ts", f"{base}/index.tsx"]


def build_graph(revision: str, files: dict[str, tuple[list[Symbol], list[Reference]]]) -> dict[str, object]:
    nodes: list[dict[str, object]] = []
    structural: list[dict[str, object]] = []
    unresolved: list[dict[str, object]] = []
    file_ids = {path: f"{revision}:file:{path}" for path in files}
    for path, (symbols, references) in files.items():
        file_id = file_ids[path]
        nodes.append({"id": file_id, "kind": "file", "path": path})
        symbol_ids = [f"{revision}:symbol:{path}:{index}" for index in range(len(symbols))]
        method = "python_ast" if path.endswith(".py") else "typescript_compiler"
        for symbol_id, symbol in zip(symbol_ids, symbols):
            node: dict[str, object] = {"id": symbol_id, "path": path, **symbol}
            node.pop("functional_evidence", None)
            if "functional_evidence" in symbol:
                node["functional_descriptor"] = describe(symbol["functional_evidence"])
            nodes.append(node)
            structural.append({"kind": "defines", "source": file_id, "target": symbol_id,
                               "evidence": {"path": path, "line": symbol["start_line"], "method": method}})
        for reference in references:
            kind = reference["kind"]
            label = reference["reference"]
            relation: dict[str, object] = {
                "kind": kind, "source": file_id, "reference": label,
                "evidence": {"path": path, "line": reference["line"], "method": method},
            }
            target_index = reference["target_symbol"]
            if target_index is not None:
                structural.append({**relation, "target": symbol_ids[target_index], "resolution": "immutable_local_binding"})
                continue
            matches = [file_ids[candidate] for candidate in _import_candidates(path, label)
                       if candidate in file_ids] if kind == "imports" else []
            if len(matches) == 1:
                structural.append({**relation, "target": matches[0], "resolution": "snapshot_relative_path"})
            else:
                unresolved.append({**relation, "reason": "ambiguous_snapshot_path" if matches else "not_resolved"})
    return {
        "version": 1,
        "revision": revision,
        "nodes": nodes,
        "edges": {"structural": structural, "functional_similarity": [], "semantic_association": []},
        "unresolved": unresolved,
    }
