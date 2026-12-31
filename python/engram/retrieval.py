import re
from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass
from math import log1p
from typing import Protocol, Sequence

from engram.functional import CONTEXT, OBSERVATIONS


@dataclass(frozen=True)
class Document:
    id: str
    name: str
    path: str
    description: str = ""
    mechanisms: frozenset[str] = frozenset()
    source_identifiers: tuple[str, ...] = ()


@dataclass(frozen=True)
class Hit:
    document: Document
    score: float


class Retriever(Protocol):
    def __call__(self, query: str, documents: Sequence[Document], *, limit: int) -> list[Hit]: ...


def exact(query: str, documents: Sequence[Document], *, limit: int) -> list[Hit]:
    needle = query.strip().casefold()
    if not needle or limit <= 0:
        return []
    return [Hit(doc, 1.0) for doc in sorted(documents, key=lambda doc: doc.id)
            if needle in (doc.name.casefold(), doc.path.casefold())][:limit]


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", text.casefold()))


def lexical(query: str, documents: Sequence[Document], *, limit: int) -> list[Hit]:
    terms = _tokens(query)
    if not terms or limit <= 0:
        return []
    hits = []
    for doc in documents:
        title = _tokens(f"{doc.name} {doc.path}")
        if terms <= title | _tokens(doc.description):
            hits.append(Hit(doc, 1.0 + len(terms & title) / len(terms)))
    return sorted(hits, key=lambda hit: (-hit.score, hit.document.id))[:limit]


_QUERY_GLUE = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "into", "of", "on", "or",
               "the", "then", "to", "using", "when", "with", "without"}


def _identifier_tokens(text: str) -> set[str]:
    words = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", text)
    words = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", words)
    return _tokens(text) | _tokens(words.replace("_", " "))


def _lexical_fields(
    query: str, documents: Sequence[Document], *, limit: int, body_identifiers: bool,
) -> list[Hit]:
    terms = _identifier_tokens(query) - _QUERY_GLUE
    if not terms or limit <= 0:
        return []
    matched = []
    frequency: Counter[str] = Counter()
    for doc in documents:
        name = terms & _identifier_tokens(doc.name) if not body_identifiers else set()
        path = terms & _identifier_tokens(doc.path) if not body_identifiers else set()
        description = terms & (
            _identifier_tokens(" ".join(doc.source_identifiers)) if body_identifiers else _tokens(doc.description)
        )
        evidence = name | path | description
        if evidence:
            frequency.update(evidence)
            matched.append((doc, evidence, name, path))
    weights = {term: log1p((len(documents) - count + 0.5) / (count + 0.5))
               for term, count in frequency.items()}
    hits = [Hit(doc, sum(weights[term] * (2 if term in name else 1.5 if term in path else 1)
                         for term in sorted(evidence)))
            for doc, evidence, name, path in matched]
    return sorted(hits, key=lambda hit: (-hit.score, hit.document.id))[:limit]


def identifier_lexical(query: str, documents: Sequence[Document], *, limit: int) -> list[Hit]:
    return _lexical_fields(query, documents, limit=limit, body_identifiers=False)


def source_identifier_lexical(query: str, documents: Sequence[Document], *, limit: int) -> list[Hit]:
    return _lexical_fields(query, documents, limit=limit, body_identifiers=True)


def fuse_candidate_ranks(*rankings: Sequence[Hit], limit: int, min_channels: int = 1) -> list[Hit]:
    if not 1 <= min_channels <= len(rankings):
        raise ValueError("min_channels must be between one and the number of rankings.")
    if limit <= 0:
        return []
    documents = {}
    channels: Counter[str] = Counter()
    scores: dict[str, float] = {}
    for ranking in rankings:
        visited: set[str] = set()
        for rank, hit in enumerate(ranking, 1):
            doc_id = hit.document.id
            if doc_id in visited:
                raise ValueError(f"Duplicate document in candidate ranking: {doc_id}.")
            visited.add(doc_id)
            documents.setdefault(doc_id, hit.document)
            channels[doc_id] += 1
            scores[doc_id] = scores.get(doc_id, 0.0) + 1 / (60 + rank)
    hits = [Hit(doc, scores[doc_id]) for doc_id, doc in documents.items() if channels[doc_id] >= min_channels]
    return sorted(hits, key=lambda hit: (-hit.score, hit.document.id))[:limit]


def rerank_by_evidence(
    shortlist: Sequence[Hit], mechanisms: Collection[str], *, limit: int, require_evidence: bool = False,
) -> list[Hit]:
    requested = set(mechanisms)
    if unknown := requested - OBSERVATIONS.keys():
        raise ValueError(f"Unknown functional mechanisms: {', '.join(sorted(unknown))}.")
    specific = requested - CONTEXT
    if limit <= 0 or (require_evidence and not specific):
        return []
    if not specific:
        return list(shortlist[:limit])

    ranked = []
    for candidate in shortlist:
        supported = len(candidate.document.mechanisms & specific)
        if require_evidence and supported != len(specific):
            continue
        ranked.append(Hit(candidate.document, candidate.score + supported / len(specific)))
    return sorted(ranked, key=lambda hit: -hit.score)[:limit]
