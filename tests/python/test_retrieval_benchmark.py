import json
from pathlib import Path

import pytest

from engram.retrieval import (
    Document, Hit, Retriever, exact, fuse_candidate_ranks, identifier_lexical, lexical, rerank_by_evidence,
    source_identifier_lexical,
)


def test_independently_labeled_synthetic_baseline():
    fixture = json.loads((Path(__file__).parents[1] / "fixtures" / "retrieval_labels.json").read_text(encoding="utf-8"))
    documents = [Document(**row) for row in fixture["documents"]]
    strategies: dict[str, Retriever] = {"identifier": exact, "lexical": lexical, "semantic": lexical}
    results = {}
    for case in fixture["cases"]:
        strategy = strategies[case["kind"]]
        hits = strategy(case["query"], documents, limit=5)
        actual = {hit.document.id for hit in hits}
        expected = set(case["relevant"])
        results[case["query"]] = (actual & expected, actual - expected, expected - actual)
        if not expected:
            assert hits == [], f"Expected abstention for {case['query']}"
    assert results["decode_frame"] == ({"decoder"}, set(), set())
    assert results["jobs/retry.ts"] == ({"backoff"}, set(), set())
    assert results["TCP socket"] == ({"sender"}, {"decoder"}, set())
    assert results["transmit binary data to a remote process"] == (set(), set(), {"sender", "upload"})
    true_positive, false_positive, missed = (sum(len(row[i]) for row in results.values()) for i in range(3))
    print(f"Synthetic baseline at 5: {true_positive} labeled hits, {false_positive} false leads, {missed} missed labels.")


def test_identifier_lexical_matches_split_identifiers_and_abstains_without_evidence():
    docs = [
        Document("canonical", "parseHTTPResponse", "client/ingest.ts"),
        Document("secondary", "extract", "client/legacy.py", "Read an HTTP response."),
        Document("related", "format_response", "client/output.py"),
        Document("other", "open_log", "logging/input.py"),
    ]
    assert [hit.document.id for hit in identifier_lexical("parse http response", docs, limit=3)] == [
        "canonical", "secondary", "related",
    ]
    assert identifier_lexical("write to an archive", docs, limit=5) == []


def test_evidence_reranking_boosts_the_shortlist_without_discarding_unknowns():
    unknown = Document("unknown", "openConfig", "browser.ts", mechanisms=frozenset({"branch"}))
    partial = Document("partial", "restoreText", "storage.ts", mechanisms=frozenset({"read_stored_text"}))
    full = Document("full", "restoreObject", "storage.ts",
                    mechanisms=frozenset({"read_stored_text", "deserialize_json"}))
    shortlist = [Hit(unknown, 3.0), Hit(partial, 2.8), Hit(full, 2.4)]
    hints = {"deserialize_json", "read_stored_text", "branch"}
    assert [hit.document.id for hit in rerank_by_evidence(shortlist, hints, limit=3)] == [
        "full", "partial", "unknown",
    ]
    assert rerank_by_evidence(shortlist, {"branch"}, limit=2) == shortlist[:2]
    assert rerank_by_evidence(shortlist[:2], hints, limit=5, require_evidence=True) == []
    assert [hit.document.id for hit in rerank_by_evidence(shortlist, hints, limit=5, require_evidence=True)] == [
        "full",
    ]
    assert rerank_by_evidence(shortlist, {"branch"}, limit=5, require_evidence=True) == []
    with pytest.raises(ValueError, match="unknown_feature"):
        rerank_by_evidence(shortlist, {"unknown_feature"}, limit=5)


def test_source_channel_recovers_body_matches_and_agreement_can_abstain():
    docs = [
        Document("ordinary", "paint", "geometry.ts", source_identifiers=("fillColor", "outline")),
        Document("evidence", "drawOutline", "render.py", source_identifiers=("setOutline",)),
        Document("name_only", "outline", "sample.py"),
    ]
    name = identifier_lexical("outline", docs, limit=3)
    body = source_identifier_lexical("outline", docs, limit=3)
    assert "ordinary" not in {hit.document.id for hit in name}
    assert [hit.document.id for hit in fuse_candidate_ranks(name, body, limit=3)][0] == "evidence"
    assert {hit.document.id for hit in fuse_candidate_ranks(name, body, limit=3)} == {
        "ordinary", "evidence", "name_only",
    }
    assert [hit.document.id for hit in fuse_candidate_ranks(name, body, limit=3, min_channels=2)] == ["evidence"]
    assert fuse_candidate_ranks(name, [], limit=3, min_channels=2) == []
