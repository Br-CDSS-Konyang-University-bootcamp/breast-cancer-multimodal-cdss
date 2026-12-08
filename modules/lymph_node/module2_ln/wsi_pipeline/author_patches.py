"""원저자(BALNMP) 패치 위치 계산과 포함률 측정

패치 이름: {환자번호}_{종양영역번호}_{가로위치}_{세로위치}.jpg
- 종양영역번호 = 주석 json 'positive' 목록의 '순서' (이름 아님, 260번으로 확인)
- 위치 = 해당 종양 영역을 감싸는 사각형의 왼쪽 위 모서리 기준 오프셋
"""
import json

PATCH = 256


def author_patch_positions(pid, wsi_dir, author_patch_dir):
    """원저자 패치들의 원본 해상도 왼쪽 위 좌표 목록"""
    jf, pdir = wsi_dir / f"{pid}.json", author_patch_dir / str(pid)
    if not jf.exists() or not pdir.exists():
        return []
    ann = json.loads(jf.read_text(encoding="utf-8"))
    org = {
        i: (min(x for x, _ in r["vertices"]), min(y for _, y in r["vertices"]))
        for i, r in enumerate(ann.get("positive", []))
    }
    res = []
    for f in pdir.glob("*.jpg"):
        p = f.stem.split("_")
        if len(p) == 4 and int(p[1]) in org:
            ox, oy = org[int(p[1])]
            res.append((ox + int(p[2]), oy + int(p[3])))
    return res


def coverage(ax, ay, ours, patch=PATCH):
    """원저자 패치 면적 중 우리 선택 칸들이 덮는 비율 (걸치는 칸 최대 4개 모두 확인)"""
    c = 0
    for gx in ((ax // patch) * patch, (ax // patch + 1) * patch):
        for gy in ((ay // patch) * patch, (ay // patch + 1) * patch):
            if (gx, gy) in ours:
                c += max(0, min(ax + patch, gx + patch) - max(ax, gx)) * \
                     max(0, min(ay + patch, gy + patch) - max(ay, gy))
    return c / patch ** 2
