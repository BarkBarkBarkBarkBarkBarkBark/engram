import ast
from collections.abc import Mapping
from typing import TypedDict

VERSION = "ast-mechanisms-v4"
_V1 = "ast-mechanisms-v1"
_V2 = "ast-mechanisms-v2"
_V3 = "ast-mechanisms-v3"
API_OBSERVATIONS = {
    "deserialize_json": "Uses a recognized API to deserialize JSON.",
    "serialize_json": "Uses a recognized API to serialize JSON.",
    "read_stored_text": "Uses a read-shaped API to read stored text.",
    "replace_stored_text": "Uses a write-shaped API to replace stored text.",
    "open_append_mode": "Uses a literal mode to open in append mode.",
    "interpolate_text": "Uses an interpolated string to format text by interpolation.",
}
URL_OBSERVATIONS = {
    "rewrite_url_from_capture": "Rewrite an HTTP URL using a regex capture index.",
    "assemble_url_from_parts": "Assemble an HTTP URL from supplied input components.",
}
LOOKUP_OBSERVATIONS = {
    "walk_dotted_key": "Follow a dotted key by nested lookup through successive object components.",
    "substitute_capture_lookup": "Replace placeholder text with a lookup keyed by a regex capture.",
    "test_grid_occupancy": "Test grid bounds and reject an occupied cell at the checked indices.",
}
OBSERVATIONS = {
    "iterate": "Iterates in a loop.",
    "branch": "Uses a conditional branch.",
    "return_value": "Returns a value.",
    "await_result": "Awaits an asynchronous result.",
    "yield_value": "Yields a value to an iterator consumer.",
    "raise_error": "Raises an exception.",
    "increment_one": "Uses an increment-by-one expression.",
    "add_update": "Uses an addition update.",
    "multiply_update": "Uses a multiplication update.",
    "remainder": "Uses a remainder operator.",
    "divide": "Uses a division operator.",
    **API_OBSERVATIONS,
    **URL_OBSERVATIONS,
    **LOOKUP_OBSERVATIONS,
}
CONTEXT = {"iterate", "branch", "return_value"}


class Descriptor(TypedDict):
    version: str
    description: str
    features: dict[str, list[int]]


def describe(features: dict[str, list[int]]) -> Descriptor:
    ordered = {name: sorted(set(lines)) for name, lines in sorted(features.items())}
    return {
        "version": VERSION,
        "description": " ".join(OBSERVATIONS[name] for name in ordered),
        "features": ordered,
    }


def similarity(left: Mapping[str, object], right: Mapping[str, object]) -> tuple[float | None, list[str]]:
    version = left.get("version")
    if version not in (VERSION, _V1, _V2, _V3) or version != right.get("version"):
        raise ValueError("Functional descriptor versions must be supported and match.")

    def features(descriptor: Mapping[str, object]) -> set[str]:
        supported = descriptor.get("features")
        if (not isinstance(supported, dict) or set(supported) - OBSERVATIONS.keys()
                or (version == _V1 and API_OBSERVATIONS.keys() & supported.keys())
                or (version in (_V1, _V2) and URL_OBSERVATIONS.keys() & supported.keys())
                or (version != VERSION and LOOKUP_OBSERVATIONS.keys() & supported.keys())):
            raise ValueError(f"Invalid functional evidence for {version}.")
        return set(supported)

    left_features, right_features = features(left), features(right)
    shared = left_features & right_features
    if not (left_features - CONTEXT) or not (right_features - CONTEXT):
        return None, sorted(shared)
    if not shared - CONTEXT:
        return 0.0, sorted(shared)
    def weight(items: set[str]) -> int:
        return sum(1 if name in CONTEXT else 3 for name in items)

    return weight(shared) / weight(left_features | right_features), sorted(shared)


def compare_manifest(manifest: object, left_id: str, right_id: str) -> dict[str, object]:
    graph = manifest.get("graph") if isinstance(manifest, dict) else None
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    if not isinstance(nodes, list):
        raise ValueError("The manifest does not contain a reviewed graph inventory.")
    indexed = {node["id"]: node for node in nodes if isinstance(node, dict) and isinstance(node.get("id"), str)}
    if left_id not in indexed or right_id not in indexed:
        raise ValueError("Both node IDs must exist in the manifest.")
    left = indexed[left_id].get("functional_descriptor")
    right = indexed[right_id].get("functional_descriptor")
    score, shared = similarity(left, right) if isinstance(left, dict) and isinstance(right, dict) else (None, [])
    return {
        "status": "SCORED" if score is not None else "INSUFFICIENT_EVIDENCE",
        "version": left.get("version") if isinstance(left, dict) and isinstance(right, dict) else VERSION,
        "left": left_id,
        "right": right_id,
        "score": score,
        "shared_features": shared,
    }


_JSON_CALLS = {"loads": "deserialize_json", "dumps": "serialize_json"}
_PATH_CALLS = {"read_text": "read_stored_text", "write_text": "replace_stored_text"}
_APPEND_MODES = {"a", "at", "ab", "a+", "a+t", "at+", "a+b", "ab+"}


def _python_call_feature(call: ast.Call, json_bindings: Mapping[str, str], builtin_open: bool) -> str | None:
    target = call.func
    mode_index = 0
    if isinstance(target, ast.Name):
        if target.id in json_bindings:
            return _JSON_CALLS.get(json_bindings[target.id])
        if target.id != "open" or not builtin_open:
            return None
        mode_index = 1
    elif isinstance(target, ast.Attribute):
        if isinstance(target.value, ast.Name) and json_bindings.get(target.value.id) == "json":
            return _JSON_CALLS.get(target.attr)
        if target.attr in _PATH_CALLS:
            return _PATH_CALLS[target.attr]
        if target.attr != "open":
            return None
    else:
        return None

    mode = next((kw.value for kw in call.keywords if kw.arg == "mode"), None)
    if mode is None and len(call.args) > mode_index:
        if any(isinstance(arg, ast.Starred) for arg in call.args[:mode_index + 1]):
            return None
        mode = call.args[mode_index]
    if isinstance(mode, ast.Constant) and isinstance(mode.value, str) and mode.value in _APPEND_MODES:
        return "open_append_mode"
    return None


def python_function_features(
    body: list[ast.stmt], json_bindings: Mapping[str, str], *, builtin_open: bool,
    source_identifiers: set[str] | None = None,
) -> dict[str, list[int]]:
    evidence: dict[str, list[int]] = {}
    pending: list[tuple[ast.AST, bool]] = [(statement, True) for statement in reversed(body)]
    while pending:
        node, in_function_scope = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        if source_identifiers is not None:
            if isinstance(node, ast.Name):
                source_identifiers.add(node.id)
            elif isinstance(node, ast.Attribute):
                source_identifiers.add(node.attr)
        child_scope = in_function_scope and not isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp))
        pending.extend((child, child_scope) for child in reversed(list(ast.iter_child_nodes(node))))
        feature = None
        if isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
            feature = "iterate"
        elif isinstance(node, (ast.If, ast.IfExp, ast.Match)):
            feature = "branch"
        elif isinstance(node, ast.Return) and node.value is not None:
            feature = "return_value"
        elif isinstance(node, ast.Await):
            feature = "await_result"
        elif isinstance(node, (ast.Yield, ast.YieldFrom)) and node.value is not None:
            feature = "yield_value"
        elif isinstance(node, ast.Raise):
            feature = "raise_error"
        elif isinstance(node, ast.JoinedStr) and any(isinstance(part, ast.FormattedValue) for part in node.values):
            feature = "interpolate_text"
        elif isinstance(node, ast.Call) and in_function_scope:
            feature = _python_call_feature(node, json_bindings, builtin_open)
        elif isinstance(node, ast.AugAssign):
            if isinstance(node.op, ast.Add):
                literal_one = isinstance(node.value, ast.Constant) and type(node.value.value) is int and node.value.value == 1
                feature = "increment_one" if literal_one else "add_update"
            elif isinstance(node.op, ast.Mult):
                feature = "multiply_update"
            elif isinstance(node.op, ast.Mod):
                feature = "remainder"
            elif isinstance(node.op, (ast.Div, ast.FloorDiv)):
                feature = "divide"
        elif isinstance(node, ast.BinOp):
            if isinstance(node.op, ast.Mod):
                feature = "remainder"
            elif isinstance(node.op, (ast.Div, ast.FloorDiv)):
                feature = "divide"
        if feature and isinstance(node, (ast.stmt, ast.expr)):
            evidence.setdefault(feature, []).append(node.lineno)
    return evidence
