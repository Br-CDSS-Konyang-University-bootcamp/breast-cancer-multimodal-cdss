"""ESMO 그림 경로 잎의 수술 후 병리 조건(pT/pN)이 환자와 다르면 질문지에 넣지 않는다 (2026-12-10, TCGA 수술 먼저 TNBC).

ESMO EBC 그림 7(TNBC)·그림 6(HER2+)의 수술 먼저 갈래는 수술 뒤 병리 병기로 잎이 나뉜다 (예: pT1a pN0 → 보조 전신요법
생략 고려, pT1b pN0 → ChT, >pT1b any pN → ChT). 잎 문장이 병기 말고는 거의 같아 검색에 병기가 다른 잎이 함께 오고,
LLM이 pT2 환자에게 pT1a 잎을 근거로 인용했다 (TCGA 113명 중 66명). 수술 먼저 한 보조요법 결정(phase adjuvant, 선행요법
없음)에서 잎의 pT/pN 조건이 환자 pTNM과 확실히 다를 때만 뺀다. 환자 값이 없거나 하위 글자가 없어 가를 수 없으면 남긴다.

그림 7(TNBC)에만 쓴다. 그림 6(HER2+)에도 써 보니 pT1 pN0 환자는 맞는 잎(207157)이 검색되지 않아 그림 6 잎이 모두 빠지고,
LLM 1순위가 내분비요법 등으로 바뀌어 개발 반 E-H1이 11/13에서 5/13으로 나빠졌다 (2026-12-10 실제 실행). 그림 6은 C 검색이
병기에 맞는 잎을 가져오게 된 뒤에 다시 본다.
"""
from __future__ import annotations

import re

PATH_RE = re.compile(r"\(algorithm path\):(.*?)(?:Footnotes:|$)", re.S)
T_RE = re.compile(r"(?<![A-Za-z])(>|≥|>=)?\s*pT(\d)(mi|[a-d])?")   # ypT·cT는 앞 글자 때문에 맞지 않는다
N_RE = re.compile(r"\bany pN\b|(?<![A-Za-z])pN(0|\+)")
LETTERS = ["mi", "a", "b", "c", "d"]
FIGURES = ("-fig7-",)   # 그림 7(조기 TNBC)만. 그림 6은 위 설명


def _patient_t(t):
    m = re.fullmatch(r"T(\d)(mi|[a-d])?\d?", t or "")
    return (int(m.group(1)), m.group(2)) if m else None


def _t_ok(op, num, letter, pt):
    """잎 조건 pT → 환자 pT가 맞으면 True, 다르면 False, 가를 수 없으면 None."""
    if pt is None:
        return None
    pnum, plet = pt
    if op in (">", "≥", ">="):
        if pnum != num or not letter:
            return pnum > num if op == ">" and not letter else (pnum >= num if not letter else pnum > num)
        if plet is None:
            return None
        k, pk = LETTERS.index(letter), LETTERS.index(plet)
        return pk > k if op == ">" else pk >= k
    if pnum != num:
        return False
    if not letter:
        return True
    return None if plet is None else plet == letter


def _n_ok(token, pn):
    if token == "any pN":
        return True
    if pn not in ("N0", "N1", "N2", "N3"):
        return None
    return (pn == "N0") == (token == "pN0")


def off_stage(chunk: dict, pt: str | None, pn: str | None) -> str | None:
    """그림 경로 잎의 병리 조건이 환자와 확실히 다르면 그 조건 글을, 아니면 None."""
    m = PATH_RE.search(chunk.get("text") or "")
    if not m:
        return None
    patient_t = _patient_t(pt)
    for seg in (s.strip() for s in m.group(1).split("→")):
        if " or " in seg or not (T_RE.search(seg) or N_RE.search(seg)):
            continue
        # '>pT1b any pN'은 그림에서 형제 잎(pT1a pN0, pT1b pN0)을 뺀 나머지라, 림프절 양성이면 pT와 관계없이 이 잎이다
        if "any pN" in seg and pn in ("N1", "N2", "N3"):
            continue
        checks = [_t_ok(op, int(num), letter, patient_t) for op, num, letter in T_RE.findall(seg)]
        checks += [_n_ok(x.group(0) if x.group(0) == "any pN" else f"pN{x.group(1)}", pn) for x in N_RE.finditer(seg)]
        if False in checks:
            return seg
    return None


def drop_off_stage_leaves(chunks: list[dict], patient_state: dict, phase: str | None, neo_drugs) -> tuple[list[dict], list[str]]:
    """수술 먼저 한 보조요법 결정에서 병리 조건이 다른 그림 경로 잎을 뺀다. (남긴 청크, 로그)."""
    if phase != "adjuvant" or neo_drugs:
        return chunks, []
    ptnm = ((patient_state or {}).get("fields") or {}).get("stage", {}).get("ptnm") or {}
    value = ptnm.get("value") if ptnm.get("status") == "present" else None
    if not value:
        return chunks, []
    kept, log = [], []
    for c in chunks:
        why = off_stage(c, value.get("t"), value.get("n")) if any(f in c.get("chunk_id", "") for f in FIGURES) else None
        if why:
            log.append(f"그림 경로 청크 뺌 {c['chunk_id']}: 잎 조건 '{why}'이 환자 p{value.get('t')} p{value.get('n')}와 다름")
        else:
            kept.append(c)
    return kept, log
