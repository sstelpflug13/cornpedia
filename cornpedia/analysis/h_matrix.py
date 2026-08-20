"""Pedigree kinship (A), genomic relationship (G), and hybrid H-matrix.

When a user uploads a small genotype matrix (lines × markers, coded 0/1/2),
VanRaden G is computed. Experimental G2F genotypes are allowed in G — they
supply relationship to the ex-PVP / off-patent lines they were crossed to.
They must not enter commercial hybrid metrics. Pedigree A is built from
Cornpedia edges. Hybrid relationship H blends them:

    H = w * A + (1 - w) * G     (G used only where genotypes exist)

All outputs carry a data-density score so the UI can badge confidence.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd


def vanraden_grm(geno: pd.DataFrame) -> pd.DataFrame:
    """VanRaden G = (Z Z') / (2 Σ p (1-p)), markers coded 0/1/2."""
    X = geno.apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
    # impute column mean
    col_mean = np.nanmean(X, axis=0)
    inds = np.where(np.isnan(X))
    X[inds] = np.take(col_mean, inds[1])
    p = np.clip(np.nanmean(X, axis=0) / 2.0, 1e-4, 1 - 1e-4)
    Z = X - 2.0 * p
    denom = 2.0 * np.sum(p * (1.0 - p))
    if denom <= 0:
        denom = 1.0
    G = (Z @ Z.T) / denom
    idx = list(geno.index.astype(str))
    return pd.DataFrame(G, index=idx, columns=idx)


def pedigree_a_matrix(
    ids: Sequence[int],
    edges: Iterable[Tuple[int, int, Optional[float]]],
) -> pd.DataFrame:
    """Simple tabular A: parent-offspring 0.5, full sibs 0.5, otherwise 0/1.

    edges: (child_id, parent_id, contribution)
    Sufficient for small selected sets in the UI. For large A use a
    dedicated Henderson recursive implementation.
    """
    ids = [int(i) for i in ids]
    pos = {i: k for k, i in enumerate(ids)}
    n = len(ids)
    A = np.eye(n)
    parents: Dict[int, List[int]] = {i: [] for i in ids}
    for child, parent, _contrib in edges:
        if child in parents and parent in pos:
            parents[child].append(parent)
    # parent-offspring
    for child, pars in parents.items():
        for p in pars:
            if p in pos:
                i, j = pos[child], pos[p]
                A[i, j] = A[j, i] = max(A[i, j], 0.5)
    # siblings
    children_of: Dict[int, List[int]] = {}
    for child, pars in parents.items():
        for p in pars:
            children_of.setdefault(p, []).append(child)
    for sibs in children_of.values():
        for a in sibs:
            for b in sibs:
                if a == b or a not in pos or b not in pos:
                    continue
                i, j = pos[a], pos[b]
                shared = set(parents.get(a, [])) & set(parents.get(b, []))
                val = 0.5 if len(shared) >= 2 else 0.25
                A[i, j] = max(A[i, j], val)
    names = [str(i) for i in ids]
    return pd.DataFrame(A, index=names, columns=names)


def blend_h(A: pd.DataFrame, G: Optional[pd.DataFrame], w: float = 0.5) -> pd.DataFrame:
    """H = w A + (1-w) G on the intersection; A elsewhere."""
    labels = list(A.index.astype(str))
    H = A.copy().astype(float)
    if G is None or G.empty:
        return H
    g_idx = set(G.index.astype(str))
    shared = [x for x in labels if x in g_idx]
    if not shared:
        return H
    Gs = G.loc[shared, shared].astype(float)
    # align
    for i in shared:
        for j in shared:
            H.loc[i, j] = w * float(A.loc[i, j]) + (1.0 - w) * float(Gs.loc[i, j])
    return H


def density_score(geno: Optional[pd.DataFrame], n_pedigree_edges: int, n_lines: int) -> dict:
    marker_n = 0 if geno is None else int(geno.shape[1])
    typed = 0 if geno is None else int(geno.shape[0])
    marker_frac = min(1.0, marker_n / 500.0)
    type_frac = (typed / n_lines) if n_lines else 0.0
    ped_frac = min(1.0, n_pedigree_edges / max(1, n_lines))
    score = 0.45 * marker_frac + 0.25 * type_frac + 0.30 * ped_frac
    if score >= 0.7:
        badge = "high"
    elif score >= 0.4:
        badge = "medium"
    else:
        badge = "low"
    return {
        "score": round(score, 3),
        "badge": badge,
        "n_markers": marker_n,
        "n_genotyped": typed,
        "n_pedigree_edges": n_pedigree_edges,
    }
