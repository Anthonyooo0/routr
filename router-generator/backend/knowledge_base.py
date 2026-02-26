"""
Company Knowledge Base — persists historical routers to disk.
Stored as a JSON file: backend/kb_data.json
"""

from __future__ import annotations
import json
import os
from datetime import datetime

_KB_PATH = os.path.join(os.path.dirname(__file__), "kb_data.json")


def _load() -> list[dict]:
    if not os.path.exists(_KB_PATH):
        return []
    try:
        with open(_KB_PATH, "r") as f:
            return json.load(f)
    except Exception:
        return []


def _save(entries: list[dict]) -> None:
    with open(_KB_PATH, "w") as f:
        json.dump(entries, f, indent=2)


def save_router(
    session_id: str,
    part_number: str,
    revision_level: str,
    material_spec: str,
    batch_size: int,
    per_piece_cost: float,
    total_cost: float,
    operations: list[dict],
    features: list[dict],
    company_name: str = "",
) -> dict:
    entries = _load()

    # Remove any existing entry for same part + revision
    entries = [e for e in entries if not (
        e.get("part_number") == part_number and e.get("revision_level") == revision_level
    )]

    entry = {
        "session_id": session_id,
        "part_number": part_number,
        "revision_level": revision_level,
        "material_spec": material_spec,
        "batch_size": batch_size,
        "per_piece_cost": per_piece_cost,
        "total_cost": total_cost,
        "num_operations": len(operations),
        "operations": operations,
        "features": features,
        "company_name": company_name,
        "saved_at": datetime.now().isoformat(),
    }
    entries.append(entry)
    _save(entries)
    return entry


def get_all() -> list[dict]:
    return _load()


def delete_entry(part_number: str, revision_level: str) -> bool:
    entries = _load()
    new = [e for e in entries if not (
        e.get("part_number") == part_number and e.get("revision_level") == revision_level
    )]
    if len(new) == len(entries):
        return False
    _save(new)
    return True


def get_stats() -> dict:
    entries = _load()
    if not entries:
        return {"total_parts": 0, "avg_cost": 0.0, "materials": []}
    costs = [e.get("per_piece_cost", 0) for e in entries]
    materials = list({e.get("material_spec", "Unknown") for e in entries})
    return {
        "total_parts": len(entries),
        "avg_cost": round(sum(costs) / len(costs), 2),
        "materials": materials,
    }
