"""Pure-NumPy Gradient Boosted Depth-2 Tree ranker with ATR-normalized targets
and conviction-threshold abstention.

Why this exists alongside `LearnedRanker` (logistic regression):
1. Depth-2 trees capture pairwise nonlinear interactions (`catalyst x trend`,
   `rvol x rsi`, `event_type x spy_regime`) that additive linear models miss.
2. Training on volatility-adjusted excess returns (`excess / ATR%`) prevents
   high-beta names from dominating the loss over low-beta names.
3. Conviction-threshold abstention ("cash is a position") lets the system skip
   days where no candidate clears the bar, instead of forcing a pick every day.
4. Zero extra dependencies beyond NumPy, deterministic, and fast (<1s on 12k rows).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .features import EXTENDED_FEATURE_NAMES

DEFAULT_SLIPPAGE_BPS = 10.0  # 5 bps entry + 5 bps exit round-trip cost


@dataclass(frozen=True)
class _TreeNode:
    """Binary decision node (either a leaf or a split)."""

    value: float = 0.0
    feature: int = -1
    threshold: float = 0.0
    left: "_TreeNode | None" = None
    right: "_TreeNode | None" = None

    @property
    def is_leaf(self) -> bool:
        return self.feature < 0 or self.left is None or self.right is None


def _leaf_value(residuals: np.ndarray, l2: float) -> float:
    n = len(residuals)
    if n == 0:
        return 0.0
    return float(np.sum(residuals) / (n + l2))


def _precompute_bins(X: np.ndarray, max_bins: int = 16) -> tuple[list[np.ndarray], np.ndarray]:
    """Pre-bin every feature into integer buckets `0..K` for O(N) histogram splitting."""
    n_samples, n_features = X.shape
    qs = np.linspace(0.08, 0.92, max_bins)
    thresholds: list[np.ndarray] = []
    X_bins = np.zeros((n_samples, n_features), dtype=np.int32)
    for col in range(n_features):
        vals = X[:, col]
        uniq = np.unique(vals)
        if len(uniq) <= 1:
            cand = np.empty(0, dtype=float)
        elif len(uniq) <= max_bins:
            cand = (uniq[:-1] + uniq[1:]) * 0.5
        else:
            cand = np.unique(np.quantile(vals, qs))
        thresholds.append(cand)
        if len(cand) > 0:
            X_bins[:, col] = np.searchsorted(cand, vals, side="left")
    return thresholds, X_bins


def _best_split(
    X_bins: np.ndarray,
    residuals: np.ndarray,
    indices: np.ndarray,
    thresholds: list[np.ndarray],
    *,
    min_samples_leaf: int,
    l2: float,
) -> tuple[int, float, float]:
    """Histogram O(N) split search maximizing regularised squared-error gain."""
    n = len(indices)
    if n < 2 * min_samples_leaf:
        return -1, 0.0, 0.0

    r_sub = residuals[indices]
    total_sum = float(np.sum(r_sub))
    parent_score = (total_sum * total_sum) / (n + l2)

    best_feat = -1
    best_thr = 0.0
    best_gain = 0.0

    bins_sub = X_bins[indices]
    for feat, cand in enumerate(thresholds):
        k = len(cand)
        if k == 0:
            continue
        b = bins_sub[:, feat]
        counts = np.bincount(b, minlength=k + 1)
        sums = np.bincount(b, weights=r_sub, minlength=k + 1)
        left_counts = np.cumsum(counts[:-1])
        right_counts = n - left_counts
        valid = (left_counts >= min_samples_leaf) & (right_counts >= min_samples_leaf)
        if not np.any(valid):
            continue

        left_sums = np.cumsum(sums[:-1])[valid]
        right_sums = total_sum - left_sums
        lc = left_counts[valid].astype(float)
        rc = right_counts[valid].astype(float)

        gains = (left_sums * left_sums) / (lc + l2) + (right_sums * right_sums) / (rc + l2) - parent_score
        idx_max = int(np.argmax(gains))
        gain = float(gains[idx_max])
        if gain > best_gain:
            best_gain = gain
            best_feat = feat
            best_thr = float(cand[valid][idx_max])

    return best_feat, best_thr, best_gain


def _fit_tree(
    X: np.ndarray,
    X_bins: np.ndarray,
    residuals: np.ndarray,
    indices: np.ndarray,
    thresholds: list[np.ndarray],
    *,
    depth: int,
    max_depth: int,
    min_samples_leaf: int,
    l2: float,
    importances: np.ndarray,
) -> _TreeNode:
    leaf_val = _leaf_value(residuals[indices], l2)
    if depth >= max_depth or len(indices) < 2 * min_samples_leaf:
        return _TreeNode(value=leaf_val)

    feat, thr, gain = _best_split(
        X_bins, residuals, indices, thresholds, min_samples_leaf=min_samples_leaf, l2=l2
    )
    if feat < 0 or gain <= 1e-8:
        return _TreeNode(value=leaf_val)

    importances[feat] += gain
    mask = X[indices, feat] <= thr
    left_idx = indices[mask]
    right_idx = indices[~mask]

    left = _fit_tree(
        X, X_bins, residuals, left_idx, thresholds,
        depth=depth + 1, max_depth=max_depth,
        min_samples_leaf=min_samples_leaf, l2=l2, importances=importances,
    )
    right = _fit_tree(
        X, X_bins, residuals, right_idx, thresholds,
        depth=depth + 1, max_depth=max_depth,
        min_samples_leaf=min_samples_leaf, l2=l2, importances=importances,
    )
    return _TreeNode(value=leaf_val, feature=feat, threshold=thr, left=left, right=right)


def _predict_tree_matrix(node: _TreeNode, X: np.ndarray) -> np.ndarray:
    if node.is_leaf:
        return np.full(X.shape[0], node.value, dtype=float)
    mask = X[:, node.feature] <= node.threshold
    out = np.empty(X.shape[0], dtype=float)
    if np.any(mask):
        out[mask] = _predict_tree_matrix(node.left, X[mask])  # type: ignore[arg-type]
    if np.any(~mask):
        out[~mask] = _predict_tree_matrix(node.right, X[~mask])  # type: ignore[arg-type]
    return out


def _predict_tree_one(node: _TreeNode, row: np.ndarray) -> float:
    cur = node
    while not cur.is_leaf:
        if row[cur.feature] <= cur.threshold:
            cur = cur.left  # type: ignore[assignment]
        else:
            cur = cur.right  # type: ignore[assignment]
    return cur.value


def atr_normalized_target(excess: np.ndarray, atr_pct: np.ndarray, clip: float = 4.0) -> np.ndarray:
    """Volatility-normalised excess return in ATR multiples."""
    denom = np.maximum(np.asarray(atr_pct, dtype=float), 0.005)
    return np.clip(np.asarray(excess, dtype=float) / denom, -clip, clip)


@dataclass
class BoostedRanker:
    """Gradient Boosted Depth-2 Tree ranker predicting ATR-normalized excess return."""

    base_prediction: float
    trees: list[_TreeNode]
    learning_rate: float = 0.05
    max_depth: int = 2
    l2: float = 5.0
    min_score_threshold: float = 0.0
    feature_names: tuple[str, ...] = EXTENDED_FEATURE_NAMES
    feature_importances: dict[str, float] = field(default_factory=dict)
    name: str = "boosted"

    def predict_matrix(self, X: np.ndarray) -> np.ndarray:
        preds = np.full(X.shape[0], self.base_prediction, dtype=float)
        for tree in self.trees:
            preds += self.learning_rate * _predict_tree_matrix(tree, X)
        return preds

    def score_row(self, row: np.ndarray) -> float:
        val = self.base_prediction
        for tree in self.trees:
            val += self.learning_rate * _predict_tree_one(tree, row)
        return float(val)

    def top_features(self, n: int = 8) -> list[tuple[str, float]]:
        return sorted(self.feature_importances.items(), key=lambda kv: -kv[1])[:n]


def fit_boosted_ranker(
    X: np.ndarray,
    y: np.ndarray,
    *,
    n_estimators: int = 40,
    learning_rate: float = 0.05,
    max_depth: int = 2,
    min_samples_leaf: int | None = None,
    l2: float = 5.0,
    feature_names: tuple[str, ...] = EXTENDED_FEATURE_NAMES,
    min_score_threshold: float = 0.0,
) -> BoostedRanker:
    """Fit a regularised depth-2 gradient boosted tree ensemble on `(X, y)`."""
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float)
    n_samples, n_features = X.shape
    if n_samples == 0:
        raise ValueError("cannot fit boosted ranker on empty data")

    leaf_min = min_samples_leaf if min_samples_leaf is not None else max(15, min(60, n_samples // 40))
    thresholds, X_bins = _precompute_bins(X, max_bins=16)

    base = float(np.mean(y))
    preds = np.full(n_samples, base, dtype=float)
    all_idx = np.arange(n_samples, dtype=int)
    importances = np.zeros(n_features, dtype=float)
    trees: list[_TreeNode] = []

    for _ in range(int(n_estimators)):
        residuals = y - preds
        tree = _fit_tree(
            X, X_bins, residuals, all_idx, thresholds,
            depth=0, max_depth=max_depth,
            min_samples_leaf=leaf_min, l2=l2,
            importances=importances,
        )
        if tree.is_leaf:
            break
        trees.append(tree)
        preds += learning_rate * _predict_tree_matrix(tree, X)

    total_imp = float(np.sum(importances))
    imp_map: dict[str, float] = {}
    if total_imp > 0:
        for i, name in enumerate(feature_names[:n_features]):
            if importances[i] > 0:
                imp_map[name] = round(float(importances[i] / total_imp), 4)

    return BoostedRanker(
        base_prediction=base,
        trees=trees,
        learning_rate=learning_rate,
        max_depth=max_depth,
        l2=l2,
        min_score_threshold=min_score_threshold,
        feature_names=feature_names[:n_features],
        feature_importances=imp_map,
    )


def tune_boosted_ranker(
    X_train: np.ndarray,
    y_train: np.ndarray,
    excess_train: np.ndarray,
    days_train: list[str],
    *,
    n_estimators_grid: tuple[int, ...] = (20, 40, 60),
    l2: float = 5.0,
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    feature_names: tuple[str, ...] = EXTENDED_FEATURE_NAMES,
) -> tuple[BoostedRanker, dict]:
    """Tune `(n_estimators, abstention_threshold)` strictly inside the train window.

    Uses a chronological 75%/25% inner split of the train window so the report
    window is never touched. Returns `(fitted_ranker, tuning_summary)`.
    """
    n = len(y_train)
    order = np.argsort(np.array(days_train, dtype=object), kind="mergesort")
    split_at = max(50, int(n * 0.75))
    inner_tr = order[:split_at]
    inner_val = order[split_at:]

    slip = slippage_bps / 10_000.0
    best_n = n_estimators_grid[0]
    best_val_net = -1e9
    best_thr_quantile = 0.75

    if len(inner_val) >= 30:
        max_est = max(n_estimators_grid)
        full_inner = fit_boosted_ranker(
            X_train[inner_tr],
            y_train[inner_tr],
            n_estimators=max_est,
            l2=l2,
            feature_names=feature_names,
        )
        # Prefix-evaluate each n_est without refitting the trees from scratch.
        tr_cum = np.full(len(inner_tr), full_inner.base_prediction, dtype=float)
        val_cum = np.full(len(inner_val), full_inner.base_prediction, dtype=float)
        val_exc = excess_train[inner_val]
        targets = set(n_estimators_grid)

        for idx, tree in enumerate(full_inner.trees, start=1):
            tr_cum += full_inner.learning_rate * _predict_tree_matrix(tree, X_train[inner_tr])
            val_cum += full_inner.learning_rate * _predict_tree_matrix(tree, X_train[inner_val])
            if idx in targets or idx == len(full_inner.trees):
                for q in (0.60, 0.75, 0.85):
                    thr = max(0.0, float(np.quantile(tr_cum, q)))
                    picked = val_exc[val_cum >= thr]
                    if len(picked) < max(10, int(0.03 * len(val_exc))):
                        continue
                    net_mean = float(np.mean(picked) - slip)
                    if net_mean > best_val_net:
                        best_val_net = net_mean
                        best_n = idx
                        best_thr_quantile = q

    final_model = fit_boosted_ranker(
        X_train,
        y_train,
        n_estimators=best_n,
        l2=l2,
        feature_names=feature_names,
    )
    full_scores = final_model.predict_matrix(X_train)
    chosen_threshold = max(0.0, float(np.quantile(full_scores, best_thr_quantile)))
    final_model.min_score_threshold = chosen_threshold

    summary = {
        "n_estimators": best_n,
        "l2": l2,
        "abstention_quantile": best_thr_quantile,
        "min_score_threshold": round(chosen_threshold, 4),
        "inner_val_net_bps": round(best_val_net * 10_000.0, 1) if best_val_net > -1e8 else float("nan"),
        "top_features": final_model.top_features(8),
    }
    return final_model, summary
