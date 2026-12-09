"""환자 리포트 그림 한 장: [히트맵 (유전자 272개 발현 차이)] [① 발현 차이 (색 = 재발 위험 · 저해 유전자) / ② 재발 점수 기여]
[기여 Top 10 / type별 기여 합]. 확률 · 실행 조건 · 결과 정리는 화면 카드에 있어 그림에는 넣지 않는다. 계산은 c2_report.py가 하고, 여기서는 그리기만 한다.
기준 0 = 저위험 환자(TCGA HR+/HER2−, H&E 확률 < 5%) 평균. 한글 글꼴: Malgun Gothic (Windows) 또는 Noto Sans CJK KR (conda font-ttf-noto-cjk).
"""
import sys
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

def korean_font():
    """Malgun Gothic이 없으면 conda Noto CJK 가변 글꼴에서 보통 · 굵게 고정 글꼴을 한 번 만들어 쓴다 (가변 글꼴 그대로는 가늘고 굵게가 안 됨)."""
    if any(f.name == "Malgun Gothic" for f in font_manager.fontManager.ttflist):
        return "Malgun Gothic"
    vf = Path(sys.prefix) / "fonts" / "NotoSansCJKkr-VF.ttf"
    if not vf.exists():
        return "DejaVu Sans"
    family, cache = "C2 Noto Sans KR", Path.home() / ".cache" / "c2_report_fonts"
    cache.mkdir(parents=True, exist_ok=True)
    for wght, style in ((400, "Regular"), (700, "Bold")):
        out = cache / f"C2NotoSansKR-{style}.ttf"
        if not out.exists():
            from fontTools.ttLib import TTFont
            from fontTools.varLib.instancer import instantiateVariableFont
            f = instantiateVariableFont(TTFont(vf), {"wght": wght})
            names = {1: family, 16: family, 2: style, 17: style, 4: f"{family} {style}", 6: f"C2NotoSansKR-{style}"}
            for rec in f["name"].names:
                if rec.nameID in names:
                    rec.string = names[rec.nameID]
            f["OS/2"].usWeightClass = wght
            f.save(out)
        font_manager.fontManager.addfont(str(out))
    return family


plt.rcParams["font.family"] = [korean_font(), "Segoe UI Symbol", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

ORDER = ["증식", "리보솜", "20q13 증폭", "면역", "기질", "에스트로겐", "섬모 · 내강 분화", "저증식 · 분화", "기타"]
COL = dict(zip(ORDER, ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647", "#9a9a9a"]))
RISK, SAFE, MID = "#c62f30", "#1757ac", "#d08a00"
W_RISK, W_SAFE = "#8c510a", "#01665e"  # 유전자 역할: 재발 위험 유전자 / 재발 저해 유전자 (가중치 부호)
K, TOPN = 4, 10


def draw(r, out):
    """r: title(str), conds([(글, 통과)]), prob, low_prob, n_low, hr, dz · dc · w · typ (유전자 Series), gene_r_median, note."""
    dz, dc, w, typ, prob = r["dz"], r["dc"], r["w"], r["typ"], r["prob"]
    ts = dc.groupby(typ).sum().reindex(ORDER)
    all_genes, sel = [], []
    for t in ORDER:
        d = dc[typ == t]
        all_genes += list(d.sort_values(ascending=False).index)
        sel += list(d.reindex(d.abs().sort_values(ascending=False).index).head(K).index)
    n, xs = len(sel), np.arange(len(sel))
    bounds = np.cumsum([sum(typ[g] == t for g in sel) for t in ORDER])

    fig = plt.figure(figsize=(30, 19))
    outer = fig.add_gridspec(1, 3, width_ratios=[0.7, 3.4, 1.4], wspace=0.24, left=0.105, right=0.985, top=0.945, bottom=0.07)

    # ---------- 왼쪽: 히트맵 (발현 차이, 유전자 이름 색 = 재발 위험 / 저해 유전자) ----------
    lg = outer[0].subgridspec(2, 1, height_ratios=[1, 0.012], hspace=0.05)
    ax = fig.add_subplot(lg[0])
    im = ax.imshow((dz[all_genes] / dz.abs().max()).to_numpy()[:, None], aspect="auto",
                   cmap=LinearSegmentedColormap.from_list("bwr", [SAFE, "#f4f4f4", RISK]), vmin=-1, vmax=1, interpolation="nearest")
    ax.set_xticks([0])
    ax.set_xticklabels(["발현 차이 (저위험 = 0)"], fontsize=11)
    ax.tick_params(axis="x", top=True, labeltop=True, bottom=False, labelbottom=False)
    ax.set_yticks(range(len(all_genes)))
    ax.set_yticklabels(all_genes, fontsize=4.3)
    for lab, g in zip(ax.get_yticklabels(), all_genes):
        lab.set_color(W_RISK if w[g] > 0 else W_SAFE)
    ax.tick_params(axis="y", length=0, pad=2)
    start, tr = 0, ax.get_yaxis_transform()
    for t in ORDER:
        k = int((typ == t).sum())
        y0, y1 = start - .45, start + k - .55
        ax.plot([-0.16, -0.16], [y0, y1], color=COL[t], lw=6, clip_on=False, solid_capstyle="butt", transform=tr)
        ax.text(-0.22, (y0 + y1) / 2, f"{t}\n({k}개)", ha="right", va="center", fontsize=10, clip_on=False, transform=tr)
        if start:
            ax.axhline(start - .5, color="black", lw=1.5)
        start += k
    for sp in ax.spines.values():
        sp.set_visible(False)
    cb = fig.colorbar(im, cax=fig.add_subplot(lg[1]), orientation="horizontal")
    cb.set_ticks([-1, 0, 1])
    cb.ax.tick_params(labelsize=9)
    cb.ax.text(1.0, -2.4, "저위험보다 많음 +", transform=cb.ax.transAxes, fontsize=9, color=RISK, ha="right", va="top")
    cb.ax.text(0.0, -2.4, "- 저위험보다 적음", transform=cb.ax.transAxes, fontsize=9, color=SAFE, ha="left", va="top")
    ax.text(0.5, 1.045, "유전자 이름 색", transform=ax.transAxes, fontsize=10, color="#555555", ha="center", va="bottom")
    ax.text(0.0, 1.025, "■ 재발 위험 유전자", transform=ax.transAxes, fontsize=10, color=W_RISK, ha="left", va="bottom", weight="bold")
    ax.text(1.0, 1.025, "■ 재발 저해 유전자", transform=ax.transAxes, fontsize=10, color=W_SAFE, ha="right", va="bottom", weight="bold")

    # ---------- 가운데: type 띠 / ① 발현 차이 (색 = 재발 위험 · 저해 유전자) / ② 기여 ----------
    mg = outer[1].subgridspec(3, 1, height_ratios=[0.16, 2.2, 2.2], hspace=0.2)
    a0 = fig.add_subplot(mg[0])
    x0 = 0
    for t, b in zip(ORDER, bounds):
        a0.add_patch(plt.Rectangle((x0 - .5, 0), b - x0, 1, color=COL[t], ec="white", lw=2))
        a0.text((x0 + b) / 2 - .5, .5, t, ha="center", va="center", fontsize=12, color="white", weight="bold")
        x0 = b
    a0.set_xlim(-.5, n - .5)
    a0.set_ylim(0, 1)
    a0.axis("off")

    def style(a, title):
        for b in bounds[:-1]:
            a.axvline(b - .5, color="#e2e2e2", lw=1, zorder=0)
        for sp in ("top", "right"):
            a.spines[sp].set_visible(False)
        a.set_title(title, fontsize=16, loc="left", pad=6)
        a.tick_params(labelsize=9)

    def sym(a, v):
        m = np.abs(v).max() * 1.4
        a.set_ylim(-m, m)
        a.axhline(0, color="#555555", lw=1.2)

    def updown(a, up, down, fs, cu=RISK, cd=SAFE):
        y = a.get_ylim()[1]
        a.text(n - .5, y * .97, up, ha="right", va="top", fontsize=fs, color=cu)
        a.text(n - .5, -y * .97, down, ha="right", va="bottom", fontsize=fs, color=cd)

    a1 = fig.add_subplot(mg[1], sharex=a0)
    a1.bar(xs, dz[sel], width=.62, color=[W_RISK if w[g] > 0 else W_SAFE for g in sel])
    sym(a1, dz[sel])
    style(a1, "① 유전자 발현 차이 (0 = 저위험 환자 평균, SD 단위)")
    updown(a1, "▲ 저위험 환자보다 많이 발현", "▼ 저위험 환자보다 적게 발현", 12.5, "#555555", "#555555")
    a1.legend(handles=[Patch(color=W_RISK, label="재발 위험 유전자 (많이 발현될수록 재발 위험 ↑)"),
                       Patch(color=W_SAFE, label="재발 저해 유전자 (많이 발현될수록 재발 위험 ↓)")],
              loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, fontsize=13, frameon=False, handlelength=1.5,
              borderaxespad=0.2)
    a1.set_title(a1.get_title(loc="left"), fontsize=16, loc="left", pad=34)   # 제목 아래 줄에 범례
    a1.tick_params(labelbottom=False)

    a3 = fig.add_subplot(mg[2], sharex=a0)
    a3.bar(xs, dc[sel], width=.62, color=[RISK if v > 0 else SAFE for v in dc[sel]])
    sym(a3, dc[sel])
    style(a3, "② 재발 점수에 기여한 유전자 (발현 차이 × 유전자 가중치, 점수 SD 단위)")
    updown(a3, "▲ 재발 점수를 올림 (위험 유전자가 많거나 저해 유전자가 적음)", "▼ 재발 점수를 낮춤", 12.5)
    a3.set_xticks(xs)
    a3.set_xticklabels(sel, rotation=90, fontsize=9.5)
    for lab, g in zip(a3.get_xticklabels(), sel):
        lab.set_color(W_RISK if w[g] > 0 else W_SAFE)

    # ---------- 오른쪽: Top 10 · type별 ----------
    rg = outer[2].subgridspec(2, 1, height_ratios=[1.2, 1], hspace=0.22)

    def hbars(a, v, labels, fmt, fs):
        a.barh(range(len(v)), v, color=[RISK if x > 0 else SAFE for x in v], height=.6)
        a.set_yticks(range(len(v)))
        a.set_yticklabels(labels, fontsize=12.5)
        a.axvline(0, color="#555555", lw=1.2)
        lim = v.abs().max() * 1.35
        a.set_xlim(-lim, lim)
        a.set_xticks([])
        for i, x in enumerate(v):
            a.text(x, i, f" {x:{fmt}} ", va="center", ha="left" if x > 0 else "right", fontsize=fs)
        a.set_xlabel("← 재발 점수를 낮춤   |   올림 →", fontsize=12.5)
        for sp in ("top", "right", "bottom"):
            a.spines[sp].set_visible(False)

    b1 = fig.add_subplot(rg[0])
    top = dc.reindex(dc.abs().sort_values(ascending=False).index).head(TOPN)[::-1]
    hbars(b1, top, [f"{g}  ({typ[g]})" for g in top.index], "+.3f", 9.5)
    b1.set_title(f"재발 점수 기여 Top {TOPN} 유전자 ({len(dc)}개 중)", fontsize=16, loc="left")

    b2 = fig.add_subplot(rg[1])
    o = ts.sort_values()
    hbars(b2, o, list(o.index), "+.2f", 10)
    for lab, t in zip(b2.get_yticklabels(), o.index):
        lab.set_bbox(dict(facecolor=COL[t], alpha=.25, edgecolor="none", pad=1.5))
    b2.set_title(f"type별 재발 점수 기여 합 (총 {o.sum():+.2f} SD)", fontsize=16, loc="left")

    fig.text(0.105, 0.012, f"0 = 저위험 환자 평균 (TCGA HR+/HER2- 중 H&E 확률 < 5%인 {r['n_low']}명).  발현은 H&E 슬라이드에서 예측한 값 "
             f"(유전자별 예측 정확도 중앙값 r {r['gene_r_median']:.2f}).  가운데 그래프 = type마다 재발 점수 기여(절댓값)가 큰 유전자 {K}개, "
             f"왼쪽 히트맵 = {len(dc)}개 전체.", fontsize=10, color="#555555")
    if isinstance(out, (str, Path)):   # 파일 경로가 아니면(BytesIO 등) 그대로 씀
        Path(out).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=110)
    plt.close(fig)
