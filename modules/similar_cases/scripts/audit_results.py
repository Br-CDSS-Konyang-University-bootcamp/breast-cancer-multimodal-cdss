"""저장된 유사 환자 결과 검수 (runs/<환자>/similar_cases.json). 화면에 나오는 값이 원본과 맞는지 본다.

검색 코드(retrieval/)를 다시 쓰지 않고, 검색 DB 원본 줄 · 대응표에서 직접 다시 읽어 맞춰 본다.
그래야 검색 코드에 버그가 있어도 걸린다. 마지막 5번만 모듈을 다시 돌려 지금 결과와 비교한다.

  1 원본 대조   찾은 환자마다 나이 · 아형 · pT · pN · 병기 · 조직형 · 폐경 · 받은 약 · 방사선 · 재발 · 추적 기간 ·
                생존 · 슬라이드 · 병원 코드가 DB 그 환자 줄과 같은지. 약 이름 · 날짜가 DB 약 기록에 실제로 있는지.
                고정 조건(아형 · pT · pN)이 판독 환자와 정말 같은지
  2 숫자        같은 조건 후보 수 · 조건 풀기 · 같은 조건 전체 수(pool) · 비슷한 n명 수(summary) · 임상 군 수 ·
                결과 요약 문장 숫자를 DB에서 다시 셈
  3 환자 번호   자기 자신(대응표로 찾은 원래 TCGA 기록)이 없는지, 같은 환자가 두 번 나오지 않는지,
                VH 번호가 대응표 짝과 같은지
  5 저장 결과   형식(스키마) · 결과 버전 · 환자 번호, 그리고 지금 코드 · 데이터로 다시 찾은 결과와 같은지
  ① 검색 조건   결과의 아형 · pT · pN이 환자 확정 파일(없으면 환자 정보 칸)과 같은지 (모듈 코드 없이 직접 읽음).
                가상 병원 환자는 원래 TCGA 기록(대응표로 찾음)의 아형 · pT · pN · 나이와도 맞춰 봄
  ② 순위        사진 없이: '같은 항목 수 많은 순 → 나이 차이 작은 순'으로 DB에서 직접 다시 줄 세움.
                사진으로: 검색 DB 사진 특징으로 유사도를 직접 다시 계산해 숫자와 순서를 맞춤 (사진 파일이 있어야 함).
                사진이 의학적으로 비슷한지는 여기서 판단하지 않음 (성능 평가의 몫)
  ③ 대응표      VH-T 차트가 모두 표에 있는지, 번호 중복 · 없는 번호 · TCGA 번호 형식, 짝지은 TCGA 기록의
                아형 · pT · pN · 나이가 차트 값과 같은지 (짝이 잘못되면 걸림)

사용 (저장소 맨 위에서, team_project 환경):
    python modules/similar_cases/scripts/audit_results.py              # runs/ 전부
    python modules/similar_cases/scripts/audit_results.py --ids VH-T0027 --no-rerun
결과마다 level: 틀림(값이 다름) · 빠짐(대응표에 없음 등) · 확인 필요(원본끼리 서로 다름, 사람이 판단) ·
확인 못함(비교할 원본이 없음).
csv는 modules/similar_cases/local/audit/ (git 제외)에 저장한다. 틀림이나 빠짐이 있으면 종료 코드 1.
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parents[1]          # modules/similar_cases
ROOT = HERE.parents[1]                              # 저장소 맨 위
SCHEMA = HERE / "schemas" / "similar_patients.schema.json"
YEAR = 365.25
GROUP_SUB = {"HR+/HER2+": "HER2+", "HR-/HER2+": "HER2+"}
NODE = {"N0": "N0", "N1": "N+", "N2+": "N+"}
FLAGS = {"chemo": "adj_chemo", "hormone": "adj_hormone", "her2_targeted": "adj_her2", "radiation": "radiation"}


def load_module():
    spec = importlib.util.spec_from_file_location("similar_cases_module", HERE / "module.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_map(path: Path) -> dict:
    """TCGA 바코드 → VH 번호 (대응표를 직접 읽음). 표가 없으면 빈 dict"""
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8") as f:
        return {r["source_id"]: r["vp_id"] for r in csv.DictReader(f) if r.get("dataset", "").startswith("TCGA")}


def _na(v):
    return v is None or (isinstance(v, float) and pd.isna(v)) or v == ""


def _same(a, b) -> bool:
    if _na(a) and _na(b):
        return True
    return a == b


def _drug_names(text: str) -> list[str]:
    """'A + B → C (날짜 없음: D, E)' → [A, B, C, D, E]"""
    if _na(text) or text == "기록 없음":
        return []
    return [x.strip() for x in re.split(r"\s+[→+]\s+|,\s*|\s*\(날짜 없음:\s*|[()]", text) if x.strip()]


def _t_group(t):
    s = str(t or "").upper()
    s = s[1:] if s[:1] in ("P", "C") else s
    return "T1" if s.startswith("T1") else "T2" if s.startswith("T2") else "T3+" if s.startswith(("T3", "T4")) else None


def _n_group(t):
    s = str(t or "").upper()
    s = s[1:] if s[:1] in ("P", "C") else s
    return "N0" if s.startswith("N0") else "N1" if s.startswith("N1") else "N2+" if s.startswith(("N2", "N3")) else None


PN_NOTE = "짝은 맞음 (나이 · 아형 · pT 같음). 차트 pN(양성 림프절 수 기준)과 TCGA pN 기록이 다름"


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def read_query(patient: dict, chart_dirs) -> dict:
    """검색 조건을 모듈 코드 없이 직접 읽음: 확정 파일(items.*.confirmed), 없으면 환자 정보 칸"""
    ref = patient.get("chart_ref") or patient.get("id")
    for base in chart_dirs:
        f = Path(base) / str(ref) / "expected" / "confirmed_state.json"
        if not f.is_file():
            continue
        it = json.loads(f.read_text(encoding="utf-8")).get("items", {})
        v = lambda k: (it.get(k) or {}).get("confirmed")  # noqa: E731
        if not v("subtype"):
            break
        cnt, n = v("stage.positive_ln_count"), v("stage.n")
        pn = ("N0" if cnt == 0 else "N1" if cnt <= 3 else "N2+") if _num(cnt) else "N0" if n == "negative" else None
        return {"from": f"확정 파일 {ref}", "subtype": v("subtype"), "pt_group": _t_group(v("stage.t")), "pn_group": pn,
                "age": v("age_at_index") if _num(v("age_at_index")) else None,
                "meno_group": {"premenopausal": "pre", "postmenopausal": "post"}.get(v("menopausal_status")),
                "node": {"positive": "N+", "negative": "N0"}.get(n)}
    sub = str(patient.get("subtype") or "").replace("−", "-").replace("–", "-").replace(" ", "")
    sub = "TNBC" if sub in ("HR-/HER2-", "삼중음성") else sub
    return {"from": "환자 정보 칸", "subtype": sub if sub in ("HR+/HER2-", "HR+/HER2+", "HR-/HER2+", "TNBC") else None,
            "pt_group": _t_group(patient.get("pt")), "pn_group": _n_group(patient.get("pn")),
            "age": patient.get("age") if _num(patient.get("age")) else None, "meno_group": None, "node": None}


class Audit:
    def __init__(self, db: pd.DataFrame, vh: dict, k: int, old_age: int):
        self.db = db.set_index("pid", drop=False)
        self.vh = vh
        self.self_of = {}                       # VH 번호 → 원래 TCGA 바코드들
        for pid, v in vh.items():
            self.self_of.setdefault(v, []).append(pid)
        self.k = k
        self.old_age = old_age
        self.dx_age: dict = {}                  # VH 번호 → 진단 때 나이 (차트 나이는 기준일 나이라 1살쯤 많을 수 있음)
        self.rows: list[dict] = []

    def bad(self, patient, check, where, shown, source, level="틀림"):
        self.rows.append({"patient": patient, "check": check, "level": level, "where": where,
                          "shown": str(shown), "source": str(source)})

    # ── 1. 원본 대조 ──
    def neighbour(self, pid, q, n):
        ref = n.get("patient_ref")
        where = f"{n.get('rank')}위 {ref}"
        if ref not in self.db.index:
            return self.bad(pid, "1 원본", where, ref, "검색 DB에 없는 환자")
        r = self.db.loc[ref]
        c, t, o, s = n["clinical"], n["treatment"], n["outcome"], n["source"]
        age = None if pd.isna(r.age) else int(r.age)
        for name, shown, src in [("나이", c["age"], age), ("아형", c["subtype"], r.subtype), ("pT", c["pt"], r.pt),
                                 ("pN", c["pn"], r.pn), ("병기", c["stage"], r.stage), ("조직형", c["histology"], r.histology),
                                 ("폐경", c["menopause"], r.menopause), ("슬라이드", s["slide"], r.filename),
                                 ("병원 코드", s["hospital_code"], str(r.tss))]:
            if not _same(shown, None if _na(src) else src):
                self.bad(pid, "1 원본", f"{where} {name}", shown, src)
        for key, col in FLAGS.items():
            if bool(t[key]) != bool(r[col]):
                self.bad(pid, "1 원본", f"{where} {key}", t[key], r[col])
        adj = r.adjuvant if not _na(r.adjuvant) else "기록 없음"
        if t["adjuvant"] != adj:
            self.bad(pid, "1 원본", f"{where} 받은 약", t["adjuvant"], adj)
        later = r.later if not _na(r.later) else ""
        if t["after_recurrence"] != later:
            self.bad(pid, "1 원본", f"{where} 재발 후 약", t["after_recurrence"], later)
        raw = "" if _na(r.drug_timeline) else str(r.drug_timeline)
        for name in _drug_names(t["adjuvant"]) + _drug_names(t["after_recurrence"]):
            if name not in raw:
                self.bad(pid, "1 원본", f"{where} 약 이름", name, "DB 약 기록에 없음")
        for x in t.get("timeline") or []:
            if x["drug"] not in raw:
                self.bad(pid, "1 원본", f"{where} 타임라인 약", x["drug"], "DB 약 기록에 없음")
            if x["start_day"] is not None:
                span = f"d{x['start_day']}~" + (f"d{x['end_day']}" if x["end_day"] is not None else "")
                if not re.search(re.escape(x["drug"]) + r" \[[^\]]*\] " + re.escape(span) + (r"(?!\d)" if x["end_day"] is not None else r"(?!d)"), raw):
                    self.bad(pid, "1 원본", f"{where} 타임라인 날짜", f"{x['drug']} {span}", raw)
        if bool(o["recurrence"]) != (r.event == 1):
            self.bad(pid, "1 원본", f"{where} 재발", o["recurrence"], r.event)
        fu = None if pd.isna(r.pfi_days) else round(float(r.pfi_days) / YEAR, 1)
        if o["followup_years"] != fu:
            self.bad(pid, "1 원본", f"{where} 추적 년수", o["followup_years"], fu)
        alive = None if _na(r.os_status) else str(r.os_status).startswith("0:")
        if o["alive"] != alive:
            self.bad(pid, "1 원본", f"{where} 생존", o["alive"], r.os_status)
        for f in q["filters_used"]:
            if r[f] != q[f]:
                self.bad(pid, "1 원본", f"{where} 고정 조건 {f}", q[f], r[f])
        if r.subtype != q["subtype"]:
            self.bad(pid, "1 원본", f"{where} 아형 다름", q["subtype"], r.subtype)

    # ── 2. 숫자 다시 세기 ──
    def counts(self, pid, res, d, qi):
        q = d["query"]
        own = self.self_of.get(pid, [])
        pool = self.db[~self.db.pid.isin(own)]
        asked = [f for f in q["filters_requested"] if q.get(f) not in (None, "unknown")]
        used = list(asked)
        for drop in [None, "pt_group", "pn_group"]:     # 후보가 k명보다 적으면 pT, 그다음 pN을 푼다
            if drop:
                if drop not in used:
                    continue
                used.remove(drop)
            m = pd.Series(True, index=pool.index)
            for f in used:
                m &= pool[f] == q[f]
            if m.sum() >= self.k:
                break
        if used != q["filters_used"]:
            self.bad(pid, "2 숫자", "고정 조건", q["filters_used"], used)
        rows = pool[m]
        self.cand = rows                                 # ② 순위 검사에 씀
        if q["candidates"] != len(rows):
            self.bad(pid, "2 숫자", "같은 조건 후보 수", q["candidates"], len(rows))
        cnt = {"patients": len(rows), "chemo": int(rows.adj_chemo.sum()), "hormone": int(rows.adj_hormone.sum()),
               "her2_targeted": int(rows.adj_her2.sum()), "radiation": int(rows.radiation.sum()),
               "recurrence": int((rows.event == 1).sum())}
        for key, v in cnt.items():
            if d["pool_summary"].get(key) != v:
                self.bad(pid, "2 숫자", f"같은 조건 전체 {key}", d["pool_summary"].get(key), v)
        ns = d["neighbors"]
        if len(ns) != min(self.k, len(rows)):
            self.bad(pid, "2 숫자", "찾은 환자 수", len(ns), min(self.k, len(rows)))
        if [n["rank"] for n in ns] != list(range(1, len(ns) + 1)):
            self.bad(pid, "2 숫자", "순위 번호", [n["rank"] for n in ns], "1부터 차례로")
        s = d["summary"]
        want = {"neighbors": len(ns), "chemo": sum(n["treatment"]["chemo"] for n in ns),
                "hormone": sum(n["treatment"]["hormone"] for n in ns),
                "her2_targeted": sum(n["treatment"]["her2_targeted"] for n in ns),
                "radiation": sum(n["treatment"]["radiation"] for n in ns),
                "recurrence": sum(n["outcome"]["recurrence"] for n in ns)}
        for key, v in want.items():
            if s.get(key, 0 if key != "neighbors" else None) != v:
                self.bad(pid, "2 숫자", f"비슷한 n명 {key}", s.get(key), v)
        text = res.get("summary", "")
        for part in (f"{q['candidates']}명 중 {len(ns)}명", f"재발 {want['recurrence']}명"):
            if part not in text:
                self.bad(pid, "2 숫자", "결과 요약 문장", text, part)
        if qi is not None and d.get("group"):
            sub = GROUP_SUB.get(q["subtype"], q["subtype"])
            node = NODE.get(q.get("pn_group")) or (qi.get("node") if qi.get("node") in ("N0", "N+") else None)
            age = qi.get("age")
            g = self.db[~self.db.pid.isin(own)]
            m = g.subtype.replace(GROUP_SUB) == sub
            if node:
                m &= g.pn_group.map(NODE) == node
            if sub == "HR+/HER2-" and age is not None:
                m &= (g.age >= self.old_age) == (age >= self.old_age)
            gr = g[m]
            for key, v in [("patients", len(gr)), ("recurrence", int((gr.event == 1).sum())),
                           ("chemo", int(gr.adj_chemo.sum())), ("hormone", int(gr.adj_hormone.sum()))]:
                if d["group"].get(key) != v:
                    self.bad(pid, "2 숫자", f"임상 군 {key}", d["group"].get(key), v)

    # ── 3. 환자 번호 ──
    def ids(self, pid, d):
        refs = [n["patient_ref"] for n in d["neighbors"]]
        for own in self.self_of.get(pid, []):
            if own in refs:
                self.bad(pid, "3 번호", f"{refs.index(own) + 1}위", own, f"판독 환자 {pid} 자신의 원래 기록")
        dup = {r for r in refs if refs.count(r) > 1}
        if dup:
            self.bad(pid, "3 번호", "중복", sorted(dup), "같은 환자가 두 번")
        for n in d["neighbors"]:
            if "vh_ref" not in n:
                self.bad(pid, "3 번호", f"{n['rank']}위 {n['patient_ref']}", "VH 번호 칸 없음", self.vh.get(n["patient_ref"]))
            elif n["vh_ref"] != self.vh.get(n["patient_ref"]):
                self.bad(pid, "3 번호", f"{n['rank']}위 {n['patient_ref']} VH 번호", n["vh_ref"], self.vh.get(n["patient_ref"]))
            if n.get("vh_ref") == pid:
                self.bad(pid, "3 번호", f"{n['rank']}위", n["vh_ref"], "판독 환자 자신")

    # ── ① 검색 조건 ──
    def query_check(self, pid, d, qi):
        q = d["query"]
        for f in ("subtype", "pt_group", "pn_group"):
            if not _same(q.get(f), qi.get(f)):
                self.bad(pid, "① 조건", f"검색 조건 {f} ({qi['from']})", q.get(f), qi.get(f))
        node_pn = {"N0": "N0", "N1": "N+", "N2+": "N+"}.get(qi.get("pn_group"))
        if qi.get("node") and node_pn and qi["node"] != node_pn:
            self.bad(pid, "① 조건", "차트 안에서 림프절 상태와 양성 림프절 수가 다름",
                     f"림프절 {qi['node']}", f"양성 수로 정한 pN {qi['pn_group']} (검색은 이 값을 씀)", level="확인 필요")
        for own in self.self_of.get(pid, []):
            if own not in self.db.index:
                self.bad(pid, "① 조건", f"원래 TCGA 기록 {own}", "-", "검색 DB에 없음", level="확인 못함")
                continue
            r = self.db.loc[own]
            qi = {**qi, "age": self.dx_age.get(pid, qi.get("age"))}
            for f, src in [("subtype", r.subtype), ("pt_group", r.pt_group),
                           ("pn_group", None if r.pn_group == "unknown" else r.pn_group),
                           ("age", None if pd.isna(r.age) else int(r.age))]:
                if qi.get(f) is not None and src is not None and qi[f] != src:
                    self.bad(pid, "① 조건", f"{f}: 차트 값 vs 원래 TCGA 기록 {own}", qi[f],
                             f"{src} · {PN_NOTE}" if f == "pn_group" else src, level="확인 필요" if f == "pn_group" else "틀림")

    # ── ② 순위 ──
    def _common(self, qi, q, r) -> list[str]:
        out = []
        if r.subtype == q["subtype"]:
            out.append(f"아형 {r.subtype}")
        if r.pt_group == q.get("pt_group"):
            out.append(f"종양 크기 {r.pt_group}")
        if r.pn_group == q.get("pn_group"):
            out.append(f"림프절 {r.pn_group}")
        if qi.get("meno_group") and r.meno_group == qi["meno_group"]:
            out.append({"pre": "폐경 전", "peri": "폐경 이행기", "post": "폐경 후"}.get(r.meno_group, r.meno_group))
        if qi.get("age") is not None and pd.notna(r.age) and abs(int(r.age) - int(qi["age"])) <= 5:
            out.append("나이 ±5세")
        return out

    def order_check(self, pid, d, qi, photo=None):
        """photo: (질문 사진 벡터, {바코드: DB 사진 벡터}) — 사진으로 찾은 결과일 때만"""
        q, ns = d["query"], d["neighbors"]
        rows = getattr(self, "cand", None)
        if rows is None or not ns:
            return
        shown = [n["patient_ref"] for n in ns]
        dage = (rows.age - qi["age"]).abs().fillna(99).to_numpy(float) if qi.get("age") is not None else np.full(len(rows), 99.0)
        if q.get("embedding") is None:
            commons = [self._common(qi, q, r) for r in rows.itertuples()]
            order = sorted(range(len(rows)), key=lambda j: (-len(commons[j]), dage[j]))[:self.k]
            want = [rows.pid.iloc[j] for j in order]
            sims = {}
        else:
            if photo is None:
                return self.bad(pid, "② 순위", "사진 순위", q["embedding"], "질문 사진 파일이 없어 다시 계산 못함", level="확인 못함")
            qvec, vecs = photo
            s = np.array([float((np.asarray(vecs[p]) * qvec).sum()) for p in rows.pid])
            if q.get("rank") == "he_age" and qi.get("age") is not None:
                key = pd.Series(-s).rank().to_numpy() + pd.Series(dage).rank().to_numpy()
                order = np.argsort(key, kind="stable")[:self.k]
            else:
                order = np.argsort(-s, kind="stable")[:self.k]
            want = list(rows.pid.iloc[order])
            sims = dict(zip(rows.pid, np.round(s, 4)))
        if shown != want:
            self.bad(pid, "② 순위", "순서", shown, want)
        for n in ns:
            if n["patient_ref"] not in set(rows.pid):
                self.bad(pid, "② 순위", f"{n['rank']}위 {n['patient_ref']}", "후보", "같은 조건 후보가 아님")
                continue
            r = rows[rows.pid == n["patient_ref"]].iloc[0]
            if sorted(n["common"]) != sorted(self._common(qi, q, r)):
                self.bad(pid, "② 순위", f"{n['rank']}위 같은 항목", n["common"], self._common(qi, q, r))
            if sims and (n["similarity"] is None or abs(n["similarity"] - sims[n["patient_ref"]]) > 1e-4):
                self.bad(pid, "② 순위", f"{n['rank']}위 유사도", n["similarity"], sims[n["patient_ref"]])


def audit_result(a: Audit, pid: str, res: dict, *, version=None, validator=None, qi=None, rerun=None, photo=None):
    """결과 하나 검수. qi: read_query()로 직접 읽은 검색 조건 (없으면 ① · ② · 임상 군 검사 안 함).
    rerun: 같은 환자를 지금 다시 찾은 결과 (없으면 비교 안 함). photo: order_check 참고"""
    d = res.get("data") or {}
    # 5. 형식 · 버전 · 환자 번호
    if validator is not None:
        for e in validator.iter_errors(d):
            a.bad(pid, "5 저장", "형식(스키마)", "/".join(map(str, e.path)) or "(전체)", e.message[:120])
    if version and d.get("version") != version:
        a.bad(pid, "5 저장", "결과 버전", d.get("version"), f"지금 코드 {version}")
    for name, v in [("patient_id", res.get("patient_id")), ("query.patient_ref", (d.get("query") or {}).get("patient_ref"))]:
        if v != pid:
            a.bad(pid, "5 저장", name, v, pid)
    if not d.get("neighbors") and not d.get("query"):
        return
    q = d["query"]
    for n in d["neighbors"]:
        a.neighbour(pid, q, n)
    a.cand = None
    a.counts(pid, res, d, qi)
    a.ids(pid, d)
    if qi is not None:
        a.query_check(pid, d, qi)
        a.order_check(pid, d, qi, photo)
    if rerun is not None:
        new = rerun["data"]
        old_q = {k: q.get(k) for k in ("subtype", "pt_group", "pn_group", "filters_used", "candidates", "embedding")}
        new_q = {k: new["query"].get(k) for k in old_q}
        if old_q != new_q:
            a.bad(pid, "5 저장", "검색 조건이 지금과 다름", old_q, new_q)
        old_n = [n["patient_ref"] for n in d["neighbors"]]
        new_n = [n["patient_ref"] for n in new["neighbors"]]
        if old_n != new_n:
            a.bad(pid, "5 저장", "찾은 환자가 지금과 다름 (다시 찾기 필요)", old_n, new_n)


TCGA_ID = re.compile(r"TCGA-[A-Z0-9]{2}-[A-Z0-9]{4}")


def load_dx_age(vh_dir: Path) -> dict:
    """가상 병원 patients.csv의 진단 때 나이 (VH 번호 → 나이)"""
    out = {}
    for f in sorted(Path(vh_dir).glob("tcga*/patients.csv")):
        t = pd.read_csv(f)
        out.update({v: int(a) for v, a in zip(t.vp_id, t.age) if pd.notna(a)})
    return out


def tcga_clinical(path: Path) -> dict:
    """TCGA 원본 임상표(가상 병원을 만들 때 쓴 표): 바코드 → 나이 · pT · pN 묶음. 없으면 빈 dict"""
    if not path.is_file():
        return {}
    t = pd.read_csv(path, usecols=["patient_id", "gdc_age_at_diagnosis", "gdc_ajcc_tumor_pathologic_pt",
                                   "gdc_ajcc_nodes_pathologic_pn"], low_memory=False)
    age = pd.to_numeric(t.gdc_age_at_diagnosis, errors="coerce")
    return {r.patient_id: {"age": None if pd.isna(a) else int(a), "pt_group": _t_group(r.gdc_ajcc_tumor_pathologic_pt),
                           "pn_group": _n_group(r.gdc_ajcc_nodes_pathologic_pn)}
            for r, a in zip(t.itertuples(), age)}


def audit_map(a: Audit, map_path: Path, chart_dirs, clinical: dict | None = None) -> int:
    """③ 대응표 검수. 검사한 줄 수를 돌려 줌.
    짝 값은 검색 DB 기록과 비교하고, DB에 없는 환자는 TCGA 원본 임상표(clinical)의 나이 · pT · pN과 비교한다."""
    if not map_path.is_file():
        a.bad("-", "③ 대응표", "파일", "없음", str(map_path), level="빠짐")
        return 0
    with map_path.open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r.get("dataset", "").startswith("TCGA")]
    charts = {}
    for base in chart_dirs:
        if Path(base).is_dir():
            for c in sorted(Path(base).iterdir()):
                if c.name.startswith("VH-T") and (c / "expected").is_dir():
                    charts.setdefault(c.name, c.parent)
    vp_n = {}
    src_n = {}
    for r in rows:
        vp_n[r["vp_id"]] = vp_n.get(r["vp_id"], 0) + 1
        src_n[r["source_id"]] = src_n.get(r["source_id"], 0) + 1
    for v, n in vp_n.items():
        if n > 1:
            a.bad(v, "③ 대응표", "VH 번호 중복", f"{n}줄", "한 줄이어야 함")
    for s_, n in src_n.items():
        if n > 1:
            a.bad(s_, "③ 대응표", "TCGA 번호 중복", f"{n}줄", "VH 번호 하나에만 짝지어야 함")
    for v in charts:
        if v not in vp_n:
            a.bad(v, "③ 대응표", "표에 없음", v, "차트는 있는데 원래 TCGA 번호를 모름 (자기 자신 빼기 · VH 번호 불가)", level="빠짐")
    for r in rows:
        v, s_ = r["vp_id"], r["source_id"]
        if v not in charts:
            a.bad(v, "③ 대응표", "차트 없는 번호", v, f"{s_} (만든 뒤 빠진 환자일 수 있음, 검색에는 영향 없음)", level="확인 필요")
            continue
        if not TCGA_ID.fullmatch(s_):
            a.bad(v, "③ 대응표", "TCGA 번호 형식", s_, "TCGA-XX-XXXX")
            continue
        qi = read_query({"id": v}, [charts[v]])
        qi["age"] = a.dx_age.get(v, qi.get("age"))
        if s_ in a.db.index:
            db_r = a.db.loc[s_]
            pairs = [("subtype", db_r.subtype), ("pt_group", db_r.pt_group),
                     ("pn_group", None if db_r.pn_group == "unknown" else db_r.pn_group),
                     ("age", None if pd.isna(db_r.age) else int(db_r.age))]
        elif clinical and s_ in clinical:
            pairs = list(clinical[s_].items())             # 검색 DB에 없으면 TCGA 원본 임상표 (아형은 없음)
        else:
            a.bad(v, "③ 대응표", "짝 값 비교", s_, "검색 DB · TCGA 원본 임상표 모두에 없어 비교 못함", level="확인 못함")
            continue
        for f, src in pairs:
            if qi.get(f) is not None and src is not None and qi[f] != src:
                if f == "pn_group":    # pN만 다르면 짝 문제가 아니라 기록끼리 다름
                    a.bad(v, "③ 대응표", f"짝 {s_} {f}", qi[f], f"{src} · {PN_NOTE}", level="확인 필요")
                else:
                    a.bad(v, "③ 대응표", f"짝 {s_} {f} (짝이 틀렸을 수 있음)", qi[f], src)
    return len(rows)


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs", type=Path, default=ROOT / "runs")
    ap.add_argument("--ids", nargs="*", help="이 환자만 (예: VH-T0027)")
    ap.add_argument("--no-rerun", action="store_true", help="다시 찾아 비교하는 5번 일부를 건너뜀")
    ap.add_argument("--out", type=Path, default=HERE / "local" / "audit")
    a_ = ap.parse_args(argv)

    mod = load_module()
    api = mod._api()
    db = pd.read_csv(mod.DB_DIR / "patients.csv")
    audit = Audit(db, read_map(mod.SOURCE_MAP), mod.K, api.OLD_AGE)
    try:
        import jsonschema
        validator = jsonschema.Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    except ImportError:
        validator = None
        print("jsonschema 없음: 형식 검사 건너뜀")
    sys.path.insert(0, str(ROOT))
    from server import patients  # noqa: E402
    vh_dir = mod.HERE.parent / "prescription" / "data" / "virtual_hospital"
    audit.dx_age = load_dx_age(vh_dir)
    n_map = audit_map(audit, mod.SOURCE_MAP, sorted(vh_dir.glob("tcga*/charts")),
                      tcga_clinical(vh_dir / "source" / "tcga_brca_merging_cropped.csv"))

    files = sorted(a_.runs.glob("*/similar_cases.json"))
    if a_.ids:
        files = [f for f in files if f.parent.name in set(a_.ids)]
    if not audit.vh:
        print(f"주의: 대응표 없음 ({mod.SOURCE_MAP}) → 자기 자신 · VH 번호 · 원래 기록 비교가 안 됨")
    api_db = None
    for f in files:
        pid = f.parent.name
        res = json.loads(f.read_text(encoding="utf-8"))
        qi, rerun, photo = None, None, None
        p = patients.get(pid)
        if p is None:
            audit.bad(pid, "5 저장", "환자 목록", pid, "서버 환자 목록에 없음")
        else:
            qi = read_query(p, mod.CHART_DIRS)
            emb = (res.get("data") or {}).get("query", {}).get("embedding")
            if emb:
                if api_db is None:                              # 사진 특징 읽기만 (유사도 · 순서는 여기서 직접 계산)
                    npz = np.load(mod.DB_DIR / "embeddings.npz", allow_pickle=True)
                    api_db = {k: dict(zip(npz["pid"], npz[k])) for k in npz.files if k.startswith("vec_")}
                own = [x for x in audit.self_of.get(pid, []) if x in api_db.get(emb, {})]
                if p.get("slide_h5") and Path(p["slide_h5"]).is_file():
                    qvec = api.query_vector(api.load(mod.DB_DIR), api.embed_h5_info(p["slide_h5"])["vector"], emb)
                    photo = (qvec, api_db[emb])
                elif own:                                       # 원래 TCGA 슬라이드 특징 (대응표로 찾음)
                    photo = (np.asarray(api_db[emb][own[0]]), api_db[emb])
                elif audit.self_of.get(pid) and mod.VH_FEATURES.is_file():   # DB에 없으면 가상 병원 슬라이드 특징
                    z = np.load(mod.VH_FEATURES)
                    names = [str(n) for n in z["names"]]
                    cand = sorted((i for i, n in enumerate(names) if n[:12] in audit.self_of[pid]),
                                  key=lambda i: (not names[i].endswith("DX1"), names[i]))
                    if cand:
                        qvec = api.query_vector(api.load(mod.DB_DIR), z["vectors"][cand[0]].astype(float), emb)
                        photo = (qvec, api_db[emb])
            if not a_.no_rerun:
                rerun = mod.run(p, {})
        audit_result(audit, pid, res, version=api.VERSION, validator=validator, qi=qi, rerun=rerun, photo=photo)

    rows = audit.rows
    print(f"검수: 결과 {len(files)}개 · 대응표 {n_map}줄 · 다시 찾기 {'안 함' if a_.no_rerun else '함'}")
    for f in files:
        mine = [r for r in rows if r["patient"] == f.parent.name]
        print(f"  {f.parent.name}: " + ("OK" if not mine else " · ".join(
            f"{lv} {sum(r['level'] == lv for r in mine)}" for lv in ("틀림", "빠짐", "확인 필요", "확인 못함") if any(r["level"] == lv for r in mine))))
    maps = [r for r in rows if r["check"] == "③ 대응표"]
    print("  대응표: " + ("OK" if not maps else " · ".join(
        f"{lv} {sum(r['level'] == lv for r in maps)}" for lv in ("틀림", "빠짐", "확인 필요", "확인 못함") if any(r["level"] == lv for r in maps))))
    if rows:
        groups = {}
        for r in rows:
            groups.setdefault((r["check"], r["level"], re.sub(r"^\d+위 \S+ ?", "", r["where"]).split(" ")[0]), []).append(r)
        print()
        for (check, level, _), rs in groups.items():
            print(f"[{check} · {level}] {len(rs)}건")
            for r in rs[:5]:
                print(f"   {r['patient']} · {r['where']}: 결과 {r['shown'][:70]} | 원본 {r['source'][:70]}")
            if len(rs) > 5:
                print(f"   … {len(rs) - 5}건 더 (csv)")
        a_.out.mkdir(parents=True, exist_ok=True)
        out = a_.out / f"audit_{datetime.now():%Y%m%d_%H%M%S}.csv"
        with out.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["patient", "check", "level", "where", "shown", "source"])
            w.writeheader()
            w.writerows(rows)
        print(f"\n저장: {out}")
    return 1 if any(r["level"] in ("틀림", "빠짐") for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
