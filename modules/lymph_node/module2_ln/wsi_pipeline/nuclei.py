"""핵 분할 공용 함수 — HoVer-Net (PanNuke, TIAToolbox hovernet_fast-pannuke)

- 모델은 0.25 μm/px(40배)로 학습. BCNB는 배율 정보가 없어 checks/check_nuclei.py로 시험한 결과
  **×1.5로 키워 넣는다** (SCALE, 2026-11-26 바로잡음). 11-19에는 교과서 림프구 핵 크기(6–8 µm)를 기준으로 ×2.5를 골랐으나,
  배율을 정확히 아는 TCGA에서 이 모델이 재는 림프구 핵 지름은 4.5 µm(17.9px)였다 (tcga/check_scale.py).
  BCNB에서 같은 지름이 되는 배율은 ×1.53 → BCNB 약 0.38 µm/px. ×2.5 결과(outputs/cells/{run}_x2.5)는 비교용으로 남긴다.
- 세포 종류: 1 종양세포(Neoplastic) · 2 염증세포 · 3 결합조직 · 4 괴사 · 5 정상 상피(Non-neoplastic epithelial).
  종양세포와 정상 상피의 구분은 흔들리므로 둘을 합친 '상피 세포'를 주 지표로 쓴다.
- 설치: 별도 환경 module2_cell (module2 복제 + pip install tiatoolbox==2.1.3)
"""
import math

import numpy as np
from PIL import Image, ImageDraw

PATCH = 256          # BCNB 조각 (원본 픽셀)
IN, OUT_ = 256, 164  # HoVer-Net fast: 입력 256 → 가운데 164 출력
M = (IN - OUT_) // 2  # 46
SCALE = 1.5          # BCNB 조각을 키우는 배율 (TCGA 기준 핵 크기로 정함, 2026-11-26)
MODEL_MPP = 0.25     # 모델 해상도 (μm/px)
BATCH = 8            # 한 번에 GPU에 넣는 창 수
TYPES = {1: "Neoplastic", 2: "Inflammatory", 3: "Connective", 4: "Dead", 5: "Epithelial"}
COLORS = {1: (230, 30, 30), 2: (20, 170, 40), 3: (40, 90, 230), 4: (230, 200, 0), 5: (255, 140, 0)}


def load_model(device):
    from tiatoolbox.models.architecture import get_pretrained_model
    model, _ = get_pretrained_model("hovernet_fast-pannuke")
    return model.to(device).eval()


def crop_white(img, box):
    """슬라이드 밖은 흰색으로 채워 자르기"""
    x0, y0, x1, y1 = box
    tile = Image.new("RGB", (x1 - x0, y1 - y0), (255, 255, 255))
    cx0, cy0, cx1, cy1 = max(x0, 0), max(y0, 0), min(x1, img.width), min(y1, img.height)
    if cx1 > cx0 and cy1 > cy0:
        tile.paste(img.crop((cx0, cy0, cx1, cy1)), (cx0 - x0, cy0 - y0))
    return tile



def segment(model, img, x, y, s, device):
    """조각 (x, y)를 s배로 키워 핵 분할 → (조각 그림 T×T, 인스턴스 지도, 종류 지도)"""
    import torch
    from tiatoolbox.models.architecture.hovernet import HoVerNet
    T = round(PATCH * s)                                   # 키운 조각 크기
    m = math.ceil(M / s) + 1                               # 원본에서 더 잘라 올 여백
    region = crop_white(img, (x - m, y - m, x + PATCH + m, y + PATCH + m))
    R = round((PATCH + 2 * m) * s)
    region = np.array(region.resize((R, R), Image.BICUBIC))
    off = round(m * s)                                     # 키운 그림에서 조각이 시작하는 위치
    a0 = off - M                                           # 첫 창의 시작 (출력이 off부터 덮도록)
    n = math.ceil(T / OUT_)
    need = a0 + (n - 1) * OUT_ + IN
    canvas = np.full((max(need, R), max(need, R), 3), 255, np.uint8)
    canvas[:R, :R] = region
    starts = [a0 + k * OUT_ for k in range(n)]
    wins = [canvas[r:r + IN, c:c + IN] for r in starts for c in starts]
    parts = [model.infer_batch(model, torch.from_numpy(np.stack(wins[i:i + BATCH])), device=device)
             for i in range(0, len(wins), BATCH)]       # 창을 BATCH개씩 (GPU 메모리 절약)
    outs = [np.concatenate([q[h] for q in parts]) for h in range(len(parts[0]))]
    maps = []
    for o in outs:                                         # np (N,164,164,1), hv (…,2), tp (…,1)
        full = np.zeros((n * OUT_, n * OUT_, o.shape[-1]), np.float32)
        for k, (r, c) in enumerate([(i, j) for i in range(n) for j in range(n)]):
            full[r * OUT_:(r + 1) * OUT_, c * OUT_:(c + 1) * OUT_] = o[k]
        maps.append(full[:T, :T])
    inst = HoVerNet._proc_np_hv(maps[0], maps[1])
    tp = np.around(maps[2]).astype(np.uint8)
    return region[off:off + T, off:off + T], inst, tp



def overlay(tile, info):
    im = Image.fromarray(tile)
    d = ImageDraw.Draw(im)
    for v in info.values():
        pts = [tuple(map(float, p)) for p in np.asarray(v["contours"])]
        if len(pts) > 2:
            d.line(pts + [pts[0]], fill=COLORS.get(int(v["type"]), (0, 0, 0)), width=2)
    return im



def nucleus_table(inst, tp):
    """핵마다 (종류, 넓이 μm², 둥근 정도 0–1). 둥근 정도 = 4π·넓이 / 둘레² (1이면 원, 낮을수록 불규칙)"""
    from tiatoolbox.models.architecture.hovernet import HoVerNet
    info = HoVerNet.get_instance_info(inst, tp, verbose=False)
    ids, counts = np.unique(inst[inst > 0], return_counts=True)
    area = dict(zip(ids.tolist(), counts.tolist()))
    rows = []
    for k, v in info.items():
        a = area.get(int(k), 0)
        c = np.asarray(v["contours"], float)
        per = float(np.linalg.norm(np.diff(np.vstack([c, c[:1]]), axis=0), axis=1).sum()) if len(c) > 2 else 0.0
        rows.append({"type": int(v["type"]), "area_um2": a * MODEL_MPP ** 2,
                     "circularity": min(1.0, 4 * math.pi * a / per ** 2) if per > 0 else np.nan})
    return rows, info
