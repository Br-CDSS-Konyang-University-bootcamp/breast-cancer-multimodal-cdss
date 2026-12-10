"""모듈 1 · 원격 재발 위험 예측 (담당 C).

수술 H&E → H&E로 읽히는 재발 유전자(272개) → 10년 원격 재발 확률 (저 < 5% / 중 5–10% / 고 ≥ 10%) + 유전자 type 설명.
Oncotype 검사 전 선별용 연구 추정치다 (Oncotype 결과가 아니며 항암 이득은 판단하지 않는다).
코드는 이 폴더의 module1_recurrence/ (모듈 1 리포지토리 그대로, git subtree).

모든 값은 DB 파일 하나(recurrence.db, sqlite)에서 읽는다. 결과 그림 · JSON 파일은 따로 두지 않는다
(그림은 처음 열 때 그려 같은 DB에 캐시로 넣어 둔다).
  - DB 위치: 환경 변수 RECUR_DB, 없으면 modules/recurrence/local/recurrence.db (git 제외, 화면이 그림 캐시 · 새 환자를 여기에 씀).
    local/에 DB가 없으면 git에 들어 있는 시작용 DB(modules/recurrence/db/recurrence.db)를 복사해 쓴다 → 받자마자 동작.
    시작용 DB가 새로 올라오면 local/recurrence.db를 지우면 다시 복사된다 (그 컴퓨터에서 넣은 새 환자도 같이 지워짐).
  - DB 안: 슬라이드 특징(1536차원 평균) · 결과(재발 점수 · 유전자 272개) · 모델 · 확률 고정값
    (만들기 · 표 설명: module1_recurrence/models/scripts/c2_report_db.py)
  - 기존 환자 (TCGA 학습 환자): 기관 단위 교차검증 값 (자기 병원을 학습에서 뺀 모델). 전체 모델로 다시 계산하지 않는다.
  - 새 환자: 화면에서 H&E 슬라이드를 올리거나 경로를 주면 특징을 뽑아 DB에 넣고 전체 모델로 계산한다
    (GPU 약 5분, GPU 없이 CPU로는 약 1~7시간). 한 번 넣으면 다음부터는 DB에서 바로 읽는다.
    분석 프로그램(h5py · openslide · timm · torch)과 H-optimus-0 가중치가 없는 컴퓨터에서는 이 단계만 안 된다.
그림은 data 안에 data URI로 넣는다 → 서버가 runs/(git 제외)에 저장한다.
"""
from __future__ import annotations

import base64
import io
import os
import re
import shutil
import sys
import threading
from functools import cache
from pathlib import Path

MODULE = {"id": "recurrence", "title": "원격 재발 위험 예측", "kind": "predict", "stage": "S5", "owner": "C"}

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEFAULT_DB = HERE / "local" / "recurrence.db"
SEED_DB = HERE / "db" / "recurrence.db"   # git에 올린 시작용 DB (c2_report_db seed: 결과 · 모델 · 고정값만, 대응표 없음)
CHARTS = ROOT / "modules" / "prescription" / "data" / "virtual_hospital" / "tcga" / "charts"
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]+$")
SLIDE_TYPES = (".svs", ".mrxs", ".ndpi", ".scn", ".tif", ".tiff", ".vms", ".bif")
_DRAW = threading.Lock()   # matplotlib는 스레드 여러 개에서 동시에 그리면 안 됨 (서버는 요청마다 스레드)


def db_path() -> Path:
    if os.environ.get("RECUR_DB"):
        return Path(os.environ["RECUR_DB"])
    if not DEFAULT_DB.is_file() and SEED_DB.is_file():
        DEFAULT_DB.parent.mkdir(parents=True, exist_ok=True)
        tmp = DEFAULT_DB.with_name(f"{DEFAULT_DB.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        shutil.copyfile(SEED_DB, tmp)
        os.replace(tmp, DEFAULT_DB)   # 요청 여러 개가 동시에 와도 반쯤 복사된 파일을 열지 않게
    return DEFAULT_DB


def _code():
    """module1_recurrence 코드 (기본: 이 폴더의 subtree, 개발 중에는 RECUR_CODE_DIR로 모듈 1 리포지토리를 가리킬 수 있음)."""
    code = str(Path(os.environ.get("RECUR_CODE_DIR") or HERE))
    if code not in sys.path:
        sys.path.insert(0, code)
    from module1_recurrence.models.scripts import c2_report, c2_report_db, c2_report_figure
    return c2_report, c2_report_db, c2_report_figure


def check(patient: dict) -> str | None:
    # 학습 · 평가가 선행항암을 받지 않은 HR+/HER2− 조기 유방암 수술 조직 기준
    if patient.get("neoadjuvant"):
        return "선행항암 · 비활성"
    if patient.get("stage") == "전이":
        return "재발 · 전이 장면 · 비활성"
    if str(patient.get("subtype") or "—").replace("−", "-") not in ("—", "HR+/HER2-"):
        return "HR+/HER2− 환자만"
    return None


# CPU 시간: GPU 서버 CPU 8스레드에서 H-optimus-0 타일 1장 1.6초 × TCGA 슬라이드 타일 수(중앙값 8,505 · 10% 2,017 · 90% 16,472)
CPU_ETA = "약 1~7시간, 보통 4시간 · 슬라이드 크기에 따라"
GPU_ETA = "GPU 약 5분"


@cache
def extract_ready() -> dict:
    """이 컴퓨터에서 새 슬라이드 특징을 뽑을 수 있는지. {ok, device, note}: ok면 note = 예상 시간, 아니면 note = 이유."""
    missing = []
    for name in ("h5py", "openslide", "timm", "torch", "huggingface_hub"):
        try:
            __import__(name)
        except ImportError:
            missing.append(name)
    if missing:
        return {"ok": False, "device": None,
                "note": f"분석 프로그램이 설치되지 않음 ({', '.join(missing)}) · 설치하거나 GPU 서버에서 앱을 켜서 분석"}
    from huggingface_hub import try_to_load_from_cache
    if not isinstance(try_to_load_from_cache("bioptimus/H-optimus-0", "config.json"), str):
        return {"ok": False, "device": None, "note": "H-optimus-0 가중치 없음 (Hugging Face 이용 동의 후 hf auth login, 한 번 받으면 됨)"}
    import torch
    if torch.cuda.is_available():
        return {"ok": True, "device": "cuda", "note": GPU_ETA}
    return {"ok": True, "device": "cpu", "note": f"GPU가 없어 소요시간이 김 ({CPU_ETA})"}


def _key(patient: dict) -> str | None:
    for key in (patient.get("chart_ref"), patient.get("id")):
        if key and SAFE_ID.match(str(key)):
            return str(key)
    return None


def _clinical(key: str) -> dict:
    """가상 병원 차트 → 리포트 임상 칸 (차트가 없으면 환자 번호만)."""
    folder = CHARTS / key
    if (folder / "expected" / "confirmed_state.json").is_file():
        from module1_recurrence.models.scripts.c2_report_export import chart_clinical
        return chart_clinical(folder)
    return {"id": key}


def _slide(inputs: dict) -> Path:
    slide = Path(str(inputs.get("slide") or "").strip().strip('"')).expanduser()
    if slide.suffix.lower() not in SLIDE_TYPES:
        raise ValueError(f"슬라이드 형식이 아님 ({', '.join(SLIDE_TYPES)}): {slide}")
    if not slide.is_file():
        raise ValueError(f"슬라이드 파일 없음 (서버 컴퓨터 기준 경로): {slide}")
    return slide


def _status(kind: str, **extra) -> dict:
    label = {"existing": "기존 환자 · TCGA 학습 코호트 (교차검증 값)",
             "new": "새 환자 · H&E 분석 결과가 DB에 있음",
             "need_slide": "새 환자 · H&E 분석 전 (DB에 특징 · 결과 없음)"}[kind]
    return {"kind": kind, "label": label, **extra}


def run(patient: dict, results: dict, inputs: dict | None = None) -> dict:
    key = _key(patient)
    if not db_path().is_file():
        return {"summary": "DB 없음",
                "data": {"status": "no_db",
                         "reason": f"DB 파일 없음 ({db_path()}). recurrence.db를 이 위치에 복사하세요 "
                                   "(만들기: module1_recurrence/models/scripts/c2_report_db.py)"}}
    c2_report, db, figure = _code()
    con = db.connect(db_path())
    try:
        if inputs and inputs.get("slide"):
            slide = _slide(inputs)
            ready = extract_ready()
            if not ready["ok"]:
                raise RuntimeError(f"이 컴퓨터에서는 특징을 뽑을 수 없음: {ready['note']}")
            gpu = ready["device"] == "cuda"   # CPU는 작은 묶음으로 (큰 묶음은 메모리만 많이 쓰고 빠르지 않음)
            db.add_slide(con, key, slide=slide, work=HERE / "local" / "work" / slide.name.split(".")[0], device=ready["device"],
                         fp32=os.environ.get("RECUR_FP32") == "1" or not gpu,
                         batch_size=int(os.environ.get("RECUR_BATCH_SIZE") or (128 if gpu else 8)), workers=4)
            # 화면에서 올린 슬라이드(runs/<환자>/uploads/)는 특징을 DB에 넣었으면 지움 (수 GB, 원본은 올린 사람 컴퓨터에 있음)
            if inputs.get("uploaded") and slide.parent.name == "uploads":
                slide.unlink(missing_ok=True)
        res = db.predict(con, key)
        if res is None:
            ready = extract_ready()
            return {"summary": "새 환자 · H&E 분석 필요",
                    "data": {"status": "need_slide", "patient_status": _status("need_slide"),
                             "extract_ready": ready["ok"], "extract_device": ready["device"], "extract_note": ready["note"],
                             "slide_types": list(SLIDE_TYPES),
                             "reason": "DB에 이 환자의 H&E 특징 · 결과가 없습니다. 수술 H&E 슬라이드를 넣어 분석하세요."}}
        p = db.params(con)
        basis = res["basis"]
        c = _clinical(key)
        rec, fig = c2_report.summarize(res["score"], res["gene_z"], c, db.NOTE_KO[basis], db.BASIS_KO[basis], p,
                                       db.get_meta(con, "oncotype_agreement"))
        # 그림은 처음 열 때만 그리고(수 초) DB에 넣어 둔다. 결과 · 고정값 · 임상 · 그림 코드가 바뀌면 다시 그림
        fkey = db.figure_key(res["created_at"], p, c, Path(c2_report.__file__).read_bytes(), Path(figure.__file__).read_bytes())
        png = db.get_figure(con, key, fkey)
        if png is None:
            buf = io.BytesIO()
            with _DRAW:
                figure.draw(fig, buf)
            png = buf.getvalue()
            db.put_figure(con, key, fkey, png)
    finally:
        con.close()

    kind = "existing" if basis == "tcga_cv" else "new"
    rec["patient_status"] = _status(kind, slide_id=res["slide_id"], saved_at=res["created_at"])
    warnings = []
    failed = [c["label"] for c in rec["conditions"] if not c["ok"]]
    if failed:
        warnings.append("실행 조건을 모두 만족하지 않는 환자입니다: " + ", ".join(failed))
    summary = f"{rec['group_label']} · 10년 원격 재발 확률 {rec['prob_10y_distant']:.1%}"
    return {"summary": summary,
            "data": {"status": "ok", "result": rec, "warnings": warnings,
                     "image": "data:image/png;base64," + base64.b64encode(png).decode("ascii")}}
