"""환자 리포트 그림 한 장: [히트맵 (유전자 272개 × 발현 차이 · 가중치)] [요약 상자 ①②③ / ① 발현 차이 / ② 가중치 / ③ 기여]
[기여 Top 10 / type별 기여 합]. 계산은 c2_report.py가 하고, 여기서는 그리기만 한다.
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
from matplotlib.patches import FancyBboxPatch, Patch  # noqa: E402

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
W_RISK, W_SAFE = "#8c510a", "#01665e"  # 가중치 전용: 재발 위험 유전자 / 재발 저해 유전자
K, TOPN = 4, 10


def draw(r, out):
    """r: title(str), conds([(글, 통과)]), prob, low_prob, n_low, hr, dz · dc · w · typ (유전자 Series), gene_r_median, note."""
    dz, dc, w, typ, prob = r["dz"], r["dc"], r["w"], r["typ"], r["prob"]
    ts = dc.groupby(typ).sum().reindex(ORDER)
    grp = "저위험 (< 5%)" if prob < .05 else "중간 위험 (5–10%)" if prob < .10 else "고위험 (≥ 10%)"
    pc = RISK if prob >= .10 else MID if prob >= .05 else SAFE
    all_genes, sel = [], []
    for t in ORDER:
        d = dc[typ == t]
        all_genes += list(d.sort_values(ascending=False).index)
        sel += list(d.reindex(d.abs().sort_values(ascending=False).index).head(K).index)
    n, xs = len(sel), np.arange(len(sel))
    bounds = np.cumsum([sum(typ[g] == t for g in sel) for t in ORDER])

    fig = plt.figure(figsize=(30, 19))
    outer = fig.add_gridspec(1, 3, width_ratios=[1.25, 3.4, 1.35], wspace=0.16, left=0.115, right=0.985, top=0.97, bottom=0.07)

    # ---------- 왼쪽: 히트맵 ----------
    lg = outer[0].subgridspec(2, 1, height_ratios=[1, 0.012], hspace=0.05)
    ax = fig.add_subplot(lg[0])
    M = np.c_[dz[all_genes] / dz.abs().max(), w[all_genes] / w.abs().max()]
    im = ax.imshow(M, aspect="auto", cmap=LinearSegmentedColormap.from_list("bwr", [SAFE, "#f4f4f4", RISK]),
                   vmin=-1, vmax=1, interpolation="nearest")
    ax.set_xticks([0, 1])
    ax.set_xticklabels(["발현 차이\n(저위험 = 0)", "가중치"], fontsize=11)
    ax.tick_params(axis="x", top=True, labeltop=True, bottom=False, labelbottom=False)
    ax.set_yticks(range(len(all_genes)))
    ax.set_yticklabels(all_genes, fontsize=4.3)
    ax.tick_params(axis="y", length=0, pad=2)
    ax.axvline(.5, color="white", lw=3)
    start, tr = 0, ax.get_yaxis_transform()
    for t in ORDER:
        k = int((typ == t).sum())
        y0, y1 = start - .45, start + k - .55
        ax.plot([-0.17, -0.17], [y0, y1], color=COL[t], lw=6, clip_on=False, solid_capstyle="butt", transform=tr)
        ax.text(-0.2, (y0 + y1) / 2, f"{t}\n({k}개)", ha="right", va="center", fontsize=10, clip_on=False, transform=tr)
        if start:
            ax.axhline(start - .5, color="black", lw=1.5)
        start += k
    for sp in ax.spines.values():
        sp.set_visible(False)
    cb = fig.colorbar(im, cax=fig.add_subplot(lg[1]), orientation="horizontal")
    cb.set_ticks([-1, 0, 1])
    cb.ax.tick_params(labelsize=9)
    cb.ax.text(1.0, -2.4, "+ 발현: 저위험보다 많음\n+ 가중치: 재발 위험 유전자", transform=cb.ax.transAxes, fontsize=9, color=RISK, ha="right", va="top")
    cb.ax.text(0.0, -2.4, "- 발현: 저위험보다 적음\n- 가중치: 재발 저해 유전자", transform=cb.ax.transAxes, fontsize=9, color=SAFE, ha="left", va="top")

    # ---------- 가운데 위: 요약 상자 ----------
    mg = outer[1].subgridspec(5, 1, height_ratios=[2.0, 0.22, 1.5, 1.15, 1.6], hspace=0.3)
    h = fig.add_subplot(mg[0])
    h.axis("off")
    h.set_xlim(0, 1)
    h.set_ylim(0, 1)

    def box(x, y, bw, bh):
        h.add_patch(FancyBboxPatch((x, y), bw, bh, boxstyle="round,pad=0,rounding_size=0.015", fc="white", ec="#c9c9c9", lw=1.2,
                                   transform=h.transAxes, mutation_aspect=0.3))

    def num(x, y, k):
        h.text(x, y, str(k), ha="center", va="center", fontsize=11, color="white", weight="bold",
               bbox=dict(boxstyle="circle,pad=0.3", fc="#3b3f8f", ec="none"))

    def pills(x, y, items, fs=11):
        for text, fc, tc in items:
            tt = h.text(x, y, text, ha="left", va="center", fontsize=fs, color=tc, bbox=dict(boxstyle="round,pad=0.35", fc=fc, ec="none"))
            fig.canvas.draw()
            x = tt.get_window_extent().transformed(h.transAxes.inverted()).x1 + .018

    h.text(0, 1.0, r["title"], fontsize=15, va="top", color="#222222", weight="bold")
    # ① 실행 조건
    box(0.002, .74, .99, .15)
    num(.025, .815, 1)
    h.text(.05, .815, "실행 조건", fontsize=12, va="center", color="#333333")
    pills(.14, .815, [(("✓ " if ok else "✗ ") + t, "#e3f2e6" if ok else "#fbe3e3", "#1e7a34" if ok else RISK) for t, ok in r["conds"]])
    # ② 10년 원격 재발 확률
    box(0.002, 0.003, .44, .68)
    num(.025, .63, 2)
    h.text(.05, .63, "10년 원격 재발 확률", fontsize=12, va="center", color="#333333")
    h.text(.05, .555, "수술 후 10년 안에 먼 장기로 전이될 확률", fontsize=9.5, va="center", color="#777777")
    h.text(.03, .42, f"{100 * prob:.1f}%", fontsize=40, va="center", color=pc, weight="bold")
    pills(.25, .42, [(grp, {RISK: "#fbe3e3", SAFE: "#e3ecf8"}.get(pc, "#fdf0d5"), pc)], fs=12)
    x0, sw = .03, .38 / 3
    for i, (lab, fc_) in enumerate([("저 (< 5%)", "#e3f2e6"), ("중 (5–10%)", "#fdf0d5"), ("고 (≥ 10%)", "#fbe3e3")]):
        h.add_patch(plt.Rectangle((x0 + i * sw, .19), sw - .004, .07, fc=fc_, ec="none", transform=h.transAxes))
        h.text(x0 + (i + .5) * sw, .145, lab, ha="center", va="center", fontsize=10.5, color="#333333")
    pos = prob / .05 if prob < .05 else 1 + (prob - .05) / .05 if prob < .10 else min(2 + (prob - .10) / .10, 2.97)
    mx = x0 + pos * sw
    h.plot([mx, mx], [.18, .27], color="#111111", lw=3, transform=h.transAxes)
    h.text(mx, .285, f"{100 * prob:.1f}%", ha="center", va="bottom", fontsize=10, color="#111111", weight="bold")
    h.text(.03, .05, f"저위험 환자 평균 {100 * r['low_prob']:.1f}%   ·   H&E 기반 연구용 추정치 (Oncotype 결과 아님)",
           fontsize=9.5, va="center", color="#777777")
    # ③ 확률 근거
    box(.47, 0.003, .522, .68)
    num(.495, .63, 3)
    h.text(.52, .63, "확률 근거: H&E로 예측한 유전자 type", fontsize=12, va="center", color="#333333")
    h.text(.50, .5, "재발 점수 (저위험 평균 대비)", fontsize=11, va="center", color="#555555")
    h.text(.97, .5, f"{dc.sum():+.2f} SD  ·  재발 위험 약 {r['hr']:.1f}배", fontsize=13, va="center", ha="right", color=pc, weight="bold")
    h.text(.50, .37, "점수를 올린 type", fontsize=11, va="center", color="#555555")
    pills(.66, .37, [(f"{t} {v:+.2f}", "#fbe3e3", RISK) for t, v in ts[ts > 0].sort_values(ascending=False).head(3).items()], fs=10.5)
    h.text(.50, .24, "점수를 낮춘 type", fontsize=11, va="center", color="#555555")
    pills(.66, .24, [(f"{t} {v:+.2f}", "#e3ecf8", SAFE) for t, v in ts[ts < 0].sort_values().head(3).items()], fs=10.5)
    if r.get("note"):
        h.text(.50, .09, r["note"], fontsize=9.5, va="center", color="#777777")

    # ---------- 가운데 아래: ① ② ③ ----------
    a0 = fig.add_subplot(mg[1])
    x0 = 0
    for t, b in zip(ORDER, bounds):
        a0.add_patch(plt.Rectangle((x0 - .5, 0), b - x0, 1, color=COL[t], ec="white", lw=2))
        a0.text((x0 + b) / 2 - .5, .5, t, ha="center", va="center", fontsize=9.5, color="white", weight="bold")
        x0 = b
    a0.set_xlim(-.5, n - .5)
    a0.set_ylim(0, 1)
    a0.axis("off")

    def style(a, title):
        for b in bounds[:-1]:
            a.axvline(b - .5, color="#e2e2e2", lw=1, zorder=0)
        for sp in ("top", "right"):
            a.spines[sp].set_visible(False)
        a.set_title(title, fontsize=13, loc="left", pad=6)
        a.tick_params(labelsize=9)

    def sym(a, v):
        m = np.abs(v).max() * 1.4
        a.set_ylim(-m, m)
        a.axhline(0, color="#555555", lw=1.2)

    def updown(a, up, down, fs):
        y = a.get_ylim()[1]
        a.text(n - .5, y * .97, up, ha="right", va="top", fontsize=fs, color=RISK)
        a.text(n - .5, -y * .97, down, ha="right", va="bottom", fontsize=fs, color=SAFE)

    a1 = fig.add_subplot(mg[2], sharex=a0)
    a1.bar(xs, dz[sel], width=.62, color=[RISK if v > 0 else SAFE for v in dz[sel]])
    sym(a1, dz[sel])
    style(a1, "① 유전자 발현 차이 (0 = 저위험 환자 평균, SD 단위)")
    updown(a1, "▲ 저위험 환자보다 많이 발현", "▼ 저위험 환자보다 적게 발현", 10)
    a1.tick_params(labelbottom=False)

    a2 = fig.add_subplot(mg[3], sharex=a0)
    wv = w[sel] / w.abs().max()
    a2.bar(xs, wv, width=.62, color=[W_RISK if v > 0 else W_SAFE for v in wv])
    a2.set_ylim(-1.2, 1.2)
    a2.axhline(0, color="#555555", lw=1.2)
    style(a2, "② 가중치 (가장 큰 유전자 = 1)")
    a2.tick_params(labelbottom=False)
    a2.legend(handles=[Patch(color=W_RISK, label="재발 위험 유전자의 가중치 (많이 발현될수록 재발 위험 ↑)"),
                       Patch(color=W_SAFE, label="재발 저해 유전자의 가중치 (많이 발현될수록 재발 위험 ↓)")],
              loc="lower right", bbox_to_anchor=(1, 1.0), ncol=2, fontsize=10, frameon=False, handlelength=1.5)

    a3 = fig.add_subplot(mg[4], sharex=a0)
    a3.bar(xs, dc[sel], width=.62, color=[RISK if v > 0 else SAFE for v in dc[sel]])
    sym(a3, dc[sel])
    style(a3, "③ 재발 점수에 기여한 유전자 (① × ②, 점수 SD 단위)")
    updown(a3, "▲ 재발 점수를 올림", "▼ 재발 점수를 낮춤", 11)
    a3.set_xticks(xs)
    a3.set_xticklabels(sel, rotation=90, fontsize=9.5)

    # ---------- 오른쪽: Top 10 · type별 ----------
    rg = outer[2].subgridspec(2, 1, height_ratios=[1.2, 1], hspace=0.22)

    def hbars(a, v, labels, fmt, fs):
        a.barh(range(len(v)), v, color=[RISK if x > 0 else SAFE for x in v], height=.6)
        a.set_yticks(range(len(v)))
        a.set_yticklabels(labels, fontsize=11)
        a.axvline(0, color="#555555", lw=1.2)
        lim = v.abs().max() * 1.35
        a.set_xlim(-lim, lim)
        a.set_xticks([])
        for i, x in enumerate(v):
            a.text(x, i, f" {x:{fmt}} ", va="center", ha="left" if x > 0 else "right", fontsize=fs)
        a.set_xlabel("← 재발 점수를 낮춤   |   올림 →", fontsize=10)
        for sp in ("top", "right", "bottom"):
            a.spines[sp].set_visible(False)

    b1 = fig.add_subplot(rg[0])
    top = dc.reindex(dc.abs().sort_values(ascending=False).index).head(TOPN)[::-1]
    hbars(b1, top, [f"{g}  ({typ[g]})" for g in top.index], "+.3f", 9.5)
    b1.set_title(f"재발 점수 기여 Top {TOPN} 유전자 ({len(dc)}개 중)", fontsize=13, loc="left")

    b2 = fig.add_subplot(rg[1])
    o = ts.sort_values()
    hbars(b2, o, list(o.index), "+.2f", 10)
    for lab, t in zip(b2.get_yticklabels(), o.index):
        lab.set_bbox(dict(facecolor=COL[t], alpha=.25, edgecolor="none", pad=1.5))
    b2.set_title(f"type별 재발 점수 기여 합 (총 {o.sum():+.2f} SD)", fontsize=13, loc="left")

    fig.text(0.115, 0.012, f"0 = 저위험 환자 평균 (TCGA HR+/HER2- 중 H&E 확률 < 5%인 {r['n_low']}명).  발현은 H&E 슬라이드에서 예측한 값 "
             f"(유전자별 예측 정확도 중앙값 r {r['gene_r_median']:.2f}).  가운데 그래프 = type마다 재발 점수 기여(절댓값)가 큰 유전자 {K}개, "
             f"왼쪽 히트맵 = {len(dc)}개 전체.", fontsize=10, color="#555555")
    if isinstance(out, (str, Path)):   # 파일 경로가 아니면(BytesIO 등) 그대로 씀
        Path(out).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=110)
    plt.close(fig)
