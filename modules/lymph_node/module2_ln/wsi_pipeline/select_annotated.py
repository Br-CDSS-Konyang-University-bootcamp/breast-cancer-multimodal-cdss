"""주석 영역 버전용: 조직 전체 패치 중 '종양 표시 안' 패치 고르기

- 패치 중심점이 주석 json의 positive 다각형 중 하나라도 안에 있으면 종양 표시 패치(in_tumor = 1)
- 행 순서는 outputs/coords_v2/{환자번호}.csv와 같다 → 특징 .h5의 행 순서와도 같으므로,
  MIL 학습에서 in_tumor == 1인 행만 골라 쓰면 '주석 영역 버전'이 된다 (특징을 다시 뽑을 필요 없음)
- 346번처럼 주석 좌표가 이미지 밖으로 많이 나간 슬라이드는 status에 표시하고 in_tumor를 모두 0으로 둔다

출력
- outputs/annotated_v2/{환자번호}.csv : x, y, in_tumor
- outputs/annotated_v2/summary.csv    : 슬라이드별 패치 수 · 종양 표시 패치 수 · 다각형 수 · 상태,
                                        원저자 종양 패치 중심이 다각형 안에 드는 비율(검산용. 원저자는 다각형을 감싼 사각형에서
                                        빈 곳 30% 이하인 패치를 골라서 가장자리 패치는 밖일 수 있음 → 대부분 0.8 이상이면 정상)

실행: python wsi_pipeline/select_annotated.py   (CPU, 몇 분)
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import WSI_DIR, AUTHOR_PATCH_DIR, COORDS_DIR, OUT_DIR
from wsi_pipeline.author_patches import author_patch_positions

Image.MAX_IMAGE_PIXELS = None
PATCH = 256
OUTSIDE_MAX = 0.10      # 꼭짓점의 10% 넘게 이미지 밖이면 주석 오류로 봄 (346번)
EXCLUDE = {"346"}       # 1주차에 주석 실험에서 빼기로 한 슬라이드 (이미지 4,128 × 4,586, 주석 좌표가 이미지 밖)
OUT = OUT_DIR / "annotated_v2"


def load_polygons(pid):
    jf = WSI_DIR / f"{pid}.json"
    if not jf.exists():
        return []
    ann = json.loads(jf.read_text(encoding="utf-8"))
    return [np.asarray(r["vertices"], dtype=float) for r in ann.get("positive", []) if len(r.get("vertices", [])) >= 3]


def points_in_polygon(pts, poly):
    """여러 점이 다각형 안에 있는지 한 번에 판정 (ray casting). pts: (N, 2) → (N,) bool"""
    x, y = pts[:, 0:1], pts[:, 1:2]                 # (N, 1)
    xs, ys = poly[:, 0][None], poly[:, 1][None]     # (1, E)
    xj, yj = np.roll(xs, 1, axis=1), np.roll(ys, 1, axis=1)
    crosses = ((ys > y) != (yj > y)) & (x < (xj - xs) * (y - ys) / (yj - ys + 1e-12) + xs)
    return crosses.sum(axis=1) % 2 == 1


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    pids = sorted((p.stem for p in COORDS_DIR.glob("*.csv")), key=int)
    rows = []
    for k, pid in enumerate(pids, 1):
        coords = pd.read_csv(COORDS_DIR / f"{pid}.csv")[["x", "y"]].to_numpy()
        polys = load_polygons(pid)
        W, H = Image.open(WSI_DIR / f"{pid}.jpg").size     # 크기만 읽음 (디코딩 안 함)
        status = "ok"
        if pid in EXCLUDE:
            status = "excluded"
        elif not polys:
            status = "no_annotation"
        else:
            allv = np.concatenate(polys)
            out_frac = np.mean((allv[:, 0] < 0) | (allv[:, 1] < 0) | (allv[:, 0] > W) | (allv[:, 1] > H))
            if out_frac > OUTSIDE_MAX:
                status = f"outside_image({out_frac:.0%})"
        inside = np.zeros(len(coords), dtype=bool)
        if status == "ok" and len(coords):
            centers = coords + PATCH / 2
            for poly in polys:
                inside |= points_in_polygon(centers, poly)
        pd.DataFrame({"x": coords[:, 0], "y": coords[:, 1], "in_tumor": inside.astype(int)}).to_csv(OUT / f"{pid}.csv", index=False)

        # 검산: 원저자 종양 패치의 중심이 다각형 안에 드는 비율 (다각형 판정이 맞으면 대부분 0.8 이상)
        auth = author_patch_positions(pid, WSI_DIR, AUTHOR_PATCH_DIR) if status == "ok" else []
        if auth:
            ac = np.asarray(auth, dtype=float) + PATCH / 2
            a_in = np.zeros(len(ac), dtype=bool)
            for poly in polys:
                a_in |= points_in_polygon(ac, poly)
            author_in = round(float(a_in.mean()), 3)
        else:
            author_in = None
        rows.append({"pid": pid, "n_patches": len(coords), "n_tumor": int(inside.sum()),
                     "tumor_frac": round(float(inside.mean()), 3) if len(coords) else 0.0,
                     "n_polygons": len(polys), "status": status, "author_in_poly": author_in})
        if k % 100 == 0:
            print(f"{k}/{len(pids)} 완료")

    s = pd.DataFrame(rows)
    s.to_csv(OUT / "summary.csv", index=False)
    ok = s[s["status"] == "ok"]
    print("\n===== 요약 =====")
    print(f"슬라이드 {len(s)}장 | 상태 정상 {len(ok)}장 | 그 밖: {s[s['status'] != 'ok'][['pid', 'status']].values.tolist()}")
    print(f"종양 표시 패치 수: 중앙값 {ok['n_tumor'].median():.0f}장 · 평균 {ok['n_tumor'].mean():.0f}장 | "
          f"패치 기준 종양 표시 비율 중앙값 {ok['tumor_frac'].median():.1%}")
    print("종양 표시 패치 0장:", ok[ok["n_tumor"] == 0]["pid"].tolist())
    print("종양 표시 패치 10장 미만:", ok[(ok["n_tumor"] > 0) & (ok["n_tumor"] < 10)]["pid"].tolist())
    print(f"검산 · 원저자 패치 중심이 다각형 안: 평균 {ok['author_in_poly'].mean():.1%} "
          f"(70% 미만 슬라이드: {ok[ok['author_in_poly'] < 0.7]['pid'].tolist()[:20]})")
    print("저장 위치:", OUT)


if __name__ == "__main__":
    main()
