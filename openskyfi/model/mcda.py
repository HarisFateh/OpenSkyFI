"""Multi-criteria decision analysis: normalisation, weighting (direct or AHP), weighted aggregation with a
veto rule, TOPSIS cross-check, and Monte Carlo robustness analysis (SMAA-style rank acceptability)."""

from __future__ import annotations

import numpy as np
import pandas as pd

RI = {1: 0.0, 2: 0.0, 3: 0.58, 4: 0.90, 5: 1.12, 6: 1.24, 7: 1.32, 8: 1.41, 9: 1.45, 10: 1.49}


def normalise(values: np.ndarray, ref: tuple[float, float], direction: str) -> np.ndarray:
    lo, hi = ref
    x = (np.asarray(values, dtype=float) - lo) / (hi - lo) if hi != lo else np.zeros_like(values, dtype=float)
    x = np.clip(x, 0.0, 1.0)
    return 1.0 - x if direction == "cost" else x


def ahp_weights(matrix: np.ndarray) -> tuple[np.ndarray, float]:
    """Principal-eigenvector weights and consistency ratio of a pairwise comparison matrix."""
    m = np.asarray(matrix, dtype=float)
    vals, vecs = np.linalg.eig(m)
    k = int(np.argmax(vals.real))
    w = np.abs(vecs[:, k].real)
    w = w / w.sum()
    n = m.shape[0]
    ci = (vals[k].real - n) / (n - 1) if n > 2 else 0.0
    cr = ci / RI.get(n, 1.49) if RI.get(n, 0) > 0 else 0.0
    return w, float(cr)


class Scorer:
    """Turns indicator columns into pillar and total scores for one use-case profile."""

    def __init__(self, criteria: dict, profile: str):
        self.criteria = criteria
        self.profile_name = profile
        self.profile = criteria["profiles"][profile]
        self.indicators = criteria["indicators"]
        pw = self.profile["pillar_weights"]
        tot = sum(pw.values())
        self.pillar_weights = {k: v / tot for k, v in pw.items()}
        self.ind_w = self.profile.get("indicator_weights", {})
        self.veto = self.profile.get("veto_floor", 0.0)

    def indicator_scores(
        self, df: pd.DataFrame, raw_override: dict[str, np.ndarray] | None = None
    ) -> tuple[pd.DataFrame, pd.Series]:
        scores = {}
        present = []
        for name, spec in self.indicators.items():
            if raw_override is not None and name in raw_override:
                raw = raw_override[name]
            elif name in df.columns:
                raw = pd.to_numeric(df[name], errors="coerce").to_numpy(dtype=float)
            else:
                raw = np.full(len(df), np.nan)
            sc = normalise(raw, tuple(spec["ref"]), spec["direction"])
            present.append(~np.isnan(raw))
            scores[name] = np.where(np.isnan(raw), 0.5, sc)
        completeness = pd.Series(np.mean(np.vstack(present), axis=0), index=df.index)
        return pd.DataFrame(scores, index=df.index), completeness

    def aggregate(self, ind: pd.DataFrame, pillar_weights: dict | None = None) -> pd.DataFrame:
        pw = pillar_weights or self.pillar_weights
        out = {}
        for p in pw:
            cols = [n for n, s in self.indicators.items() if s["pillar"] == p]
            w = np.array([self.ind_w.get(c, 1.0) for c in cols])
            out[f"score_{p}"] = (ind[cols].to_numpy() * w).sum(axis=1) / w.sum()
        res = pd.DataFrame(out, index=ind.index)
        pillars = res[[f"score_{p}" for p in pw]].to_numpy()
        wv = np.array([pw[p] for p in pw])
        total = pillars @ wv
        if self.veto > 0:
            total = total * np.minimum(1.0, pillars.min(axis=1) / self.veto)
        res["score_total"] = 100.0 * total
        return res

    def effective_indicator_weights(self) -> pd.Series:
        w = {}
        for p, pwv in self.pillar_weights.items():
            cols = [n for n, s in self.indicators.items() if s["pillar"] == p]
            iw = np.array([self.ind_w.get(c, 1.0) for c in cols])
            for c, v in zip(cols, iw / iw.sum()):
                w[c] = pwv * v
        return pd.Series(w)

    def score(self, df: pd.DataFrame) -> pd.DataFrame:
        ind, comp = self.indicator_scores(df)
        res = self.aggregate(ind)
        # Interval bounds: missing indicators set to 0 (lower) or 1 (upper) instead of the neutral 0.5,
        # so the effect of unknown data on the score is explicit (OpenSkyFI screening principle).
        missing = pd.DataFrame(
            {
                n: ~(pd.to_numeric(df[n], errors="coerce").notna()) if n in df else True
                for n in self.indicators
            },
            index=df.index,
        )
        res["score_lower_bound"] = self.aggregate(ind.mask(missing, 0.0))["score_total"]
        res["score_upper_bound"] = self.aggregate(ind.mask(missing, 1.0))["score_total"]
        res["data_completeness"] = comp
        res["topsis"] = topsis(ind, self.effective_indicator_weights())
        return res.join(ind.add_prefix("ind_"))


def topsis(ind: pd.DataFrame, weights: pd.Series) -> np.ndarray:
    """TOPSIS closeness on already-normalised benefit scores (0..1)."""
    w = weights.reindex(ind.columns).fillna(0).to_numpy()
    x = ind.to_numpy() * w
    ideal, anti = x.max(axis=0), x.min(axis=0)
    d_pos = np.sqrt(((x - ideal) ** 2).sum(axis=1))
    d_neg = np.sqrt(((x - anti) ** 2).sum(axis=1))
    return d_neg / np.maximum(d_pos + d_neg, 1e-12)


def monte_carlo(
    df: pd.DataFrame,
    scorer: Scorer,
    eligible: np.ndarray,
    n_draws: int = 500,
    concentration: float = 60.0,
    top_k: int = 10,
    seed: int = 42,
) -> pd.DataFrame:
    """Robustness of scores and ranks to weight and indicator uncertainty."""
    rng = np.random.default_rng(seed)
    pillars = list(scorer.pillar_weights)
    base_w = np.array([scorer.pillar_weights[p] for p in pillars])
    raws = {
        n: pd.to_numeric(df[n], errors="coerce").to_numpy(dtype=float)
        if n in df
        else np.full(len(df), np.nan)
        for n in scorer.indicators
    }
    totals = np.zeros((n_draws, len(df)))
    topk_hits = np.zeros(len(df))
    elig_idx = np.flatnonzero(eligible)
    k = min(top_k, len(elig_idx))
    for d in range(n_draws):
        w = rng.dirichlet(base_w * concentration)
        pert = {}
        for n, spec in scorer.indicators.items():
            sig = spec.get("sigma", 0.0)
            r = raws[n]
            if sig > 0:
                span = abs(spec["ref"][1] - spec["ref"][0])
                pert[n] = r + rng.normal(0, sig, size=len(r)) * np.maximum(np.abs(r), 0.1 * span)
            else:
                pert[n] = r
        ind, _ = scorer.indicator_scores(df, raw_override=pert)
        res = scorer.aggregate(ind, dict(zip(pillars, w)))
        tot = res["score_total"].to_numpy()
        totals[d] = tot
        if k > 0:
            top = elig_idx[np.argsort(-tot[elig_idx])[:k]]
            topk_hits[top] += 1
    out = pd.DataFrame(index=df.index)
    out["score_p10"] = np.percentile(totals, 10, axis=0)
    out["score_p50"] = np.percentile(totals, 50, axis=0)
    out["score_p90"] = np.percentile(totals, 90, axis=0)
    out[f"p_top{top_k}"] = topk_hits / n_draws
    return out
