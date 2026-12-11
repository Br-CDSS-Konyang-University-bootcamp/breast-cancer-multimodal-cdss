"""통합 리포트: 앞 모듈 결과(runs/<환자>/<모듈>.json)를 모듈마다 한 칸(section)으로 정리한다.

한 칸의 모양 (화면 web/modules/report/panel.js가 그대로 그림):
  {"module": id, "title": 제목, "state": ok | no_result | not_run | off,
   "headline": 한 줄 결론, "tone": danger | warn | ok | info | neutral,
   "lines": [핵심 문장], "cautions": [주의], "image": data URI 또는 None, "source": 출처 한 줄,
   "created_at": 그 모듈 결과를 만든 시각 (실행 전 · 해당 없음은 None)}
문장은 모듈 결과의 숫자만 옮기고 새 판단을 만들지 않는다 (LLM 문장 생성은 아직 연결 전).

data.digest: 결과 요약 [{"label", "text", "note", "tone"}]. 환자 한 줄 + 모듈 결론을 치료 순서대로 모으기만 하고
  새 판단은 만들지 않는다. "note"는 그 모듈이 직접 낸 안내(예: 림프절 alert)를 그대로 옮긴 것. 화면 · PDF가 씀.

data.checks: 이 환자 자료에서 확인이 필요한 것만 모은 목록 [{"module", "title", "text"}].
  모든 환자에게 늘 붙는 안내문(학습 대상 · 연구용 등)은 넣지 않는다. 화면 맨 위 "확인 필요" 상자와 PDF가 씀.
"""
from __future__ import annotations

import importlib.util
import re
from datetime import datetime, timezone
from pathlib import Path

MODULE = {"id": "report", "title": "통합 리포트", "kind": "report", "stage": None, "owner": "D"}

# 림프절 모델 성능 (BCNB 테스트 세트 · 기준 0.353 고정). 모델을 바꾸면 여기도 고친다
LN_METRICS = {"auc": 0.874, "sensitivity": 0.905, "specificity": 0.687, "npv": 0.920, "tcga_auc": 0.605}
TITLES = {"lymph_node": "림프절 전이 예측", "recurrence": "원격 재발 위험",
          "similar_cases": "유사 환자", "prescription": "처방 후보"}


def check(patient: dict) -> str | None:
    return None


def _pct(x, digits: int = 0) -> str:
    return f"{x:.{digits}%}" if isinstance(x, (int, float)) else "-"


def _section(module_id: str, state: str, headline: str, **kw) -> dict:
    return {"module": module_id, "title": TITLES.get(module_id, module_id), "state": state, "headline": headline,
            "tone": kw.get("tone", "neutral"), "lines": kw.get("lines", []), "cautions": kw.get("cautions", []),
            "image": kw.get("image"), "source": kw.get("source", ""), "advice": kw.get("advice")}


MODULES_DIR = Path(__file__).resolve().parents[1]
_checks: dict = {}


def _check(module_id: str):
    """그 모듈의 check() (사이드바가 버튼을 끄는 이유와 같은 함수). 못 읽으면 None."""
    if module_id not in _checks:
        try:
            spec = importlib.util.spec_from_file_location(f"report_peek_{module_id}", MODULES_DIR / module_id / "module.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _checks[module_id] = mod.check
        except Exception:   # 모듈 하나를 못 읽어도 리포트는 만든다
            _checks[module_id] = None
    return _checks[module_id]


def _caption_lines(text: str) -> list[str]:
    """'빨강 = …, 파랑 = … (…). 색 진하기는 …' → 줄마다 하나 (쉼표 · 마침표에서 나눔, 괄호 안은 그대로)."""
    parts = re.split(r"[,.]\s+(?![^(]*\))", (text or "").strip().rstrip("."))
    return [p.strip() for p in parts if p.strip()]


def _not_run(module_id: str, patient: dict) -> dict:
    check_fn = _check(module_id)
    try:
        reason = check_fn(patient) if check_fn else None
    except Exception:
        reason = None
    if reason:
        return _section(module_id, "off", f"해당 없음 · {reason}")
    return _section(module_id, "not_run", "아직 실행하지 않음")


def lymph_node(r: dict) -> dict:
    d = r["data"]
    if d.get("status") != "ok":
        return _section("lymph_node", "no_result", "예측 결과 없음", lines=[d.get("reason", "")])
    rec = d["result"]
    p, thr = rec["p_node_positive"], rec["threshold"]
    high = rec["risk_label"] == "전이 의심"
    m = LN_METRICS
    if high:
        meaning = rec.get("alert") or "전이 의심: 겨드랑이 초음파 재확인 권고 · 수술 범위 계획 참고"
    else:
        meaning = (f"전이 가능성 낮음. 다만 이 판정 환자 100명 중 약 {round((1 - m['npv']) * 100)}명은 실제 전이가 있었으므로 "
                   "감시림프절 생검을 생략하는 근거로 쓰지 않습니다.")
    lines = [
        f"수술 전 생검 H&E로 예측한 겨드랑이 림프절 전이 확률 {_pct(p)} (판정 기준 {_pct(thr)})",
        meaning,
        f"모델 성능 (BCNB 테스트 세트): AUC {m['auc']:.3f} · 민감도 {_pct(m['sensitivity'], 1)} · "
        f"특이도 {_pct(m['specificity'], 1)} · 음성 예측도 {_pct(m['npv'], 1)}",
    ]
    cautions = list(d.get("warnings", []))
    cautions.append("영상 림프절 음성(cN0) 생검 환자로만 학습 · 다른 병원 자료(TCGA)에서는 AUC "
                    f"{m['tcga_auc']:.3f}로 낮아 다시 맞추기 전에는 참고용")
    if rec.get("bin_note"):
        cautions.append(rec["bin_note"])
    note = (rec.get("slide_image") or {}).get("note", "")
    source = " · ".join(x for x in (rec.get("model_version"), d.get("bcnb_id"), r.get("created_at"),
                                    rec.get("disclaimer"), rec.get("powered_by")) if x)
    return _section("lymph_node", "ok", f"{rec['risk_label']} · 전이 확률 {_pct(p)}",
                    tone="danger" if high else "ok", lines=lines, cautions=cautions,
                    image={"uri": (d.get("images") or {}).get("slide"), "caption": _caption_lines(note)} if (d.get("images") or {}).get("slide") else None,
                    source=source,
                    advice=(rec.get("alert") or "겨드랑이 초음파 재확인 권고 · 수술 범위 계획 참고") if high
                    else "저위험이어도 감시림프절 생검을 생략하는 근거로 쓰지 않음")


def recurrence(r: dict) -> dict:
    d = r["data"]
    if d.get("status") != "ok":
        return _section("recurrence", "no_result", r["summary"], lines=[d.get("reason", "")])
    rec = d["result"]
    tone = {"high": "danger", "intermediate": "warn", "low": "ok"}.get(rec.get("group"), "neutral")
    lines = [f"수술 H&E로 추정한 10년 원격 재발 확률 {_pct(rec.get('prob_10y_distant'), 1)} → {rec.get('group_label')}"]
    if rec.get("hazard_ratio_vs_low"):
        lines.append(f"저위험군 대비 위험비 {rec['hazard_ratio_vs_low']:.1f}배")
    genes = [g["gene"] for g in rec.get("top_genes", [])[:3]]
    if genes:
        lines.append("점수에 크게 기여한 유전자: " + ", ".join(genes))
    cautions = list(d.get("warnings", []))
    if rec.get("disclaimer"):
        cautions.append(rec["disclaimer"])
    source = " · ".join(x for x in ((rec.get("model") or {}).get("name"), (rec.get("patient_status") or {}).get("label"),
                                    r.get("created_at")) if x)
    return _section("recurrence", "ok", f"{rec.get('group_label')} · 10년 원격 재발 {_pct(rec.get('prob_10y_distant'), 1)}",
                    tone=tone, lines=lines, cautions=cautions, source=source)


def similar_cases(r: dict) -> dict:
    d = r["data"]
    q, s = d.get("query") or {}, d.get("summary") or {}
    n = s.get("neighbors", 0)
    if not n:
        return _section("similar_cases", "no_result", r["summary"])
    count = lambda key: f"{s.get(key, 0)}/{n}명"
    lines = [f"{q.get('subtype')} 과거 환자 {q.get('candidates')}명 중 가장 비슷한 {n}명 "
             f"(비교 기준 {(d.get('input') or {}).get('basis', '-')})",
             f"받은 치료: 항암 {count('chemo')} · 호르몬 {count('hormone')} · HER2 표적 {count('her2_targeted')} · 방사선 {count('radiation')}",
             f"이후 재발 {count('recurrence')}"]
    cautions = [x for x in [d.get("warning"), *(d.get("context_notes") or [])] if x]
    prov = d.get("provenance")
    source = prov if isinstance(prov, str) else r.get("created_at", "")
    return _section("similar_cases", "ok", f"비슷한 과거 환자 {n}명 · 재발 {s.get('recurrence', 0)}명",
                    tone="info", lines=lines, cautions=cautions, source=source)


def prescription(r: dict) -> dict:
    d = r["data"]
    if d.get("confirmed_version") is None:
        return _section("prescription", "no_result", "처방 조건 확정 전 (화면 1)")
    lines = [f"확정한 처방 조건 v{d['confirmed_version']} 기준"]
    for o in d.get("options", [])[:3]:
        lines.append(f"{o['rank']}안 {o.get('therapy')} · 근거 {o.get('evidence') or '-'} · {o.get('reimbursement') or '급여 정보 없음'}")
    dec = d.get("decision")
    if dec:
        headline = f"의사 선택: {dec.get('therapy') or dec.get('action')}"
        lines.append(f"의사 선택 {dec.get('therapy') or dec.get('action')}"
                     + (f" ({dec['selected_rank']}안)" if dec.get("selected_rank") else "")
                     + (f" · {dec['decided_at']}" if dec.get("decided_at") else ""))
    elif d.get("options"):
        headline = f"후보 {len(d['options'])}안 · 1안 {d['options'][0].get('therapy')} (의사 선택 전)"
    else:
        headline = d.get("out_of_scope_reason") or "추천 전 (화면 2에서 만듦)"
    cautions = [d["out_of_scope_reason"]] if d.get("out_of_scope_reason") else []
    return _section("prescription", "ok", headline, tone="info", lines=lines, cautions=cautions,
                    source=r.get("created_at", ""))


PATIENT_FIELDS = {"age": "나이", "histology": "조직형", "subtype": "아형"}


def checks(patient: dict, results: dict, sections: list[dict]) -> list[dict]:
    """확인 필요 목록: 환자 정보 빈칸, 결과 없음 · 실행 전, 모듈이 이 환자에게만 낸 경고, 처방 확정 · 선택 전."""
    out = []
    add = lambda module_id, text: out.append({"module": module_id, "title": TITLES.get(module_id, "환자 정보"), "text": text})
    empty = [label for key, label in PATIENT_FIELDS.items() if patient.get(key) in (None, "", "—")]
    if empty:
        add("patient", "빈칸: " + " · ".join(empty))
    for s in sections:
        if s["state"] in ("no_result", "not_run"):
            add(s["module"], ("실행 전: " if s["state"] == "not_run" else "결과 없음: ") + s["headline"])
    d = lambda module_id: (results.get(module_id) or {}).get("data") or {}
    # 림프절 · 재발 warnings는 이 환자 조건(학습 세트, 영상 cN, 실행 조건)에서만 생김. 늘 붙는 disclaimer는 뺌
    for module_id in ("lymph_node", "recurrence"):
        for w in d(module_id).get("warnings") or []:
            add(module_id, w)
    for note in d("similar_cases").get("context_notes") or []:
        add("similar_cases", note)
    p = d("prescription")
    if results.get("prescription") and p.get("confirmed_version") is not None:   # 확정 전은 위 "결과 없음"에 이미 들어감
        if p.get("out_of_scope_reason"):
            add("prescription", p["out_of_scope_reason"])
        elif not p.get("options"):
            add("prescription", "추천 후보 없음 (처방 추천 화면 2에서 만듦)")
        elif not p.get("decision"):
            add("prescription", "의사 선택 전 (처방 추천 화면 2)")
    return out


SEX = {"female": "여성", "male": "남성"}


def digest(patient: dict, sections: list[dict], check_list: list[dict]) -> list[dict]:
    """결과 요약: 환자 한 줄, 결과가 있는 모듈의 결론(+ 그 모듈이 낸 안내), 해당 없음 · 실행 전 모음, 확인할 것 수."""
    out = []
    who = [f"{patient['age']}세" if patient.get("age") else None, SEX.get(patient.get("sex"), patient.get("sex")),
           patient.get("histology"), patient.get("subtype"), patient.get("stage_label")]
    who = [w for w in who if w and w != "—"]
    if who:
        out.append({"label": "환자", "text": " · ".join(who), "note": None, "tone": "neutral"})
    for sec in sections:
        if sec["state"] == "ok":
            out.append({"label": sec["title"], "text": sec["headline"], "note": sec.get("advice"), "tone": sec["tone"]})
    off = [f"{sec['title']} ({sec['headline'].removeprefix('해당 없음 · ')})" for sec in sections if sec["state"] == "off"]
    if off:
        out.append({"label": "해당 없음", "text": " · ".join(off), "note": None, "tone": "neutral"})
    waiting = [sec["title"] for sec in sections if sec["state"] in ("not_run", "no_result")]
    if waiting:
        out.append({"label": "결과 없음", "text": " · ".join(waiting) + " (아직 실행 전이거나 결과 없음)", "note": None, "tone": "neutral"})
    if check_list:
        out.append({"label": "확인할 것", "text": f"{len(check_list)}건 (맨 위 '확인 필요' 참고)", "note": None, "tone": "warn"})
    return out


BUILDERS = {"lymph_node": lymph_node, "recurrence": recurrence, "similar_cases": similar_cases, "prescription": prescription}


def run(patient: dict, results: dict) -> dict:
    summaries = {module_id: r["summary"] for module_id, r in results.items() if module_id != "report"}
    sections = []
    for module_id, build in BUILDERS.items():
        r = results.get(module_id)
        try:
            sec = build(r) if r else _not_run(module_id, patient)
        except (KeyError, TypeError) as err:   # 모듈 결과 모양이 바뀌면 리포트 전체가 죽지 않게
            sec = _section(module_id, "no_result", "결과를 읽지 못함", lines=[f"{type(err).__name__}: {err}"])
        sec["created_at"] = (r or {}).get("created_at")   # 요약 칸에 보일 시각 (출처 문장에서 잘라 쓰지 않음)
        sections.append(sec)
    done = [s for s in sections if s["state"] == "ok"]
    summary = (" / ".join(f"{s['title']}: {s['headline']}" for s in done) if done else "아직 실행한 모듈이 없음")
    info = {k: patient.get(k) for k in ("id", "chart_ref", "source", "age", "histology", "subtype", "stage_label")}
    check_list = checks(patient, results, sections)
    return {"summary": summary,
            "data": {"patient": info, "sections": sections, "checks": check_list,
                     "digest": digest(patient, sections, check_list),
                     "module_summaries": summaries,
                     "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")}}
