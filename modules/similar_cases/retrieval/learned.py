"""Learned H&E embedding (pilot §7): predict what the slide shows, use the predictions as the embedding.

Targets (values the H&E can show, pilot §6-1):
    proliferation_gs, er_gs, her2_gs, invasion_gs   RNA group scores (cohort/rna_scores.csv)
    lobular                                        1 lobular / 0 ductal (others missing)
    luminal_b                                      PAM50 1 LumB / 0 LumA (others missing)
Model: one ridge regression per target on the standardised 1536-d slide vector (matched tiles);
alpha picked by an inner hospital-grouped split. Embedding = the 6 predictions as z-scores, L2-normalised.

Needs numpy.linalg (run on the GPU server, not the team laptop).
"""
import numpy as np
import pandas as pd

TARGETS = ["proliferation_gs", "er_gs", "her2_gs", "invasion_gs", "lobular", "luminal_b"]
ALPHAS = [1e1, 1e2, 1e3, 1e4, 1e5]


def target_table(pts: pd.DataFrame, rna: pd.DataFrame) -> pd.DataFrame:
    t = pd.DataFrame(index=pts.index)
    for c in TARGETS[:4]:
        t[c] = pts.pid.map(rna[c]).astype(float)
    hist = pts.histology.astype(str)
    t["lobular"] = np.where(hist.str.startswith("Infiltrating Lobular"), 1.0,
                            np.where(hist.str.startswith("Infiltrating Ductal"), 0.0, np.nan))
    pam = pts.pam50.astype(str)
    t["luminal_b"] = np.where(pam == "BRCA_LumB", 1.0, np.where(pam == "BRCA_LumA", 0.0, np.nan))
    return t


def _ridge_dual(X, y, alpha):
    """Weights for standardised X (n x d), centred y; dual form, n << d."""
    K = X @ X.T
    a = np.linalg.solve(K + alpha * np.eye(len(K)), y)
    return X.T @ a


def _pearson(a, b):
    a, b = a - a.mean(), b - b.mean()
    d = np.sqrt((a * a).sum() * (b * b).sum())
    return float((a * b).sum() / d) if d else 0.0


class Model:
    """Fitted standardiser + one ridge per target."""

    def fit(self, X, T: pd.DataFrame, groups: np.ndarray, seed: int = 0):
        self.mu, self.sd = X.mean(0), X.std(0) + 1e-6
        Z = (X - self.mu) / self.sd
        self.w, self.b, self.ymu, self.ysd, self.alpha = {}, {}, {}, {}, {}
        rng = np.random.default_rng(seed)
        uniq = np.unique(groups)
        inner = dict(zip(uniq, rng.permutation(len(uniq)) % 4))  # 4 inner folds of hospitals
        g_in = np.array([inner[g] for g in groups])
        for c in T.columns:
            ok = T[c].notna().to_numpy()
            y = T[c].to_numpy()[ok]
            ymu, ysd = y.mean(), y.std() + 1e-9
            yz = (y - ymu) / ysd
            Zc, gc = Z[ok], g_in[ok]
            best, best_a = -np.inf, ALPHAS[0]
            for alpha in ALPHAS:  # inner hospital-grouped choice of alpha
                scores = []
                for f in range(4):
                    tr, te = gc != f, gc == f
                    if te.sum() < 5 or tr.sum() < 20:
                        continue
                    w = _ridge_dual(Zc[tr], yz[tr] - yz[tr].mean(), alpha)
                    scores.append(_pearson(Zc[te] @ w, yz[te]))
                if scores and np.mean(scores) > best:
                    best, best_a = np.mean(scores), alpha
            self.alpha[c] = best_a
            self.w[c] = _ridge_dual(Zc, yz - yz.mean(), best_a)
            self.b[c] = yz.mean()
            self.ymu[c], self.ysd[c] = ymu, ysd
        return self

    def predict_z(self, X) -> np.ndarray:
        """(n, 6) predicted targets in z-score units."""
        Z = (X - self.mu) / self.sd
        return np.stack([Z @ self.w[c] + self.b[c] for c in TARGETS], axis=1)

    def save(self, path):
        np.savez_compressed(path, mu=self.mu, sd=self.sd, targets=np.array(TARGETS),
                            W=np.stack([self.w[c] for c in TARGETS], 1), b=np.array([self.b[c] for c in TARGETS]),
                            alpha=np.array([self.alpha[c] for c in TARGETS]))


def embed(pred_z: np.ndarray) -> np.ndarray:
    n = np.sqrt((pred_z ** 2).sum(1, keepdims=True))
    return (pred_z / np.where(n == 0, 1, n)).astype(np.float32)
