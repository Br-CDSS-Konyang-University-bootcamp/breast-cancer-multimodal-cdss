"""화면 2 처방 추천·선택. 화면 1 서버(screen1.py)가 이 모듈의 함수를 불러 /screen2와 /api/rec/* 를 연다.

화면 규격: notes/ui_design_2026-10-21.md §5 (재진 화면을 화면 2로 씀, 2026-11-02).
  왼쪽 ① 확정한 환자 상태 (confirmed_state)  오른쪽 위 ② 처방 추천 5안  오른쪽 아래 ③ 의사 처방 선택 → prescription_decision

흐름: 화면 1이 확정 파일(v<n>.json)을 저장 → 화면 2가 그 파일로
  C retrieve_for_recommend(confirmed_state) → 지침·급여 청크
  B recommend(confirmed_state, tests_needed, 청크, 로컬 LLM, index_status) → recommendation
    (검사 권고 tests_needed도 확정값 기준: B tests_needed_confirmed. patient_state는 차트에만 있는
     HER2 IHC 2+·ISH 없음과 '결과 대기' 원문에만 쓴다, 2026-12-09)
  를 백그라운드로 돌린다 (CPU에서 수 분). 결과는 data/app/recommendations/<patient_ref>/c<확정 버전>.json에 두고 다시 쓴다.
- LLM은 이 PC 주소의 Ollama만 쓴다 (B make_llm이 주소를 확인). 모델: llm/config.toml [recommend] (B 선택 qwen3:14b,
  2026-11-02, src/recommend/README.md "LLM 모델"). [recommend]가 없을 때만 --model을 쓴다.
  --llm-host http://127.0.0.1:11435 = GPU 서버 (SSH 터널). B make_llm이 이 PC 주소인지 확인하므로 터널로만 쓸 수 있다.
- prescription_decision.json은 스키마가 아직 없다 (ui_design §7.2 제안 형식). data/app/decisions/<patient_ref>/v<n>.json.
- 5안 정렬 (ui_design §5.3 제안, B 결정 전): ESMO 근거 수준(LoE I > II …, GoR A > B …) → 급여 등급 → LLM이 낸 순서.
  급여 등급은 급여·급여(조건 확인 필요)를 하나로, 그다음 허가초과 인정, 그다음 급여 기준 없음 (2026-11-30 A 결정).
  급여와 조건 확인 필요를 나누면 VC-0104·0136에서 조건 확인이 필요한 pembrolizumab 병용보다 급여인 항암 단독 후보가
  1안으로 올라왔고, 급여로 나누지 않으면 급여 기준이 없는 pembrolizumab + sacituzumab govitecan이 1안이 됐다.
"""
from __future__ import annotations

import csv
from dataclasses import replace
import json
import re
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

from jsonschema import Draft202012Validator

from src.input.script import confirmed as c

ROOT = c.ROOT
DECISION_SCHEMA = ROOT / "src" / "app" / "prescription_decision.json"   # 초안, 4명 검토 뒤 schemas/로 (prescription_decision_proposal.md)
DEFER_REASONS = ("pending_test", "mdt", "patient_discussion", "other")
REC_DIR = ROOT / "data" / "app" / "recommendations"
DECISION_DIR = ROOT / "data" / "app" / "decisions"
INDEX_STATUS = ROOT / "data" / "reimbursement" / "index_status.json"
DRUG_NAMES = ROOT / "data" / "dictionaries" / "drug_names.csv"
DEFAULT_MODEL = "qwen3:14b"   # [recommend]가 없을 때만. 이 PC Ollama에는 모델이 없어 --llm-host(GPU 터널)로 쓴다
SHOWN = 5
REIMB_TIER = {"covered": 0, "covered_conditions_unverified": 0, "offlabel_approved": 1, "no_criteria": 2}
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5}


def drug_list() -> list[str]:
    """기타 처방에서 고를 약 (drug_names.csv의 일반명)."""
    with open(DRUG_NAMES, encoding="utf-8-sig", newline="") as f:
        names = {g.strip() for r in csv.DictReader(f) for g in (r["generic_names"] or "").split(";") if g.strip()}
    return sorted(names)


def drug_types(names: list[str]) -> dict[str, dict]:
    """기타 처방 약 고르기의 종류 · 세부 (2026-12-11 A 요청). 약마다 drug_classes.csv의 drug_class_ko(종류)와 drug_subclass(세부).
    요법 조합 이름(예: docetaxel+cyclophosphamide)은 성분 약의 종류 · 세부를 모두 붙인다 (A 결정 2026-12-11)."""
    with open(DRUG_NAMES.parent / "drug_classes.csv", encoding="utf-8-sig", newline="") as f:
        rows = {r["generic_name"].strip().lower(): r for r in csv.DictReader(f)}
    out = {}
    for name in names:
        parts = [rows.get(p.strip().lower()) for p in name.split("+")]
        # 세부는 그 성분의 종류와 짝으로 둔다 (조합의 tamoxifen이 내분비요법이라고 doxorubicin의 안트라사이클린이 내분비요법 세부로 보이지 않게)
        pairs = [[r["drug_class_ko"].strip(), (r["drug_subclass"] or "").strip()] for r in parts if r and r["drug_class_ko"].strip()]
        out[name] = {"classes": list(dict.fromkeys(c for c, _ in pairs)),
                     "pairs": [list(x) for x in dict.fromkeys(tuple(x) for x in pairs)]}
    return out


def lhrh_drugs() -> list[str]:
    """LHRH 작용제 (drug_classes.csv의 drug_subclass LHRH_agonist). 약 조합 중 이 약만 다른 조합은 화면 2에서 한 줄로
    묶고 약을 고르게 한다 (2026-11-26, OFS-tamoxifen → goserelin 또는 leuprolide + tamoxifen)."""
    with open(DRUG_NAMES.parent / "drug_classes.csv", encoding="utf-8-sig", newline="") as f:
        return [r["generic_name"].strip() for r in csv.DictReader(f) if (r.get("drug_subclass") or "").strip() == "LHRH_agonist"]


def evidence_key(evidence: str | None) -> tuple[int, int]:
    """"LoE I, GoR A" · "I, A" → (1, 1). 읽지 못하면 맨 뒤."""
    m = re.search(r"\b(IV|V|I{1,3})\s*,\s*(?:GoR\s*)?([A-E])\b", evidence or "")
    return (ROMAN[m.group(1)], ord(m.group(2)) - 64) if m else (9, 9)


def her2_drugs() -> set[str]:
    """HER2 표적치료 약 (drug_classes.csv의 drug_class HER2-targeted Therapy)."""
    with open(DRUG_NAMES.parent / "drug_classes.csv", encoding="utf-8-sig", newline="") as f:
        return {r["generic_name"].strip().lower() for r in csv.DictReader(f)
                if (r.get("drug_class") or "").strip() == "HER2-targeted Therapy"}


def has_anti_her2(option: dict, drugs: set[str]) -> bool:
    """후보에 HER2 표적치료가 있는지. 약 목록이 없는 후보("adjuvant ChT combined with 1 year of anti-HER2 therapy")는 요법 글로 본다."""
    if any((d or "").lower() in drugs for d in option.get("drugs") or []):
        return True
    text = option.get("therapy") or ""
    return bool(re.search(r"anti-?HER2|HER2-(?:targeted|directed)", text, re.I)) or any(
        re.search(rf"\b{re.escape(d)}\b", text, re.I) for d in drugs)


def her2_early(confirmed_state: dict) -> bool:
    """확정값이 HER2 양성 조기·국소 진행 (전이 아님)."""
    it = confirmed_state.get("items") or {}
    return "HER2+" in str((it.get("subtype") or {}).get("confirmed") or "") and \
        (it.get("setting.disease") or {}).get("confirmed") != "metastatic"


def ranked(options: list[dict], chunk_order: list[str] | None = None, her2_first: bool = False) -> list[dict]:
    """근거 수준 → 급여 구분 → C 검색 순위 → LLM이 적은 순서. C 검색 순위는 후보가 인용한 지침 청크 중 가장 앞 순위다.
    her2_first(HER2 양성 조기)면 HER2 표적치료가 든 후보를 그보다 먼저 둔다. 내분비요법만인 후보는 항HER2 요법에 더하는
    것이지 대신하는 것이 아니다 (2026-12-11: VH-T0438·T0491은 LLM이 항HER2 요법을 먼저 적었는데 근거가 같은 I, A라
    급여 '급여'인 AI가 '기준 없음'인 항HER2 요법을 앞질러 1순위가 AI만 되었다).
    근거·급여가 같은 후보끼리 LLM이 적은 순서로 1순위가 바뀌지 않게 한다 (2026-12-09: VC-0116은 같은 지침 청크를 받고도
    실행마다 LLM 순서가 달라 1순위가 Anthracycline 961901 ↔ Carboplatin 015580으로 바뀌었다. 저장된 6번 실행에서
    VC 1순위 정답 24~26/28 → 26~27/28, 잃은 사례 없음)."""
    pos = {c: k for k, c in enumerate(chunk_order or [])}

    def retrieval_rank(o):
        hits = [pos[c] for c in o.get("citations") or [] if c in pos]
        return min(hits) if hits else len(pos)
    her2 = her2_drugs() if her2_first else set()
    order = sorted(range(len(options)), key=lambda i: (her2_first and not has_anti_her2(options[i], her2),
                                                       evidence_key(options[i].get("evidence")),
                                                       REIMB_TIER.get(options[i].get("reimbursement"), 9),
                                                       retrieval_rank(options[i]), i))
    return [{**options[i], "index": i} for i in order]


def chunk_card(ch: dict) -> dict:
    """인용 청크를 화면에 보일 만큼만 (출처, 판, 쪽, 소단원, 본문 앞부분). 원문 파일은 이 PC에만 있다."""
    return {"chunk_id": ch.get("chunk_id"), "doc_type": ch.get("doc_type"), "source": ch.get("source"),
            "version": ch.get("version"), "section": ch.get("section"), "page_start": ch.get("page_start"),
            "page_end": ch.get("page_end"), "text": (ch.get("text") or "")[:600]}


def current_booklet() -> str | None:
    """지금 색인에 반영된 공고책자 판 (data/reimbursement/index_status.json의 booklet_date). 파일이 없으면 None."""
    try:
        with open(INDEX_STATUS, encoding="utf-8") as f:
            return (json.load(f).get("index_status") or {}).get("booklet_date")
    except (OSError, ValueError):
        return None


class Recommender:
    """추천 작업 (환자·확정 버전마다 하나). 서버 요청 스레드와 따로 돈다."""

    def __init__(self, bm, model: str = DEFAULT_MODEL, rec_dir: Path = REC_DIR, host: str | None = None):
        self.bm, self.model, self.rec_dir, self.host = bm, model, rec_dir, host
        self.jobs: dict[str, dict] = {}
        self.lock = threading.Lock()

    def path(self, ref: str, version: int) -> Path:
        return self.rec_dir / ref / f"c{version}.json"

    def saved(self, ref: str, version: int) -> tuple[dict | None, str | None]:
        """(저장된 추천, 다시 만들 이유). 저장된 추천의 공고책자 판(recommendation.index_status.booklet_date)이 지금
        판(index_status.json)과 다르면 다시 만든다 (D #188: 유방암 행이 바뀌는 달에 옛 급여 판정이 계속 보이지 않게)."""
        p = self.path(ref, version)
        if not p.exists():
            return None, None
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        made = ((data.get("recommendation") or {}).get("index_status") or {}).get("booklet_date")
        now = current_booklet()
        if made and now and made != now:
            return None, f"추천을 만든 공고책자({made})와 지금 공고책자({now})가 달라 다시 만듭니다"
        return data, None

    def status(self, ref: str, version: int) -> dict:
        data, stale = self.saved(ref, version)
        if data is not None:
            return {"stage": "done", **data}
        job = self.jobs.get(f"{ref}/{version}")
        if not job:
            return {"stage": "none", **({"stale": stale} if stale else {})}
        return {k: v for k, v in job.items() if k != "thread"} | {"elapsed": round(time.time() - job["started"])}

    def start(self, ref: str, version: int, confirmed_state: dict, patient_state: dict, force: bool = False) -> dict:
        key = f"{ref}/{version}"
        with self.lock:
            if force:
                self.path(ref, version).unlink(missing_ok=True)
            cur = self.status(ref, version)
            if cur["stage"] in ("done", "검색", "추천 생성"):
                return cur
            job = {"stage": "검색", "started": time.time(), "model": self.model}
            self.jobs[key] = job
        job["thread"] = threading.Thread(target=self._run, args=(job, ref, version, confirmed_state, patient_state),
                                         daemon=True)
        job["thread"].start()
        return self.status(ref, version)

    def _run(self, job, ref, version, confirmed_state, patient_state):
        try:
            from llm import LLMConfig, load_config
            from src.rag import retrieve_for_recommend
            from src.rag.retrieve import out_of_scope_reason
            from src.recommend.conditions_eval import make_conditions_checker
            from src.recommend.confirmed_input import biomarker_view
            from src.recommend.llm_link import make_llm
            from src.recommend.pipeline import recommend

            # 선행 trastuzumab 뒤 수술 후 결정의 선행 급여 행은 C 검색이 찾는다 (#190·#193, 화면 2 post_neo_rows 삭제 2026-12-02)
            guideline, reimb = retrieve_for_recommend(confirmed_state)
            job.update(stage="추천 생성", chunks=len(guideline) + len(reimb))
            try:
                config = load_config("recommend")
            except KeyError:
                config = LLMConfig(provider="ollama", model=self.model, patient_data=True, num_ctx=16384,
                                   timeout=1800, max_tokens=4096)
            if self.host:   # GPU 서버는 SSH 터널로 이 PC 주소(127.0.0.1:11435)에 연다 (src/input/py_files.md)
                config = replace(config, host=self.host)
            # 검사 권고도 확정값 기준 (2026-12-09): 의사가 화면 1에서 넣은 마커 값이면 검사 권고에서 빠진다.
            # patient_state는 차트에만 있는 HER2 IHC 2+·ISH 없음과 '결과 대기' 원문에만 쓴다 (tests_needed_confirmed)
            tests = self.bm.tests_needed_confirmed(biomarker_view(confirmed_state), patient_state)
            with open(INDEX_STATUS, encoding="utf-8") as f:
                index = json.load(f)
            # B 추천·급여 판정은 확정값만 읽는다 (2026-12-07)
            rec, log, errors = recommend(confirmed_state, tests, guideline, reimb, make_llm(config=config), index["index_status"],
                                         config.model, conditions_checker=make_conditions_checker(confirmed_state))
            # C가 범위 밖이라 빈 목록을 준 경우 B의 "지침 검색 결과 없음" 대신 그 이유를 보인다 (2026-12-07: 병기 범주를
            # 조기로·치료 단계를 고식으로 바꾸면 국소 재발 고식으로 보아 검색하지 않는데, 화면엔 이유가 안 보였다)
            why = out_of_scope_reason(confirmed_state) if not guideline else None
            if why:
                rec["out_of_scope_reason"] = f"지침 검색 결과 없음 ({why})"
                log.append(f"C 검색 범위 밖: {why}")
            out = {"recommendation": rec, "ranked": ranked(rec["options"], [c["chunk_id"] for c in guideline], her2_early(confirmed_state)), "shown": SHOWN, "log": log,
                   "schema_errors": errors, "index_summary": index.get("summary"),
                   "chunks": {ch["chunk_id"]: chunk_card(ch) for ch in [*guideline, *reimb]},
                   "seconds": round(time.time() - job["started"])}
            p = self.path(ref, version)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
            job.update(stage="done")
        except Exception as e:   # 화면에 이유를 보여 주고 다시 시도할 수 있게 한다
            job.update(stage="error", error=f"{type(e).__name__}: {e}", trace=traceback.format_exc()[-1500:])


def load_confirmed(save_dir: Path, ref: str, version: int) -> dict:
    p = save_dir / ref / f"v{version}.json"
    if not p.exists():
        raise KeyError(f"확정 파일 없음: {ref} v{version}")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def current_regimens(confirmed_state: dict) -> list[dict]:
    """기준일에 투약 중인 요법 (확정값 prior_regimens 중 ongoing). '현재 치료 유지'에 쓴다 (팀 안건 A, VC-0108)."""
    regs = ((confirmed_state.get("items") or {}).get("prior_regimens") or {}).get("confirmed") or []
    return [r for r in regs if r.get("ongoing")]


def save_decision(body: dict, confirmed_state: dict, rec_status: dict, decision_dir: Path = DECISION_DIR) -> tuple[Path | None, dict, list[str]]:
    """초안 스키마 src/app/prescription_decision.json으로 검사해 저장 (새 버전, 덮어쓰지 않음)."""
    errors = []
    by = (body.get("decided_by") or "").strip()
    if not by:
        errors.append("결정자 ID를 입력하세요 (가명 ID)")
    action = body.get("action")
    rec = rec_status.get("recommendation") or {}
    options = rec.get("options") or []
    doc = {"schema_version": "0.1-draft", "patient_ref": confirmed_state["patient_ref"],
           "confirmed_state_ref": {"version": confirmed_state["version"], "confirmed_at": confirmed_state["confirmed_at"]},
           "recommendation_ref": {"generated_at": rec.get("generated_at"), "model": rec.get("model")} if rec else None,
           "decided_at": datetime.now().astimezone().isoformat(timespec="seconds"), "decided_by": by, "action": action,
           "selected_option_index": None, "selected_candidate_index": None, "selected_rank": None,
           "shown_option_count": min(SHOWN, len(options)),
           "therapy": None, "drugs": [], "setting": None, "line": None, "reimbursement": None, "reimbursement_basis": None,
           "reimbursement_reason": None,
           "citations": [], "reimbursement_citations": [], "supportive": [], "custom_unlisted_drugs": [], "defer_reason": None, "memo": (body.get("memo") or "").strip() or None}
    if action == "accept_option":
        i = body.get("selected_option_index")
        if not isinstance(i, int) or not 0 <= i < len(options):
            errors.append("추천안을 고르세요")
        else:
            o = options[i]
            shown = [r["index"] for r in rec_status.get("ranked") or ranked(options)]
            doc.update(selected_option_index=i, selected_rank=shown.index(i) + 1, therapy=o["therapy"],
                       drugs=o.get("drugs") or [], reimbursement=o.get("reimbursement"),
                       reimbursement_basis=o.get("reimbursement_basis"),
                       reimbursement_reason=o.get("reimbursement_reason"), citations=o.get("citations") or [],
                       reimbursement_citations=o.get("reimbursement_citations") or [])
            # 계열 이름 안(예: AI—palbociclib)은 B가 펼친 약 조합(candidates) 중 하나를 골라야 처방이 된다 (2026-11-17)
            cands = o.get("candidates") or []
            if cands:
                k = body.get("selected_candidate_index")
                if not isinstance(k, int) or not 0 <= k < len(cands):
                    errors.append("이 추천안은 계열 이름이라 약 조합을 하나 고르세요")
                else:
                    c = cands[k]
                    doc.update(selected_candidate_index=k, therapy=f"{o['therapy']}: {' + '.join(c['drugs'])}",
                               drugs=list(dict.fromkeys(c["drugs"])), reimbursement=c.get("reimbursement"),
                               reimbursement_basis=c.get("reimbursement_basis"),
                               reimbursement_reason=c.get("reimbursement_reason"),
                               reimbursement_citations=c.get("reimbursement_citations") or [])
    elif action == "continue_current":
        drugs = list(dict.fromkeys(d for r in current_regimens(confirmed_state) for d in r.get("drugs") or []))
        if not drugs:
            errors.append("투약 중인 치료가 없어 '현재 치료 유지'를 고를 수 없습니다")
        doc.update(therapy=" + ".join(drugs) or None, drugs=drugs)
    elif action == "custom":
        drugs = [d for d in body.get("drugs") or [] if d]
        unlisted = [d for d in body.get("custom_unlisted_drugs") or [] if d]
        if not drugs and not unlisted:
            errors.append("기타 처방의 약을 하나 이상 고르세요")
        if not body.get("setting"):
            errors.append("기타 처방의 투여 단계를 고르세요")
        doc.update(therapy=" + ".join(drugs + unlisted), drugs=drugs, custom_unlisted_drugs=unlisted,
                   setting=body.get("setting"), line=body.get("line"))
    elif action == "defer":
        if body.get("defer_reason") not in DEFER_REASONS:
            errors.append("보류 이유를 고르세요")
        doc["defer_reason"] = body.get("defer_reason")
    else:
        errors.append("추천안, 현재 치료 유지, 기타, 보류 중 하나를 고르세요")
    # 함께 처방할 보조 약물 (recommendation.supportive_options 중 체크한 것). 어느 action과도 고를 수 있다
    supp = rec.get("supportive_options") or []
    for i in dict.fromkeys(body.get("supportive_option_indexes") or []):
        if not isinstance(i, int) or not 0 <= i < len(supp):
            errors.append("보조 약물을 다시 고르세요")
            break
        o = supp[i]
        doc["supportive"].append({"option_index": i, "therapy": o.get("therapy"), "drugs": o.get("drugs") or [],
                                  "reimbursement": o.get("reimbursement"), "reimbursement_reason": o.get("reimbursement_reason"),
                                  "citations": o.get("citations") or [], "reimbursement_citations": o.get("reimbursement_citations") or []})
    if action in ("accept_option", "continue_current", "custom") and not doc["setting"]:
        items = confirmed_state.get("items") or {}
        dis = (items.get("setting.disease") or {}).get("confirmed")
        doc["setting"] = "palliative" if dis == "metastatic" else (items.get("setting.phase") or {}).get("confirmed")
        # 추천안을 고르면 차수는 확정 파일(confirmed_state_ref)의 내분비·항암 차수를 따른다. 기타 처방만 line을 직접 고른다
    if not errors:
        schema = json.loads(DECISION_SCHEMA.read_text(encoding="utf-8"))
        errors = [f"{'/'.join(map(str, e.absolute_path)) or '(문서)'}: {e.message}"
                  for e in Draft202012Validator(schema).iter_errors(doc)]
    if errors:
        return None, doc, errors
    folder = decision_dir / doc["patient_ref"]
    folder.mkdir(parents=True, exist_ok=True)
    n = 1 + max([int(p.stem[1:]) for p in folder.glob("v*.json")] or [0])
    path = folder / f"v{n}.json"
    with open(path, "x", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    return path, doc, []
