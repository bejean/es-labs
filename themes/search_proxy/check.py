"""Contrôle d'identité du corpus entre moteurs (lot 6, spec §4.4) : mêmes documents partout."""
from typing import Dict, List, Optional, Set


def diff_ids(sets: Dict[str, Set[str]], reference: Optional[str] = None) -> List[Dict]:
    """Compare chaque ensemble d'identifiants à la référence (par défaut le premier).

    Renvoie une ligne par ensemble : nom, nombre, manquants et en trop par rapport à la
    référence (listes triées) et `ok` (ensemble identique à la référence)."""
    if not sets:
        return []
    ref_name = reference or next(iter(sets))
    ref = sets[ref_name]
    rows = []
    for name, ids in sets.items():
        missing, extra = sorted(ref - ids), sorted(ids - ref)
        rows.append({"name": name, "count": len(ids), "missing": missing, "extra": extra,
                     "ok": not missing and not extra, "reference": name == ref_name})
    return rows
