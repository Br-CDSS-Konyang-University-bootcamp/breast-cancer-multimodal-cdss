# src/rag/stage_leaf.py
# ESMO EBC 그림 6(HER2 양성)·그림 7(TNBC)의 '수술 먼저' 갈래는 수술 뒤 병리 병기(pT/pN)로 잎이 나뉜다.
#   그림 7: pT1a pN0 → 보조 전신요법 생략 고려 (5ab655) / pT1b pN0 → ChT (8ccb0b) / >pT1b any pN → ChT, gBRCA면 olaparib (304a0f)
#   그림 6: pT1 pN0 → paclitaxel-trastuzumab (207157) / ≥pT2 pN0 → ChT-trastuzumab (f25e5f) / pN+ → ChT-HP (549ca3)
# 잎 글이 병기 말고는 거의 같아 뜻 검색으로는 가를 수 없다. 수술 먼저 TNBC 113명 중 맞는 잎(304a0f)이 검색된 환자는 4명,
# HER2 양성 pT1 pN0 14명 중 맞는 잎(207157)은 0명이었고, 병기가 다른 잎(pT2 환자에게 pT1a '생략 고려')이 들어왔다
# (B #222, TCGA ① 2026-12-10). 그래서 수술 먼저 한 보조 결정(선행요법 없음)에서 의사 확정값 stage.pt·stage.pn으로
#   1) 병기가 다른 잎은 감점한다 (searcher, PATHOLOGIC_STAGE_PENALTY)
#   2) 맞는 잎은 검색 순위와 관계없이 그림 경로 목록에 넣는다 (retrieve_for_recommend)
# 판정은 B src/recommend/stage_leaf.py(off_stage)와 같다: 잎 조건이 환자와 '확실히' 다를 때만 다르다고 본다.
# 하위 글자가 없거나(pT1) 값이 없으면 가를 수 없어(None) 그대로 둔다. 'or'가 든 조건, ypT·cT는 읽지 않는다.
# 규칙 추가 기준(rule_review_2026-11-10.md §5): ESMO 그림의 병리 조건이 근거, 수술 먼저 TNBC·HER2 양성 여러 사례(VC-0118 포함),
# 정답을 깎지 않음 (tests/rag/test_stage_leaf.py)
import re

PATH_RE = re.compile(r"\(algorithm path\):(.*?)(?:Footnotes:|$)", re.S)
T_RE = re.compile(r"(?<![A-Za-z])(>|≥|>=)?\s*pT(\d)(mi|[a-d])?")  # ypT·cT는 앞 글자 때문에 맞지 않는다
N_RE = re.compile(r"\bany pN\b|(?<![A-Za-z])pN(0|\+)")
LETTERS = ["mi", "a", "b", "c", "d"]


def _patient_t(pt):
    """확정값 stage.pt ('T1c', 'T2', 'T4b' …) → (숫자, 하위 글자). T0·Tis·not_assessed나 빈 값이면 None."""
    m = re.fullmatch(r"T(\d)(mi|[a-d])?", pt or "")
    return (int(m.group(1)), m.group(2)) if m else None


def _t_ok(op, num, letter, pt):
    """잎 조건 pT → 맞으면 True, 다르면 False, 가를 수 없으면 None."""
    if pt is None:
        return None
    pnum, plet = pt
    if op:  # '>pT1b', '≥pT2'
        if pnum != num or not letter:
            return pnum > num if op == ">" else pnum >= num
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
    """잎 조건 pN0 / pN+ / any pN → 확정값 stage.pn (positive / negative)과 맞는가. 모르면 None."""
    if token == "any pN":
        return True
    if pn not in ("positive", "negative"):
        return None
    return (pn == "negative") == (token == "pN0")


def stage_check(text: str, pt=None, pn=None):
    """그림 경로의 병리 조건과 환자 병기: 모두 맞으면 True, 하나라도 확실히 다르면 False, 병리 조건이 없거나 가를 수 없으면 None."""
    m = PATH_RE.search(text or "")
    if not m:
        return None
    patient_t, results = _patient_t(pt), []
    for seg in (s.strip() for s in m.group(1).split("→")):
        if " or " in seg or not (T_RE.search(seg) or N_RE.search(seg)):
            continue
        # '>pT1b any pN'은 형제 잎(pT1a pN0, pT1b pN0)을 뺀 나머지라, 림프절 양성이면 pT와 관계없이 이 잎이다
        if "any pN" in seg and pn == "positive":
            results.append(True)
            continue
        checks = [_t_ok(op, int(num), letter, patient_t) for op, num, letter in T_RE.findall(seg)]
        checks += [_n_ok("any pN" if x.group(0) == "any pN" else f"pN{x.group(1)}", pn) for x in N_RE.finditer(seg)]
        if False in checks:
            return False
        results.append(None if None in checks else True)
    if not results or None in results:
        return None
    return True


def matching_leaves(chunks: list[dict], subtype, pt=None, pn=None) -> list[dict]:
    """그림 경로 청크 중 환자 아형이고 병리 조건이 모두 맞는 잎 (가를 수 없으면 넣지 않는다)."""
    out = []
    for c in chunks:
        if c.get("chunk_kind") != "algorithm" or not c.get("parent_id") or c.get("superseded_by"):
            continue
        if subtype not in (c.get("subtype") or []) and "any" not in (c.get("subtype") or []):
            continue
        if stage_check(c.get("text", ""), pt, pn) is True:
            out.append(c)
    return out
