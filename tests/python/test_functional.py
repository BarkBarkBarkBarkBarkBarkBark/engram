import json
from pathlib import Path

import pytest

from engram.functional import compare_manifest, describe, similarity
from engram.ingest import _typescript_structure
from engram.retrieval import Document, lexical
from engram.structural_graph import build_graph, python_structure


def test_hand_labeled_cross_language_functional_pairs(tmp_path):
    fixture = json.loads((Path(__file__).parents[1] / "fixtures" / "functional_pairs.json").read_text(encoding="utf-8"))
    pairs = fixture["pairs"]
    sources = []
    for index, pair in enumerate(pairs):
        path = tmp_path / f"{index}.ts"
        path.write_text(pair["typescript"], encoding="utf-8")
        sources.append(path)
    parsed = _typescript_structure(sources)

    scores = []
    for pair, right in zip(pairs, parsed):
        left, _ = python_structure(pair["python"])
        score, _ = similarity(describe(left[0]["functional_evidence"]), describe(right["symbols"][0]["functional_evidence"]))
        scores.append((pair["split"], pair["similar"], score))

    calibration = [(expected, score) for split, expected, score in scores if split == "calibration"]
    held_out = [(expected, score) for split, expected, score in scores if split == "held_out"]
    candidates = {score for _, score in calibration if score is not None and score > 0}
    threshold = min(candidates, key=lambda t: (sum((score is not None and score >= t) != expected
                                                    for expected, score in calibration), -t))
    predicted = [score is not None and score >= threshold for _, score in held_out]
    assert predicted == [expected for expected, _ in held_out]
    assert any(score is None for expected, score in held_out if not expected)
    print(f"Functional pairs: {len(calibration)} calibration, {len(held_out)} held out, "
          f"{sum(predicted)} held-out positives, 0 false positives (synthetic threshold {threshold:.2f}).")


def test_descriptor_is_source_backed_and_does_not_inherit_nested_function_behavior():
    structure = python_structure(
        "def billing_report(value):\n"
        "    def helper():\n"
        "        raise ValueError()\n"
        "    return value % 10\n"
    )
    graph = build_graph("revision", {"project/billing.py": structure})
    _, outer, inner = graph["nodes"]
    assert outer["functional_descriptor"]["features"] == {"remainder": [4], "return_value": [4]}
    assert "billing" not in outer["functional_descriptor"]["description"]
    assert inner["functional_descriptor"]["features"] == {"raise_error": [3]}
    assert compare_manifest({"graph": graph}, outer["id"], inner["id"])["score"] == 0
    assert compare_manifest({"graph": graph}, graph["nodes"][0]["id"], inner["id"])["status"] == "INSUFFICIENT_EVIDENCE"


def test_behavior_queries_rank_relevant_functions_and_abstain(tmp_path):
    fixture = json.loads((Path(__file__).parents[1] / "fixtures" / "functional_retrieval_labels.json")
                         .read_text(encoding="utf-8"))
    candidates = fixture["candidates"]
    sources = []
    for candidate in candidates:
        if candidate["language"] == "typescript":
            path = tmp_path / f"{candidate['id']}.ts"
            path.write_text(candidate["source"], encoding="utf-8")
            sources.append(path)
    parsed = iter(_typescript_structure(sources))
    control, enriched = [], []
    new_features = {"deserialize_json", "serialize_json", "read_stored_text", "replace_stored_text",
                    "open_append_mode", "interpolate_text"}
    for candidate in candidates:
        symbols = (python_structure(candidate["source"])[0] if candidate["language"] == "python"
                   else next(parsed)["symbols"])
        features = symbols[0]["functional_evidence"]
        doc_id = candidate["id"]
        control.append(Document(doc_id, "run", "fixture", describe(
            {name: lines for name, lines in features.items() if name not in new_features})["description"]))
        enriched.append(Document(doc_id, "run", "fixture", describe(features)["description"]))

    recalls, reciprocal_ranks = [], []
    for case in fixture["queries"]:
        relevant = set(case["relevant"])
        assert lexical(case["query"], control, limit=5) == []
        hits = [hit.document.id for hit in lexical(case["query"], enriched, limit=5)]
        assert set(hits) == relevant, case["query"]
        if relevant:
            recalls.append(len(set(hits) & relevant) / len(relevant))
            reciprocal_ranks.append(next(1 / i for i, hit in enumerate(hits, 1) if hit in relevant))
    print(f"Functional retrieval: {len(candidates)} candidates, {len(recalls)} answerable queries, "
          f"Recall@5={sum(recalls) / len(recalls):.2f}, MRR@5={sum(reciprocal_ranks) / len(recalls):.2f}, "
          "1 empty result (synthetic only).")


def test_python_observations_cite_calls_and_do_not_use_local_overrides():
    symbols, _ = python_structure(
        "import json\n"
        "def run(path, rows):\n"
        "    with path.open(mode='ab') as stream:\n"
        "        stream.write(json.dumps(rows))\n"
        "    return [json.loads(row) for json, row in rows]\n"
    )
    assert symbols[0]["functional_evidence"] == {
        "open_append_mode": [3], "serialize_json": [4], "return_value": [5],
    }


def test_legacy_descriptors_can_be_compared_but_not_mixed():
    legacy = {**describe({"remainder": [1]}), "version": "ast-mechanisms-v1"}
    assert similarity(legacy, legacy) == (1.0, ["remainder"])
    v2 = {**describe({"deserialize_json": [1]}), "version": "ast-mechanisms-v2"}
    assert similarity(v2, v2) == (1.0, ["deserialize_json"])
    invalid_v2 = {**describe({"assemble_url_from_parts": [1]}), "version": "ast-mechanisms-v2"}
    with pytest.raises(ValueError, match="Invalid functional evidence"):
        similarity(invalid_v2, invalid_v2)
    with pytest.raises(ValueError, match="versions"):
        similarity(legacy, describe({"remainder": [1]}))


def test_url_retrieval_distinguishes_capture_from_component_inputs(tmp_path):
    fixture = json.loads((Path(__file__).parents[1] / "fixtures" / "url_retrieval_labels.json")
                         .read_text(encoding="utf-8"))
    sources = []
    for candidate_id, source in fixture["candidates"]:
        path = tmp_path / f"{candidate_id}.ts"
        path.write_text(source, encoding="utf-8")
        sources.append(path)
    evidence = {path.stem: data["symbols"][0]["functional_evidence"]
                for path, data in zip(sources, _typescript_structure(sources), strict=True)}
    assert evidence["ticket_rewriter"]["rewrite_url_from_capture"] == [4]
    assert evidence["component_builder"]["assemble_url_from_parts"] == [4]
    docs = [Document(name, "run", "fixture", describe(features)["description"])
            for name, features in evidence.items()]
    for case in fixture["queries"]:
        hits = lexical(case["query"], docs, limit=5)
        assert {hit.document.id for hit in hits} == set(case["relevant"]), case["query"]


def test_lookup_retrieval_distinguishes_dotted_paths_substitution_and_grid_bounds(tmp_path):
    fixture = json.loads((Path(__file__).parents[1] / "fixtures" / "lookup_retrieval_labels.json")
                         .read_text(encoding="utf-8"))
    sources = []
    for candidate_id, source in fixture["candidates"]:
        path = tmp_path / f"{candidate_id}.ts"
        path.write_text(source, encoding="utf-8")
        sources.append(path)
    evidence = {path.stem: data["symbols"][0]["functional_evidence"]
                for path, data in zip(sources, _typescript_structure(sources), strict=True)}
    assert describe(evidence["nested"])["features"]["walk_dotted_key"] == [3]
    assert describe(evidence["substitute"])["features"]["substitute_capture_lookup"] == [2]
    assert describe(evidence["collision"])["features"]["test_grid_occupancy"] == [4, 5]
    docs = [Document(name, "run", "fixture", describe(features)["description"])
            for name, features in evidence.items()]
    for case in fixture["queries"]:
        hits = lexical(case["query"], docs, limit=5)
        assert {hit.document.id for hit in hits} == set(case["relevant"]), case["query"]
