"""Copy a DB keeping only what search needs (for the shared repository).

    python scripts/slim_db.py <full db folder> <out folder>

Keeps patients.csv, embeddings.npz (pid, vec_center5, vec_matched, n_matched) and
debias_proj.npz (mu, sd: used to put a new slide into the vec_center5 space).
"""
import shutil
import sys
from pathlib import Path

import numpy as np

KEEP_EMB = ("pid", "vec_center5", "vec_matched", "n_matched")
KEEP_PROJ = ("mu", "sd")

src, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
emb = np.load(src / "embeddings.npz", allow_pickle=True)
np.savez_compressed(out / "embeddings.npz", **{k: emb[k] for k in KEEP_EMB})
proj = np.load(src / "debias_proj.npz")
np.savez_compressed(out / "debias_proj.npz", **{k: proj[k] for k in KEEP_PROJ})
shutil.copy2(src / "patients.csv", out / "patients.csv")
for f in sorted(out.iterdir()):
    print(f.name, f"{f.stat().st_size / 1e6:.1f} MB")
