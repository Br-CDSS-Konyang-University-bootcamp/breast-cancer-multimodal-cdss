from pathlib import Path
import json

root = Path(r"C:\workspace\BCNB")

# 1. 주석(json) 안쪽 구조 보기 - 1번 환자
ann = json.loads((root / "WSIs" / "1.json").read_text(encoding="utf-8"))
for key in ["positive", "negative"]:
    v = ann[key]
    print(key, "→ 종류:", type(v).__name__, "/ 개수:", len(v))
    if len(v) > 0:
        first = v[0]
        print("   첫 항목 종류:", type(first).__name__)
        print("   첫 항목 앞부분:", str(first)[:300])

# 2. 분할 목록 점검: 합계 1,058명, 겹치는 환자 없음
ids = {}
for name in ["train", "val", "test"]:
    ids[name] = set((root / "dataset-splitting" / f"{name}_id.txt").read_text().split())
    print(name, len(ids[name]), "명")
print("합계:", sum(len(s) for s in ids.values()))
print("겹침:", len(ids["train"] & ids["val"]), len(ids["train"] & ids["test"]), len(ids["val"] & ids["test"]))