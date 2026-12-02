# src/rag/line_overrides.py
# 실행: team_project 폴더에서 python -m src.rag.line_overrides   (--check: 파일을 바꾸지 않고 바뀔 청크 수만)
# 사람이 확인한 청크 차수(line) 보정표 data/chunks/esmo_line_overrides.csv를 지침 청크 JSON에 적용한다.
# chunker_esmo._ebc_line은 문장 안 단어(neoadjuvant, adjuvant, residual disease …)로만 차수를 정해, 시점 단어가 없는
# EBC 문장은 any가 되어 수술 전 결정에도 검색됐다. 예: hrpos-5d1b15 'All luminal-like cancers should be treated with ET'는
# 단원 문맥상 수술 후 ET인데, 수술 전 결정(VH-B0003)에서 단독 ET 후보로 인용됐다 (B #195 부탁, 2026-12-02).
# 보정표의 값이 규칙보다 앞선다 (esmo_algorithm_review.csv, esmo_chunk_roles.csv와 같은 방식). chunker_esmo도 저장 전에 적용한다.
# 바꾼 뒤에는 run_indexing으로 색인을 다시 만들어야 검색에 반영된다 (차수는 검색 필터·점수에 쓰인다).
import argparse
import csv
import json

from .chunk_common import CHUNKS_DIR

OVERRIDES_CSV = CHUNKS_DIR / "esmo_line_overrides.csv"
LINES = ("neoadjuvant", "adjuvant", "1L", "2L", ">=3L", "any")


def load_overrides(path=None) -> dict:
    """chunk_id → 차수 목록. line 칸은 차수 하나 또는 '|'로 나눈 여러 개."""
    path = path or OVERRIDES_CSV
    if not path.exists():
        return {}
    out = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            values = [v.strip() for v in row["line"].split("|") if v.strip()]
            bad = [v for v in values if v not in LINES]
            if not values or bad:
                raise ValueError(f"{path.name}: {row['chunk_id']}의 line '{row['line']}'은 {LINES} 중에서 골라야 함")
            out[row["chunk_id"]] = values
    return out


def apply_line_overrides(chunks: list[dict], overrides: dict = None) -> int:
    """보정표에 있는 청크의 line을 바꾼다. 바꾼 청크 수."""
    overrides = load_overrides() if overrides is None else overrides
    changed = 0
    for c in chunks:
        new = overrides.get(c.get("chunk_id"))
        if new is not None and c.get("line") != new:
            c["line"] = new
            changed += 1
    return changed


def main(argv=None):
    ap = argparse.ArgumentParser(description="청크 차수(line) 보정표를 지침 청크 JSON에 적용")
    ap.add_argument("--check", action="store_true", help="파일을 바꾸지 않고 바뀔 청크 수만 출력")
    args = ap.parse_args(argv)
    path = CHUNKS_DIR / "esmo_chunks.json"
    chunks = json.loads(path.read_text(encoding="utf-8"))
    overrides = load_overrides()
    missing = sorted(set(overrides) - {c["chunk_id"] for c in chunks})
    if missing:
        raise SystemExit(f"보정표에 있는데 청크 파일에 없는 ID: {missing}")
    changed = apply_line_overrides(chunks, overrides)
    if changed and not args.check:
        path.write_text(json.dumps(chunks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{path.name}: 보정표 {len(overrides)}개 중 line이 바뀌는 청크 {changed}개" + (" (저장 안 함)" if args.check else ""))


if __name__ == "__main__":
    main()
