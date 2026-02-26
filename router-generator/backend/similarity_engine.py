"""
Similarity engine — finds historically similar parts from the knowledge base
using a simple feature vector + cosine similarity approach.
"""

from __future__ import annotations
import math
from knowledge_base import get_all


_FEATURE_TYPES = [
    "hole", "blind_hole", "counterbore", "countersink",
    "pocket", "slot", "keyway", "external_profile",
    "shoulder", "groove", "thread", "weld_joint", "bend", "boss", "fillet",
]

_MATERIAL_CATEGORIES = ["aluminum", "steel", "stainless", "titanium", "inconel", "brass", "copper"]


def _material_index(material_spec: str) -> int:
    m = material_spec.lower()
    if any(k in m for k in ["6061", "7075", "2024", "aluminum", "al "]):
        return 0
    if any(k in m for k in ["304", "316", "stainless", "17-4"]):
        return 2
    if any(k in m for k in ["titanium", "ti-6al"]):
        return 3
    if any(k in m for k in ["inconel", "625", "718"]):
        return 4
    if any(k in m for k in ["brass", "c360"]):
        return 5
    if any(k in m for k in ["copper", "c110"]):
        return 6
    return 1  # steel default


def _build_vector(features: list[dict], material_spec: str, num_ops: int) -> list[float]:
    """Build a feature vector for similarity comparison."""
    # Feature type counts (normalized by total features)
    total_feats = max(len(features), 1)
    type_counts = {ft: 0 for ft in _FEATURE_TYPES}
    for f in features:
        ftype = f.get("type", "").lower()
        if ftype in type_counts:
            type_counts[ftype] += 1

    vec = [type_counts[ft] / total_feats for ft in _FEATURE_TYPES]

    # Material category (one-hot)
    mat_idx = _material_index(material_spec)
    mat_vec = [1.0 if i == mat_idx else 0.0 for i in range(len(_MATERIAL_CATEGORIES))]
    vec.extend(mat_vec)

    # Normalized operation count (cap at 20)
    vec.append(min(num_ops, 20) / 20.0)

    # Total feature count (normalized, cap at 30)
    vec.append(min(total_feats, 30) / 30.0)

    return vec


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    mag_a = math.sqrt(sum(x * x for x in a))
    mag_b = math.sqrt(sum(x * x for x in b))
    if mag_a == 0 or mag_b == 0:
        return 0.0
    return dot / (mag_a * mag_b)


def find_similar(
    features: list[dict],
    material_spec: str,
    num_ops: int,
    top_n: int = 3,
) -> list[dict]:
    """Return top_n most similar historical parts, each with a similarity_pct field."""
    entries = get_all()
    if not entries:
        return []

    query_vec = _build_vector(features, material_spec, num_ops)

    scored = []
    for entry in entries:
        entry_vec = _build_vector(
            entry.get("features", []),
            entry.get("material_spec", ""),
            entry.get("num_operations", 0),
        )
        score = _cosine_similarity(query_vec, entry_vec)
        scored.append({**entry, "similarity_pct": round(score * 100, 1)})

    scored.sort(key=lambda x: x["similarity_pct"], reverse=True)
    return scored[:top_n]
