"""TCGA ① 수술 후 가상환자마다 ESMO 경로 답지(expected/guideline.json, C 형식 초안)를 만든다.

처방 모듈과 따로 계산한다: 추천·검색 코드(src/recommend, src/rag)를 불러 쓰지 않고, 정답 confirmed_state와
C의 ESMO 청크 파일(data/chunks/*.json)만 읽는다. 대응 규칙은 data/virtual_hospital/rules/esmo_path_rules.csv
(규칙 id, 정답 청크, 그림 경로, 정답이 아닌 청크, 근거). 규칙은 ESMO EBC 2024 그림 4~7과 본문만 보고 정했고,
추천 결과를 보고 고치지 않는다 (보류 세트와 같은 원칙). C가 검수하기 전까지 status는 draft.

수술 먼저 한 보조요법 결정만 다룬다 (TCGA ①은 선행요법 환자를 뺐다, 규칙 S-02). 경로를 하나로 정할 수 없는 환자는
status unresolved로 두고 채점에서 뺀다. 재발(TCGA ②)·de novo(③)는 아직 만들지 않는다 (MBC 그림, 사례 29명).

실행 (team_project 폴더, team_project 환경): python -m src.virtual_hospital.scripts.esmo_answer [--check]
결과: tcga/charts/<VH-T…>/expected/guideline.json, reports/esmo_answer_summary.csv,
검수표 reports/esmo_answer_review.csv (규칙마다 고르게 최대 5명. C가 status·reviewer·reviewed_on·note를 채우면 다시 만들어도
남고, 그 환자의 정답 청크가 바뀌면 draft로 돌아간다. reviewed인 환자는 guideline.json에도 reviewed로 적힌다)
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from src.virtual_hospital.scripts.common import MINI, OUT, REPORTS, read_csv, write_csv

RULES = OUT / "rules" / "esmo_path_rules.csv"
REVIEW = REPORTS / "esmo_answer_review.csv"
REVIEW_COLS = ["case", "rules", "subtype", "pt", "pn", "menopausal_status", "molecular_subtype", "high_risk_esmo",
               "gBRCA", "expected", "status", "reviewer", "reviewed_on", "note"]
PER_RULE = 5
PREFIX = "esmo-ebc-2024-02-"
FORMAT = "C guideline expected v0.1"


def _rules():
    return {r["rule_id"]: r for r in read_csv(RULES)}


def _chunk_pages():
    """청크 id → (소단원, 쪽). 답지의 sources 칸에 쓴다."""
    pages = {}
    for name in ("esmo_chunks.json", "esmo_algorithm_chunks.json"):
        data = json.loads((MINI / "data" / "chunks" / name).read_text(encoding="utf-8"))
        for c in data if isinstance(data, list) else data.get("chunks", []):
            pages[c["chunk_id"]] = (c.get("section"), c.get("page_start"))
    return pages


def _get(items, key):
    if key.startswith("markers."):
        return ((items.get("markers") or {}).get(key.split(".", 1)[1]) or {}).get("confirmed")
    return (items.get(key) or {}).get("confirmed")


def choose(items: dict) -> tuple[list[str], dict]:
    """정답 확정값 → (적용할 규칙 id 목록, 자리 채우기 값 {ET}·{FIG4}·그림 경로 바꾸기). 첫 규칙이 U로 끝나면 unresolved."""
    sub = _get(items, "subtype")
    pt, pn = _get(items, "stage.pt") or "", _get(items, "stage.pn")
    meno = _get(items, "menopausal_status")
    gbrca = _get(items, "markers.gBRCA") == "positive"
    risk = _get(items, "high_risk_early") or {}
    stage23 = not pt.startswith("T1") or pn == "positive"
    fill = {}
    if sub == "TNBC":
        if pt == "T1b" and pn == "negative":
            ids = ["E-TN1"]
        elif pt == "T1" and pn == "negative":
            return ["E-TN-U"], fill
        else:
            ids = ["E-TN2"]
        return ids + (["E-TNB"] if gbrca and stage23 else []), fill
    if sub in ("HR+/HER2+", "HR-/HER2+"):
        ids = ["E-H3"] if pn == "positive" else ["E-H1"] if pt.startswith("T1") else ["E-H2"]
        return ids + (["E-HHR"] if sub == "HR+/HER2+" else []), fill
    # HR+/HER2-
    fill["{ET}"] = {"premenopausal": ["hrpos-6308eb"], "postmenopausal": ["hrpos-0656d9"]}.get(meno,
                                                                                         ["hrpos-6308eb", "hrpos-0656d9"])
    lum = _get(items, "molecular_subtype") or ""
    if lum.startswith("Luminal B"):
        ids = ["E-LB"]
        if gbrca:
            fill["fig5-d83cba"] = "fig5-6ffe04"
    elif risk.get("esmo") == "yes":
        ids = ["E-LAH"]
        if gbrca:
            fill["fig5-21a119"] = "fig5-f453eb"
    elif risk.get("esmo") == "no":
        ids = ["E-LAL"]
        stage1 = pt.startswith("T1") and pn == "negative"
        fill["{FIG4}"] = (["fig4-0196bf"] if meno == "postmenopausal"
                          else ["fig4-08ac92"] if stage1 else ["fig4-a14908"])
    else:
        return ["E-LA-U"], fill
    # abemaciclib (1f97a2 "stage III or high-risk stage II")는 ESMO 기준으로 켠다: III기(병기 III 또는 pT4) 또는 ESMO
    # 고위험(confirmed high_risk_early.esmo). HIRA 고위험을 쓰면 림프절 수가 없는 III기(VH-T0131)가 빠진다 (C 검수 2026-12-10)
    stage3 = (_get(items, "stage.group") or "").startswith("III") or pt.startswith("T4")
    if stage3 or risk.get("esmo") == "yes":
        ids.append("E-ABE")
    if gbrca and risk.get("hira") == "yes":
        ids.append("E-OLA")
    return ids, fill


def _expand(cell: str, fill: dict) -> list[str]:
    out = []
    for x in filter(None, cell.split("|")):
        for y in fill.get(x, [x]) if x.startswith("{") else [fill.get(x, x)]:
            out.append(PREFIX + y)
    return out


def answer(ref: str, items: dict, rules: dict, pages: dict) -> dict:
    ids, fill = choose(items)
    doc = {"format": FORMAT, "patient_ref": ref, "input": "expected/confirmed_state.json",
           "decision": ["setting", "subtype", "line"], "rules": ids}
    if ids[0].endswith("-U"):
        return doc | {"expected_chunks": [], "expected_algorithm": [], "not_expected": [], "sources": [],
                      "status": "unresolved", "reviewer": None, "reviewed_on": None, "note": rules[ids[0]]["note"]}
    want, alg, nots = [], [], []
    for i in ids:
        r = rules[i]
        want += _expand(r["expected_chunks"], fill)
        alg += _expand(r["expected_algorithm"], fill)
        nots += _expand(r["not_expected"], fill)
    want, alg = list(dict.fromkeys(want)), list(dict.fromkeys(alg))
    nots = [c for c in dict.fromkeys(nots) if c not in want]
    sources = [{"doc": "ESMO EBC 2024-02", "section": pages.get(c, (None, None))[0], "page": pages.get(c, (None, None))[1]}
               for c in want + alg]
    missing = [c for c in want + alg + nots if c not in pages]
    if missing:
        raise SystemExit(f"{ref}: ESMO 청크 파일에 없는 id {missing} (esmo_path_rules.csv 확인)")
    return doc | {"expected_chunks": want, "expected_algorithm": alg, "not_expected": nots,
                  "sources": list({json.dumps(s, ensure_ascii=False): s for s in sources}.values()),
                  "status": "draft", "reviewer": None, "reviewed_on": None,
                  "note": " / ".join(f"[{i}] {rules[i]['note']}" for i in ids)}


def _short(doc: dict) -> str:
    return " | ".join(c.replace(PREFIX, "") for c in doc["expected_chunks"] + doc["expected_algorithm"])


def review_rows(docs: dict, items: dict, old: dict) -> list[dict]:
    """규칙(첫 규칙)마다 번호 순으로 고르게 PER_RULE명. 예전 검수 칸은 정답 청크가 같을 때만 남긴다."""
    by = {}
    for ref, doc in docs.items():
        if doc["status"] != "unresolved":
            by.setdefault(doc["rules"][0], []).append(ref)
    rows = []
    for rule in sorted(by):
        refs = by[rule]
        k = min(PER_RULE, len(refs))
        for ref in [refs[int(i * len(refs) / k)] for i in range(k)]:
            it, doc = items[ref], docs[ref]
            row = {"case": ref, "rules": "+".join(doc["rules"]), "subtype": _get(it, "subtype"),
                   "pt": _get(it, "stage.pt"), "pn": _get(it, "stage.pn"), "menopausal_status": _get(it, "menopausal_status"),
                   "molecular_subtype": _get(it, "molecular_subtype"),
                   "high_risk_esmo": (_get(it, "high_risk_early") or {}).get("esmo"), "gBRCA": _get(it, "markers.gBRCA"),
                   "expected": _short(doc), "status": "draft", "reviewer": "", "reviewed_on": "", "note": ""}
            prev = old.get(ref)
            if prev and prev.get("expected") == row["expected"]:
                row |= {k: prev.get(k) or "" for k in ("status", "reviewer", "reviewed_on", "note")}
            rows.append(row)
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="쓰지 않고 저장된 답지와 같은지만 본다")
    a = ap.parse_args(argv)
    rules, pages = _rules(), _chunk_pages()
    old = {r["case"]: r for r in read_csv(REVIEW)} if REVIEW.exists() else {}
    charts = sorted((OUT / "tcga" / "charts").iterdir())
    docs, items = {}, {}
    for d in charts:
        cs = json.loads((d / "expected" / "confirmed_state.json").read_text(encoding="utf-8"))
        items[d.name] = cs["items"]
        docs[d.name] = answer(cs["patient_ref"], cs["items"], rules, pages)
    review = review_rows(docs, items, old)
    for r in review:
        if r["status"] == "reviewed":
            docs[r["case"]] |= {"status": "reviewed", "reviewer": r["reviewer"], "reviewed_on": r["reviewed_on"]}
    count, diff = Counter(), []
    for d in charts:
        doc = docs[d.name]
        count[(doc["rules"][0], doc["status"])] += 1
        path = d / "expected" / "guideline.json"
        text = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
        if a.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                diff.append(d.name)
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
    rows = [{"rule_id": k[0], "status": k[1], "patients": n} for k, n in sorted(count.items())]
    if a.check:
        if [r["case"] for r in review] != list(old):
            diff.append("esmo_answer_review.csv")
        print(f"다른 답지 {len(diff)}건 {diff[:10]}")
        return 1 if diff else 0
    write_csv(REPORTS / "esmo_answer_summary.csv", rows)
    write_csv(REVIEW, review, REVIEW_COLS)
    for r in rows:
        print(r)
    print(f"답지 {len(charts)}건 (unresolved {sum(n for k, n in count.items() if k[1] == 'unresolved')}), 검수표 {len(review)}명")
    return 0


if __name__ == "__main__":
    sys.exit(main())
