"""4-B entry point: query patient -> similar past patients as JSON (schemas/similar_patients.schema.json).

    from retrieval.api import load, query_vector, find_similar, render_card
    db = load("db/hoptimus_v7")
    vec = query_vector(db, embed_h5("new.h5"), site_raws=[embed_h5(p) for p in same_hospital_h5s])
    result = find_similar(db, {"subtype": "HR+/HER2-", "pt_group": "T2", "pn_group": "N1"}, vec, k=5)
    print(render_card(result))

Embeddings (4B_작업정리.md 3-21, 3-22):
  vec_center5  default: matched vector minus its hospital's mean (fewer same-hospital neighbours).
               The query is centred with the mean of other slides from its own hospital (site_raws);
               with no site slides it is only standardised.
  vec_matched  plain matched-tile vector
  vec_learned  6 predicted tumour traits (auxiliary "most similar tumour" view)
No slide: query_vec=None keeps the clinical filter and orders candidates by clinical closeness.
Counts only are given in `summary` (no rates), so the result is not read as a prediction.
Element-wise maths only (no BLAS), so it runs on the team laptop.
"""
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import db as dbm
from . import treatment as trt
from .search import FILTER_SETS, candidates, search

VERSION = "0.6"  # 0.6: treatment.timeline (drug start/end days for the panel chart); 0.5: query.slide_tiles, all-tile fallback (3-43); 0.4: clinical group (3-35)
DEFAULT_EMBEDDING = "vec_center5"
DEFAULT_K = 10  # 3-26: H&E + age ranking with 10 neighbours, chosen on TCGA, confirmed on METABRIC
CENTER_LAMBDA = 5
WARNING = ("과거 사례이며 현재 치료 권고가 아닙니다. TCGA-BRCA(2000년대 미국) 진료 기록이라 지금의 치료 기준과 다를 수 있습니다. "
           "사진은 같은 아형·병기 안에서 종양 성격이 비슷한 환자를 앞에 세우는 데만 쓰며, 치료나 재발을 예측하지 않습니다.")
OLD_AGE = 65  # 3-35 plan D: age split only inside HR+/HER2-
GROUP_RULE = "임상 군(3-35 D안): HER2+(HR+·HR- 합침) / HR+/HER2- / TNBC × 림프절 N0·N+, HR+/HER2-만 65세 기준으로 나눔"
FILTER_WORDS = {"subtype": "아형", "pt_group": "종양 크기(pT)", "pn_group": "림프절(pN)"}
EMBEDDING_WORDS = {"vec_center5": "사진(병원 차이 보정)", "vec_matched": "사진", "vec_learned": "사진에서 읽은 종양 성격",
                   None: "사진 없음 (임상 조건만)"}


class DB:
    def __init__(self, path: Path, pts: pd.DataFrame, emb: dict):
        self.path, self.pts, self.emb = Path(path), pts, emb

    def default_embedding(self) -> str:
        return DEFAULT_EMBEDDING if DEFAULT_EMBEDDING in self.emb else "vec_matched"


def _timeline(r) -> list[dict]:
    """Each drug record with days from diagnosis (None = not recorded), for the panel's treatment chart."""
    tl = r.get("drug_timeline") if hasattr(r, "get") else None
    return [{"drug": x["drug"], "group": x["group"], "start_day": x["start"], "end_day": x["end"]}
            for x in trt.parse(tl)]


def load(path) -> DB:
    pts, emb = dbm.load(Path(path))
    return DB(path, pts, emb)


def embed_h5_info(h5_path, purity=None, fallback: bool = True) -> dict:
    """Slide vector of a team .h5 (features, tumor_ratio, n_cells), L2-normalised, and which tiles made it.

    Tumour tiles by the 4-B rule ('matched') first. If no tile passes (no tile with >= 50 tumour nuclei) and
    `fallback` is on, all tissue tiles are used instead: on other hospitals' slides CellViT often finds few
    tumour nuclei (BCNB external check, 44% failed; all tiles still beat random, 4B_작업정리.md 3-43).
    Returns {"vector", "tiles": "matched" | "all", "n_tiles"}.
    """
    vecs = dbm.slide_vectors(Path(h5_path), purity)
    mode = "matched"
    if vecs["matched"][0] is None:
        if not fallback:
            raise ValueError(f"no tile passes the 'matched' rule (no tile with >= {dbm.MIN_NEOPLASTIC} tumour nuclei)")
        mode = "all"
    v, n = vecs[mode]
    if v is None:
        raise ValueError("the .h5 has no tiles")
    return {"vector": dbm.l2(v[None])[0], "tiles": mode, "n_tiles": int(n)}


def embed_h5(h5_path, purity=None, fallback: bool = True) -> np.ndarray:
    """Slide vector only (see embed_h5_info)."""
    return embed_h5_info(h5_path, purity, fallback)["vector"]


def site_vectors(paths, purity=None, tiles: str = "matched") -> list:
    """Vectors of other slides from the query's hospital, made from the same kind of tiles as the query
    (used to remove the hospital mean). Slides with no such tile are skipped."""
    out = []
    for p in paths:
        v = dbm.slide_vectors(Path(p), purity)[tiles][0]
        if v is not None:
            out.append(dbm.l2(v[None])[0])
    return out


def _l2(v):
    n = np.sqrt((v * v).sum())
    return (v / n if n else v).astype(np.float32)


def query_vector(db: DB, raw: np.ndarray, embedding: str | None = None, site_raws=None) -> np.ndarray:
    """Turn a matched vector (embed_h5) into the DB's embedding space."""
    embedding = embedding or db.default_embedding()
    raw = np.asarray(raw, np.float64)
    if embedding == "vec_matched":
        return _l2(raw)
    if embedding == "vec_center5":
        st = np.load(db.path / "debias_proj.npz")
        z = (raw - st["mu"]) / st["sd"]
        site = [np.asarray(s, np.float64) for s in (site_raws or [])]
        if site:
            m = np.mean([(s - st["mu"]) / st["sd"] for s in site], axis=0)
            z = z - m * (len(site) / (len(site) + CENTER_LAMBDA))
        return _l2(z)
    if embedding == "vec_learned":
        mdl = np.load(db.path / "learned_model.npz")
        z = (raw - mdl["mu"]) / mdl["sd"]
        return _l2((z[:, None] * mdl["W"]).sum(0) + mdl["b"])
    raise ValueError(f"unknown embedding {embedding}")


def t_group(t) -> str | None:
    t = str(t or "").upper().removeprefix("P").removeprefix("C")
    return "T1" if t.startswith("T1") else "T2" if t.startswith("T2") else "T3+" if t.startswith(("T3", "T4")) else None


def n_group_from_count(n) -> str | None:
    """Positive nodes -> pN group (AJCC: N1 = 1-3, N2 = 4-9, N3 >= 10)."""
    if isinstance(n, bool) or not isinstance(n, (int, float)):
        return None
    return "N0" if n == 0 else "N1" if n <= 3 else "N2+"


def query_from_confirmed(cs: dict) -> dict:
    """Query from the team's doctor-confirmed state (schemas/confirmed_state.json, items.*.confirmed only)."""
    it = cs.get("items", {})
    val = lambda k: (it.get(k) or {}).get("confirmed")  # noqa: E731
    pn = n_group_from_count(val("stage.positive_ln_count"))
    if pn is None and val("stage.n") == "negative":
        pn = "N0"
    age = val("age_at_index")
    meno = {"premenopausal": "pre", "postmenopausal": "post"}.get(val("menopausal_status"))
    n_status = {"positive": "N+", "negative": "N0"}.get(val("stage.n"))
    return {"patient_ref": cs.get("patient_ref"), "subtype": val("subtype"), "pt_group": t_group(val("stage.t")),
            "pn_group": pn, "node": n_status, "age": age if isinstance(age, (int, float)) else None,
            "meno_group": meno, "disease": val("setting.disease"), "phase": val("setting.phase")}


def context_notes(query: dict) -> list[str]:
    """Where the TCGA DB does not match the decision being made (4B_작업정리.md 3-37)."""
    out = []
    if query.get("disease") == "metastatic":
        out.append("전이 환자입니다. DB는 수술 후 보조 치료 기록이라, 이웃의 '치료'는 전이 치료가 아닙니다. "
                   "이웃이 재발한 뒤 받은 치료는 '재발 후' 칸에만 있고, 재발한 이웃은 적습니다.")
    if query.get("phase") == "neoadjuvant":
        out.append("수술 전 항암 예정 환자입니다. TCGA는 수술 후 치료 기록이라 수술 전 항암 반응(pCR)은 알 수 없습니다.")
    if query.get("slide_tiles") == "all":
        out.append("이 슬라이드에서 종양 타일을 고르지 못해(종양 핵 50개 이상인 타일 없음) 조직 전체 타일로 사진을 비교했습니다. "
                   "다른 병원 슬라이드에서 흔한 일이며, 이때 사진 순위는 종양 타일보다 덜 정확합니다.")
    return out


def _hist_group(v) -> str:
    v = str(v)
    return "유관암" if v.startswith("Infiltrating Ductal") else "소엽암" if v.startswith("Infiltrating Lobular") else "기타"


def _common(q: dict, r: pd.Series) -> list[str]:
    out = []
    if r.subtype == q.get("subtype"):
        out.append(f"아형 {r.subtype}")
    if r.pt_group == q.get("pt_group"):
        out.append(f"종양 크기 {r.pt_group}")
    if r.pn_group == q.get("pn_group"):
        out.append(f"림프절 {r.pn_group}")
    if q.get("histology") and _hist_group(r.histology) == _hist_group(q["histology"]):
        out.append(f"조직형 {_hist_group(r.histology)}")
    if q.get("meno_group") and r.meno_group == q["meno_group"]:
        out.append({"pre": "폐경 전", "peri": "폐경 이행기", "post": "폐경 후"}.get(r.meno_group, r.meno_group))
    if q.get("age") is not None and pd.notna(r.age) and abs(int(r.age) - int(q["age"])) <= 5:
        out.append("나이 ±5세")
    return out


def _clean(v):
    return None if pd.isna(v) or v == "" else v


def _notes(r: pd.Series) -> list[str]:
    """Record-quality warnings for one neighbour (4B_작업정리.md 3-28, 3-30)."""
    out = []
    drugs = str(r.get("drugs", "") or "")
    if "unknown" in drugs.lower():
        out.append("약 이름 미상 기록 있음: 실제로 받은 항암이 빠졌을 수 있음")
    no_drugs = _clean(r.get("adjuvant")) is None
    if no_drugs:
        out.append("진단 후 1년 안 약 기록 없음")
    # 아형과 맞지 않는 치료 기록 (12/3, 3-40): TCGA 기록 누락이나 아형 판정 차이일 수 있음
    sub = str(r.get("subtype", ""))
    hr_pos, her2_pos = sub.startswith("HR+"), sub.endswith("HER2+")
    if hr_pos and not no_drugs and not bool(r.get("adj_hormone")):
        out.append("HR 양성인데 진단 후 1년 안 내분비 치료 기록 없음: 기록이 빠졌을 수 있음")
    if not hr_pos and bool(r.get("adj_hormone")):
        out.append("HR 음성인데 내분비 치료 기록 있음: 아형 판정이나 기록 확인 필요")
    if not her2_pos and bool(r.get("adj_her2")):
        out.append("HER2 음성인데 HER2 표적 치료 기록 있음: 아형 판정이나 기록 확인 필요")
    years = float(r.pfi_days) / 365.25 if pd.notna(r.get("pfi_days")) else None
    if not bool(r.event) and years is not None and years < 2:
        out.append(f"추적 {years:.1f}년뿐: '재발 없음'을 믿기 어려움")
    return out


def clinical_group(subtype, pn_group, age, node=None) -> tuple[str, dict]:
    """Group of a patient (3-35 plan D): name and the conditions that define it (None = not used / unknown).
    `node` ("N0" / "N+") is used when pN is unknown but the chart says nodes are positive or negative."""
    sub = "HER2+" if subtype in ("HR+/HER2+", "HR-/HER2+") else subtype
    node = {"N0": "N0", "N1": "N+", "N2+": "N+"}.get(pn_group) or (node if node in ("N0", "N+") else None)
    old = None
    if sub == "HR+/HER2-" and age is not None and not pd.isna(age):
        old = float(age) >= OLD_AGE
    parts = [sub, node or "림프절 미상"]
    if sub == "HR+/HER2-":
        parts.append("나이 미상" if old is None else f"{OLD_AGE}세 이상" if old else f"{OLD_AGE}세 미만")
    return " · ".join(parts), {"subtype": sub, "node": node, "old": old}


def _group_mask(pts: pd.DataFrame, cond: dict) -> np.ndarray:
    sub = pts.subtype.replace({"HR+/HER2+": "HER2+", "HR-/HER2+": "HER2+"}).to_numpy()
    m = sub == cond["subtype"]
    if cond["node"]:
        m &= pts.pn_group.map({"N0": "N0", "N1": "N+", "N2+": "N+"}).to_numpy() == cond["node"]
    if cond["old"] is not None:
        m &= (pts.age.to_numpy(float) >= OLD_AGE) == cond["old"]
    return m


def _counts(rows: pd.DataFrame) -> dict:
    return {"patients": int(len(rows)), "chemo": int(rows.adj_chemo.sum()), "hormone": int(rows.adj_hormone.sum()),
            "her2_targeted": int(rows.adj_her2.sum()), "radiation": int(rows.radiation.sum()),
            "recurrence": int(rows.event.sum())}


def find_similar(db: DB, query: dict, query_vec: np.ndarray | None, k: int = DEFAULT_K, embedding: str | None = None,
                 filters: str = "full", exclude_pids=(), exclude_tss=(), rank: str = "he_age") -> dict:
    """Search the DB; `query` needs subtype (pt_group, pn_group, histology, age, meno_group optional).

    rank "he_age" (default, 3-26): order by H&E similarity rank + age-difference rank (needs query age);
    "he": H&E similarity only.
    Missing pt_group / pn_group are left out of the filter from the start (listed in `relaxed`).
    query_vec None: no H&E ranking; candidates are ordered by shared items, then age difference.
    """
    if not query.get("subtype"):
        raise ValueError("subtype is required")
    pts = db.pts
    embedding = None if query_vec is None else (embedding or db.default_embedding())
    allowed = ~pts.pid.isin(set(exclude_pids)).to_numpy() & ~pts.tss.isin(set(exclude_tss)).to_numpy()
    asked = FILTER_SETS[filters]
    flt = [f for f in asked if query.get(f) not in (None, "unknown")]
    mask, used = candidates(pts, query, k, allowed, flt)
    if query_vec is not None and rank == "he_age" and query.get("age") is not None:
        cand = np.flatnonzero(mask)
        s = (db.emb[embedding][cand] * query_vec[None, :]).sum(axis=1)
        dage = np.abs(pts.age.to_numpy(float)[cand] - float(query["age"]))
        r = pd.Series(-s).rank().to_numpy() + pd.Series(np.where(np.isnan(dage), 99, dage)).rank().to_numpy()
        order = np.argsort(r, kind="stable")[:k]
        idx, sims = cand[order], [round(float(x), 4) for x in s[order]]
    elif query_vec is not None:
        idx, _ = search(pts, db.emb[embedding], query, query_vec, k, allowed, True, flt)
        sims = [round(float(s), 4) for s in (db.emb[embedding][idx] * query_vec[None, :]).sum(axis=1)]
    else:
        cand = np.flatnonzero(mask)
        key = [(-len(_common(query, pts.iloc[i])),
                abs(pts.age.iloc[i] - query["age"]) if query.get("age") is not None and pd.notna(pts.age.iloc[i]) else 99)
               for i in cand]
        idx = cand[sorted(range(len(cand)), key=lambda j: key[j])][:k]
        sims = [None] * len(idx)

    gname, gcond = clinical_group(query["subtype"], query.get("pn_group"), query.get("age"), query.get("node"))
    group = {"name": gname, "rule": GROUP_RULE, **_counts(pts[_group_mask(pts, gcond) & allowed])}

    neighbors = []
    for pos, (i, s) in enumerate(zip(idx, sims), 1):  # not "rank": that name is the ranking method below
        r = pts.iloc[i]
        years = float(r.pfi_days) / 365.25 if pd.notna(r.pfi_days) else None
        neighbors.append({
            "rank": pos, "patient_ref": r.pid, "similarity": s,
            "common": _common(query, r),
            "clinical": {"age": int(r.age) if pd.notna(r.age) else None, "subtype": r.subtype,
                         "pt": _clean(r.pt), "pn": _clean(r.pn), "stage": _clean(r.stage),
                         "histology": _clean(r.histology), "menopause": _clean(r.menopause)},
            "treatment": {"adjuvant": _clean(r.adjuvant) or "기록 없음", "chemo": bool(r.adj_chemo),
                          "hormone": bool(r.adj_hormone), "her2_targeted": bool(r.adj_her2),
                          "radiation": bool(r.radiation), "after_recurrence": _clean(r.later) or "",
                          "timeline": _timeline(r)},
            "outcome": {"recurrence": bool(r.event), "followup_years": round(years, 1) if years is not None else None,
                        "alive": (str(r.os_status).startswith("0:") if pd.notna(r.os_status) else None)},
            "source": {"dataset": "TCGA-BRCA", "slide": r.filename, "hospital_code": str(r.tss)},
            "notes": _notes(r),
        })
    n = pd.DataFrame([{"chemo": x["treatment"]["chemo"], "hormone": x["treatment"]["hormone"],
                       "her2": x["treatment"]["her2_targeted"], "rad": x["treatment"]["radiation"],
                       "rec": x["outcome"]["recurrence"]} for x in neighbors])
    summary = {"neighbors": len(neighbors)}
    if len(n):
        summary.update({"chemo": int(n.chemo.sum()), "hormone": int(n.hormone.sum()),
                        "her2_targeted": int(n.her2.sum()), "radiation": int(n.rad.sum()),
                        "recurrence": int(n.rec.sum())})
    return {
        "module": "4B", "version": VERSION, "warning": WARNING,
        "query": {"patient_ref": query.get("patient_ref"), "subtype": query["subtype"],
                  "pt_group": query.get("pt_group"), "pn_group": query.get("pn_group"),
                  "filters_requested": list(asked), "filters_used": used,
                  "relaxed": [f for f in asked if f not in used], "candidates": int(mask.sum()),
                  "embedding": embedding,
                  "slide_tiles": None if embedding is None else query.get("slide_tiles", "matched"),
                  "rank": None if embedding is None else ("he_age" if rank == "he_age" and query.get("age") is not None
                                                          else "he")},
        "neighbors": neighbors,
        "summary": summary,
        "pool_summary": _counts(pts[mask]),
        "group": group,
        "context_notes": context_notes(query if embedding else {**query, "slide_tiles": None}),
        "provenance": {"db": db.path.name, "data": "TCGA-BRCA (GDC), outcomes TCGA-CDR PFI",
                       "features": "H-optimus-0 tiles, CellViT tumour tiles (team module 1 pipeline)",
                       "evaluation": "hospital-grouped 5-fold, METABRIC check; see 4B_작업정리.md 3-19 to 3-26",
                       "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
    }


def query_from_db(db: DB, pid: str, embedding: str | None = None) -> tuple[dict, np.ndarray, str]:
    """Use a DB patient as a stand-in new patient (demo / tests): query dict, vector, hospital code."""
    i = int(np.flatnonzero(db.pts.pid.to_numpy() == pid)[0])
    r = db.pts.iloc[i]
    q = {"patient_ref": pid, "subtype": r.subtype, "pt_group": r.pt_group, "pn_group": r.pn_group,
         "histology": _clean(r.histology), "age": int(r.age) if pd.notna(r.age) else None, "meno_group": r.meno_group}
    return q, db.emb[embedding or db.default_embedding()][i], str(r.tss)


def render_card(result: dict) -> str:
    """Korean text card for the doctor (markdown)."""
    q = result["query"]
    lines = [f"> ⚠️ {result['warning']}"] + [f"> ⚠️ {x}" for x in result.get("context_notes", [])] + ["",
             f"**질문 환자** {q.get('patient_ref') or ''} · {q['subtype']} · {q.get('pt_group') or 'pT 미상'} · "
             f"{q.get('pn_group') or 'pN 미상'}"]
    if q["relaxed"]:
        lines.append(f"({', '.join(FILTER_WORDS[f] for f in q['relaxed'])} 조건은 값이 없거나 같은 환자가 부족해 뺐습니다)")
    how = ("임상 조건이 가장 가까운" if not q["embedding"] else
           "종양 사진과 나이가 가장 비슷한" if q.get("rank") == "he_age" else "종양 사진이 가장 비슷한")
    lines.append(f"같은 조건의 과거 환자 {q['candidates']}명 중 {how} {len(result['neighbors'])}명 "
                 f"(비교 기준: {EMBEDDING_WORDS.get(q['embedding'], q['embedding'])})")
    lines.append("")
    for n in result["neighbors"]:
        c, t, o = n["clinical"], n["treatment"], n["outcome"]
        fu = f"{o['followup_years']}년" if o["followup_years"] is not None else "기간 미상"
        course = f"재발 있음 ({fu})" if o["recurrence"] else f"재발 없음 (추적 {fu})"
        sim = f" · 사진 유사도 {n['similarity']:.2f}" if n["similarity"] is not None else ""
        lines += [f"**{n['rank']}. {n['patient_ref']}** · {c['age']}세 · {c['subtype']} · {c['pt']} {c['pn']} · {c['histology']}",
                  f"   - 치료: {t['adjuvant']}" + (" · 방사선" if t["radiation"] else ""),
                  f"   - 경과: {course}" + (f" · 재발 후 {t['after_recurrence']}" if t["after_recurrence"] else ""),
                  f"   - 공통점: {', '.join(n['common']) or '없음'}{sim}"]
        lines += [f"   - ⚠ {x}" for x in n.get("notes", [])]
    s = result["summary"]
    if s.get("neighbors"):
        lines += ["", f"요약(사람 수): 항암 {s['chemo']}명 · 내분비 {s['hormone']}명 · HER2 표적 {s['her2_targeted']}명 · "
                      f"방사선 {s['radiation']}명 · 재발 {s['recurrence']}명 / {s['neighbors']}명"]
    g = result.get("group")
    if g:
        lines.append(f"이 환자의 군 **{g['name']}** 전체: " + (
            f"항암 {g['chemo']}명 · 내분비 {g['hormone']}명 · HER2 표적 {g['her2_targeted']}명 · "
            f"방사선 {g['radiation']}명 · 재발 {g['recurrence']}명 / {g['patients']}명" if g["patients"] else "DB에 환자 없음"))
    p = result.get("pool_summary")
    if p and p["patients"]:
        lines.append(f"같은 조건 환자 전체(사진 무관): 항암 {p['chemo']}명 · 내분비 {p['hormone']}명 · "
                     f"HER2 표적 {p['her2_targeted']}명 · 방사선 {p['radiation']}명 · 재발 {p['recurrence']}명 / {p['patients']}명")
    return "\n".join(lines)
