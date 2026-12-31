import os
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

from engram.retrieval import Document, Hit, Retriever


def local_semantic(model_dir: Path) -> Retriever:
    if not all((model_dir / name).is_file() for name in ("model_optimized.onnx", "tokenizer.json", "config.json",
                                                        "tokenizer_config.json")):
        raise ValueError("Provide a complete local BGE-small ONNX model directory; weights are never downloaded by Engram.")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    try:
        import numpy as np
        from fastembed import TextEmbedding
    except ImportError as exc:
        raise ValueError("Install the optional engram[semantic] dependency to use a local model.") from exc

    model = TextEmbedding(
        model_name="BAAI/bge-small-en-v1.5", providers=["CPUExecutionProvider"], threads=2,
        specific_model_path=str(model_dir.resolve()), local_files_only=True,
    )

    def unit(vector):
        length = np.linalg.norm(vector)
        if vector.shape != (384,) or not np.isfinite(length) or length <= 0:
            raise ValueError("Local embedding model returned an invalid vector.")
        return vector / length

    @lru_cache(maxsize=4)
    def passages(texts: tuple[str, ...]):
        return dict(zip(texts, map(unit, model.passage_embed(texts)), strict=True))

    def retrieve(query: str, documents: Sequence[Document], *, limit: int) -> list[Hit]:
        if not query.strip() or limit <= 0:
            return []
        texts = tuple(sorted({doc.description for doc in documents if doc.description}))
        if not texts:
            return []
        vectors = passages(texts)
        needle = unit(next(iter(model.query_embed(query))))
        hits = [Hit(doc, float(np.dot(needle, vectors[doc.description]))) for doc in documents if doc.description]
        return sorted(hits, key=lambda hit: (-hit.score, hit.document.id))[:limit]

    return retrieve
