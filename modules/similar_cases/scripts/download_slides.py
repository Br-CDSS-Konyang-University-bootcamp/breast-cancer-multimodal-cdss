"""Download the cohort's diagnostic slides from the GDC (open access, no login).

Usage:
    python scripts/download_slides.py --out D:/tcga4b/slides [--manifest cohort/gdc_manifest_4b.txt]
                                      [--limit 5] [--split train] [--workers 8]

Same job as `gdc-client download -m cohort/gdc_manifest_4b.txt -d <out>`, without installing
gdc-client. Each file goes to <out>/<filename>; a partial file is resumed (HTTP Range), and
every finished file is checked against the manifest md5. Finished files are skipped, so the
command can be stopped and run again.

Keep <out> OUTSIDE OneDrive: about 1 GB per slide, ~412 GB for 400 patients.
"""
import argparse
import hashlib
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

GDC_DATA = "https://api.gdc.cancer.gov/data/{}"
HERE = Path(__file__).resolve().parents[1]
CHUNK = 8 * 1024 * 1024


def md5sum(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(CHUNK), b""):
            h.update(b)
    return h.hexdigest()


def fetch(file_id: str, dest: Path, size: int, md5: str, retries: int = 5) -> str:
    if dest.exists() and dest.stat().st_size == size:
        return "skip" if md5sum(dest) == md5 else _redo(dest)
    part = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(1, retries + 1):
        have = part.stat().st_size if part.exists() else 0
        headers = {"Range": f"bytes={have}-"} if have else {}
        try:
            with requests.get(GDC_DATA.format(file_id), headers=headers, stream=True, timeout=60) as r:
                if r.status_code not in (200, 206):
                    raise RuntimeError(f"HTTP {r.status_code}")
                mode = "ab" if r.status_code == 206 else "wb"
                with open(part, mode) as f:
                    for b in r.iter_content(CHUNK):
                        f.write(b)
            if part.stat().st_size != size:
                raise RuntimeError(f"size {part.stat().st_size} != {size}")
            if md5sum(part) != md5:
                part.unlink()
                raise RuntimeError("md5 mismatch, restarting file")
            part.replace(dest)
            return "ok"
        except Exception as e:  # network drop, timeout, bad checksum
            print(f"    attempt {attempt}/{retries} failed: {e}", flush=True)
            time.sleep(min(60, 5 * attempt))
    return "failed"


def _redo(dest: Path) -> str:
    dest.unlink()
    return "bad md5, deleted (run again)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--manifest", type=Path, default=HERE / "cohort" / "gdc_manifest_4b.txt")
    ap.add_argument("--cohort", type=Path, default=HERE / "cohort" / "cohort.csv")
    ap.add_argument("--split", choices=["train", "val", "test"], help="only this split")
    ap.add_argument("--limit", type=int, help="only the first N files (for a test run)")
    ap.add_argument("--workers", type=int, default=1, help="files downloaded at the same time (try 6-8)")
    a = ap.parse_args()

    if "onedrive" in str(a.out.resolve()).lower():
        sys.exit("--out is inside OneDrive; pick a folder outside it (slides are ~1 GB each)")
    man = pd.read_csv(a.manifest, sep="\t", dtype=str)
    if a.split:
        keep = set(pd.read_csv(a.cohort, dtype=str).query("split == @a.split").filename)
        man = man[man.filename.isin(keep)]
    if a.limit:
        man = man.head(a.limit)
    a.out.mkdir(parents=True, exist_ok=True)
    total = man["size"].astype(float).sum() / 1e9
    print(f"{len(man)} files, {total:.1f} GB -> {a.out}")

    # GDC limits speed per connection (~2 MB/s measured 2026-11-10), so fetch several files at once
    rows = list(man.itertuples(index=False))
    results = {}

    def job(i, r):
        t = time.time()
        status = fetch(r.id, a.out / r.filename, int(r.size), r.md5)
        mbps = int(r.size) / 1e6 / max(time.time() - t, 1e-6)
        print(f"[{i}/{len(rows)}] {r.filename} ({int(r.size) / 1e9:.2f} GB): {status}"
              + (f", {mbps:.1f} MB/s" if status == "ok" else ""), flush=True)
        return r.filename, status

    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        for name, status in pool.map(lambda x: job(*x), enumerate(rows, 1)):
            results[name] = status
    failed = [f for f, s in results.items() if s not in ("ok", "skip")]
    print(f"\ndone: {len(results) - len(failed)} ok, {len(failed)} need another run")
    if failed:
        (a.out / "failed.txt").write_text("\n".join(failed) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
