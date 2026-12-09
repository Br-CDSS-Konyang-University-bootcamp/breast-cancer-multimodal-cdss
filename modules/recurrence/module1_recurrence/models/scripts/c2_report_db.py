"""원격 재발 리포트 DB 하나 (sqlite): 슬라이드 특징 · 결과 · 모델 · 고정값을 파일 한 개에 모은다.

통합 화면(breast-cancer-multimodal-cdss)의 modules/recurrence/module.py가 이 DB만 읽어 리포트를 그린다.
값을 고칠 때는 DB만, 문구 · 그림을 고칠 때는 코드만 고치면 된다 (그림 · JSON 파일을 따로 만들지 않음).

표
  meta     key → JSON. params(확률 고정값 = c2_report_params.json), train_patients(학습에 쓴 TCGA 환자 12자리),
           oncotype_agreement(위험 구간별 유사 RS 일치: agree 명령으로 만듦, 화면의 "Oncotype 결과와 맞을 확률")
  models   name → joblib 바이트 (c2_report_fit 결과: 재발 점수 + 유전자 272개 모델)
  slides   slide_id → patient_id, 인코더, 타일 수, 1536차원 평균 벡터 (float32)
  results  patient_id → basis, 재발 점수, 유전자 272개 예측 z (float32)
  figures  patient_id → 그린 리포트 그림 PNG (캐시: 결과 · 고정값 · 임상 · 그림 코드가 바뀌면 key가 달라져 다시 그림)
basis
  tcga_cv     TCGA 학습 환자: 기관 단위 5-fold 교차검증 값 (자기 병원을 학습에서 뺀 모델). 전체 모델로 다시 계산하지 않는다.
  full_model  새 환자: TCGA 513명 전체로 학습한 모델로 계산. 학습 환자에게는 쓰지 않는다 (train_patients로 막음).

만들기 (로컬, team_project_final에서)
  1) 서버: python -m module1_recurrence.models.scripts.c2_report_db means \\
         --features data/sj/tcga_thumb/features --out ~/scratch_c2/tcga_means.npz        (513장 평균 벡터)
  2) 로컬: python -m module1_recurrence.models.scripts.c2_report_db init --db <DB> --models models.joblib
  3) 로컬: python -m module1_recurrence.models.scripts.c2_report_db import-tcga --db <DB> \\
         --source_map ../team_project_mini/data/virtual_hospital/local/source_map.csv --means tcga_means.npz
새 환자 (GPU 컴퓨터)
  python -m module1_recurrence.models.scripts.c2_report_db add --db <DB> --patient VH-X0001 --slide 슬라이드.svs [--fp32 --batch_size 16]
  python -m module1_recurrence.models.scripts.c2_report_db add --db <DB> --patient VH-X0001 --features 특징.h5
Oncotype 일치: python -m module1_recurrence.models.scripts.c2_report_db agree --db <DB> --pseudo_rs data/tcga/pseudo_rs.csv \
         [--charts <통합 화면>/modules/prescription/data/virtual_hospital/tcga/charts]
확인: python -m module1_recurrence.models.scripts.c2_report_db show --db <DB> [--patient VH-T0005]
"""
import argparse
import hashlib
import io
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS models (name TEXT PRIMARY KEY, blob BLOB NOT NULL, sha256 TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS slides (
  slide_id TEXT PRIMARY KEY, patient_id TEXT NOT NULL, encoder TEXT, n_tiles INTEGER, dim INTEGER,
  vector BLOB NOT NULL, created_at TEXT);
CREATE INDEX IF NOT EXISTS slides_patient ON slides(patient_id);
CREATE TABLE IF NOT EXISTS results (
  patient_id TEXT PRIMARY KEY, slide_id TEXT, basis TEXT NOT NULL, score REAL NOT NULL, gene_z BLOB NOT NULL,
  created_at TEXT);
CREATE TABLE IF NOT EXISTS figures (patient_id TEXT PRIMARY KEY, key TEXT NOT NULL, png BLOB NOT NULL, created_at TEXT);
"""
MODEL = "c2_report"
ENCODER = "h_optimus_0"
BASIS_KO = {"tcga_cv": "TCGA 기관 단위 5-fold 교차검증 (자기 병원을 학습에서 뺀 H&E 모델)",
            "full_model": "TCGA HR+/HER2- 513명 전체로 학습한 H&E 모델"}
NOTE_KO = {"tcga_cv": "TCGA 기관 단위 교차검증 값 (이 환자의 병원은 학습에서 제외)", "full_model": ""}


def _now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _vec(blob):
    return np.frombuffer(blob, dtype="<f4")


def connect(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def set_meta(con, key, value):
    con.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, json.dumps(value, ensure_ascii=False)))


def get_meta(con, key):
    row = con.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return json.loads(row[0]) if row else None


def params(con):
    p = get_meta(con, "params")
    if p is None:
        raise LookupError("DB에 params 없음 → c2_report_db init을 먼저")
    return p


def put_model(con, blob):
    con.execute("INSERT OR REPLACE INTO models VALUES (?, ?, ?, ?)", (MODEL, blob, hashlib.sha256(blob).hexdigest(), _now()))


def load_model(con):
    import joblib

    row = con.execute("SELECT blob FROM models WHERE name = ?", (MODEL,)).fetchone()
    if row is None:
        raise LookupError("DB에 모델 없음 → c2_report_db init --models를 먼저")
    return joblib.load(io.BytesIO(row[0]))


def put_slide(con, slide_id, patient_id, vector, n_tiles, encoder=ENCODER):
    v = np.asarray(vector, dtype="<f4").ravel()
    con.execute("INSERT OR REPLACE INTO slides VALUES (?, ?, ?, ?, ?, ?, ?)",
                (slide_id, patient_id, encoder, int(n_tiles), len(v), v.tobytes(), _now()))


def put_result(con, patient_id, slide_id, basis, score, gene_z):
    if basis not in BASIS_KO:
        raise ValueError(f"basis는 {list(BASIS_KO)} 중 하나")
    z = np.asarray(gene_z, dtype="<f4").ravel()
    con.execute("INSERT OR REPLACE INTO results VALUES (?, ?, ?, ?, ?, ?)",
                (patient_id, slide_id, basis, float(score), z.tobytes(), _now()))


def get_result(con, patient_id):
    row = con.execute("SELECT * FROM results WHERE patient_id = ?", (patient_id,)).fetchone()
    if row is None:
        return None
    return {"patient_id": row["patient_id"], "slide_id": row["slide_id"], "basis": row["basis"], "score": row["score"],
            "gene_z": _vec(row["gene_z"]), "created_at": row["created_at"]}


def figure_key(*parts):
    """그림 캐시 key: 그림에 들어가는 것(결과 시각 · 고정값 · 임상 · 코드 파일 내용)을 모두 묶은 해시."""
    h = hashlib.sha256()
    for part in parts:
        h.update(part if isinstance(part, bytes) else json.dumps(part, ensure_ascii=False, sort_keys=True, default=str).encode())
    return h.hexdigest()


def get_figure(con, patient_id, key):
    row = con.execute("SELECT png FROM figures WHERE patient_id = ? AND key = ?", (patient_id, key)).fetchone()
    return row[0] if row else None


def put_figure(con, patient_id, key, png):
    con.execute("INSERT OR REPLACE INTO figures VALUES (?, ?, ?, ?)", (patient_id, key, png, _now()))
    con.commit()


def get_slides(con, patient_id):
    rows = con.execute("SELECT * FROM slides WHERE patient_id = ? ORDER BY slide_id", (patient_id,)).fetchall()
    return [{"slide_id": r["slide_id"], "n_tiles": r["n_tiles"], "vector": _vec(r["vector"])} for r in rows]


def is_training(con, slide_id):
    """TCGA 학습 환자 슬라이드면 True (환자 바코드 앞 12자리로 비교)."""
    return slide_id[:12] in set(get_meta(con, "train_patients") or [])


def predict(con, patient_id):
    """결과가 없고 슬라이드 특징만 있으면 전체 모델로 계산해 results에 넣는다. 결과(dict) 또는 None."""
    res = get_result(con, patient_id)
    if res is not None:
        return res
    slides = [s for s in get_slides(con, patient_id) if not is_training(con, s["slide_id"])]
    if not slides:
        return None
    m, p = load_model(con), params(con)
    if m["genes"] != [g["gene"] for g in p["genes"]]:
        raise ValueError("모델 유전자 목록이 DB params와 다름 → c2_report_db init을 다시")
    # 슬라이드가 여러 장이면 타일 수로 가중 평균 (한 환자 = 벡터 하나)
    w = np.array([s["n_tiles"] for s in slides], dtype=float)
    x = (np.stack([s["vector"] for s in slides]) * w[:, None]).sum(0, keepdims=True) / w.sum()
    put_result(con, patient_id, "+".join(s["slide_id"] for s in slides), "full_model",
               m["score_model"].predict(x)[0], m["gene_model"].predict(x)[0])
    con.commit()
    return get_result(con, patient_id)


def add_slide(con, patient_id, slide=None, features=None, work=None, **extract_kw):
    """새 환자 슬라이드(또는 이미 뽑은 특징 .h5) → slides에 넣고 결과까지 계산. 결과 dict."""
    from module1_recurrence.models.scripts.c2_report import features_mean, slide_mean

    src = Path(slide or features)
    slide_id = src.name.split(".")[0]
    if is_training(con, slide_id):
        raise ValueError(f"{slide_id}: TCGA 학습 환자 슬라이드 → 전체 모델로 계산하면 안 됨 (교차검증 값을 씀)")
    if features:
        vec, n = features_mean(features)
    else:
        vec, n = slide_mean(slide, work or src.parent / f"{slide_id}_work", **extract_kw)
    put_slide(con, slide_id, patient_id, vec, n)
    con.execute("DELETE FROM results WHERE patient_id = ? AND basis = 'full_model'", (patient_id,))
    con.commit()
    return predict(con, patient_id)


# ── 명령줄 ──────────────────────────────────────────────────────────

def cmd_means(args):
    from module1_recurrence.models.scripts.c2_report import features_mean

    ids, vecs, ns = [], [], []
    for f in sorted(args.features.glob(args.pattern)):
        v, n = features_mean(f)
        ids.append(f.stem), vecs.append(v), ns.append(n)
    np.savez_compressed(args.out, slide_id=np.array(ids), vector=np.stack(vecs).astype("<f4"), n_tiles=np.array(ns))
    print(f"{len(ids)} slides -> {args.out}")


def cmd_init(args):
    import pandas as pd

    from module1_recurrence.data.scripts.external_fetch import DATA
    from module1_recurrence.models.scripts.c2_report_params import TCGA_CV, load

    con = connect(args.db)
    p = load(args.params) if args.params else load()
    set_meta(con, "params", p)
    s = pd.read_csv(DATA / "hsi" / p["scores_file"], dtype={"id": str})
    set_meta(con, "train_patients", sorted({i[:12] for i in s.loc[s.cohort == TCGA_CV, "id"]}))
    if args.models:
        put_model(con, Path(args.models).read_bytes())
    con.commit()
    print(f"params · train_patients {len(get_meta(con, 'train_patients'))}"
          + (f" · model {args.models}" if args.models else "") + f" -> {args.db}")


def cmd_import_tcga(args):
    import pandas as pd

    from module1_recurrence.data.scripts.external_fetch import DATA
    from module1_recurrence.models.scripts.c2_report_params import TCGA_CV

    con = connect(args.db)
    p = params(con)
    genes = [g["gene"] for g in p["genes"]]
    s = pd.read_csv(DATA / "hsi" / p["scores_file"], index_col="id", dtype={"id": str})
    s = s[s.cohort == TCGA_CV]
    gp = pd.read_csv(DATA / "hsi" / "c2_gene_pred.csv", index_col="id", dtype={"id": str})
    gp = gp.loc[gp.cohort == TCGA_CV, genes]
    src = pd.read_csv(args.source_map).set_index("vp_id").source_id
    means = np.load(args.means) if args.means else None
    by_patient = {}
    if means is not None:
        for sid, v, n in zip(means["slide_id"], means["vector"], means["n_tiles"]):
            by_patient.setdefault(str(sid)[:12], []).append((str(sid), v, int(n)))
    n_res = n_sl = 0
    for vp, tcga in src.items():
        if tcga in s.index and tcga in gp.index:
            put_result(con, vp, tcga, "tcga_cv", s.score[tcga], gp.loc[tcga].to_numpy())
            n_res += 1
        for sid, v, n in by_patient.get(str(tcga)[:12], []):
            put_slide(con, sid, vp, v, n)
            n_sl += 1
    con.commit()
    print(f"results {n_res} (tcga_cv) · slides {n_sl} -> {args.db}")


def cmd_add(args):
    con = connect(args.db)
    res = add_slide(con, args.patient, slide=args.slide, features=args.features, work=args.work, device=args.device,
                    fp32=args.fp32, batch_size=args.batch_size, workers=args.workers)
    print(json.dumps({k: res[k] for k in ("patient_id", "slide_id", "basis", "score")}, ensure_ascii=False))


def cmd_agree(args):
    """TCGA 교차검증 결과(tcga_cv)의 위험 구간 × 유사 RS 구간 → meta oncotype_agreement.
    유사 RS = TCGA RNA로 계산한 Oncotype 21개 유전자 공식 값(실제 RS 아님), 순위 상위 17% = high (RS > 25 상당).
    --charts(가상 병원 tcga/charts)가 있으면 Oncotype 검사 권고 대상 환자만 센다 (groups · 비율 모두),
    임상 위험(MINDACT) × 위험 구간으로도 센다 (by_clinical, 화면의 "임상 위험과 모델 예측이 다른 이유" 상자).
    --charts가 없으면 검사 대상을 가릴 수 없어 전체로 센다."""
    import pandas as pd

    from module1_recurrence.models.scripts.c2_report_params import probability

    con = connect(args.db)
    p = params(con)
    r = pd.DataFrame(con.execute("SELECT patient_id, slide_id, score FROM results WHERE basis = 'tcga_cv'").fetchall(),
                     columns=["patient_id", "slide_id", "score"])
    prob = probability(r.score.to_numpy(), p)
    r["group"] = np.where(prob < p["cuts"][0], "low", np.where(prob < p["cuts"][1], "intermediate", "high"))
    rs = pd.read_csv(args.pseudo_rs, index_col="patient_id").rs_group
    r["rs_high"] = r.slide_id.str[:12].map(rs).eq("high")
    r = r[r.slide_id.str[:12].isin(rs.index)]
    GROUPS = ("low", "intermediate", "high")
    by_clinical, who = None, "TCGA HR+/HER2-"
    if args.charts:
        from module1_recurrence.models.scripts.c2_report import clinical, clinical_risk
        from module1_recurrence.models.scripts.c2_report_export import chart_clinical

        rows = {}
        for pid in r.patient_id:
            if (args.charts / pid / "expected" / "confirmed_state.json").is_file():
                c = chart_clinical(args.charts / pid)
                rows[pid] = (clinical_risk(c)["level"], clinical(c)[1][2][1])
        e = r[r.patient_id.map(lambda x: x in rows and rows[x][1])].copy()
        e["clin"] = e.patient_id.map(lambda x: rows[x][0])
        by_clinical = {lv: {g: {"n": int(((e.clin == lv) & (e.group == g)).sum()),
                                "rs_high": int(e.rs_high[(e.clin == lv) & (e.group == g)].sum())} for g in GROUPS}
                       for lv in ("low", "high")}
        r, who = e, "TCGA HR+/HER2- Oncotype 검사 권고 대상"
    groups = {g: {"n": int((r.group == g).sum()), "rs_high": int(r.rs_high[r.group == g].sum())} for g in GROUPS}
    set_meta(con, "oncotype_agreement", {
        "groups": groups, "n": len(r), "rs_high_share": round(float(r.rs_high.mean()), 4), "by_clinical": by_clinical,
        "source": f"{who} {len(r)}명 (기관 단위 교차검증 H&E 값) · 유사 RS (RNA로 계산한 Oncotype 21개 유전자 공식, "
                  "상위 17% = 고위험 · RS > 25 상당, 실제 RS 아님)"})
    con.commit()
    print(json.dumps({"groups": groups, "by_clinical": by_clinical}), "->", args.db)


def cmd_show(args):
    con = connect(args.db)
    if args.patient:
        res = get_result(con, args.patient)
        print({"result": None if res is None else {k: v for k, v in res.items() if k != "gene_z"},
               "slides": [s["slide_id"] for s in get_slides(con, args.patient)]})
        return
    for t in ("meta", "models", "slides", "results", "figures"):
        print(t, con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
    print(dict(con.execute("SELECT basis, COUNT(*) FROM results GROUP BY basis").fetchall()))


def main():
    ap = argparse.ArgumentParser(description="원격 재발 리포트 DB")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("means", help="특징 폴더(.h5) → 슬라이드 평균 벡터 npz (서버)")
    a.add_argument("--features", type=Path, required=True)
    a.add_argument("--pattern", default="TCGA-*DX1.h5")
    a.add_argument("--out", type=Path, required=True)
    for name in ("init", "import-tcga", "add", "agree", "show"):
        sp = sub.add_parser(name)
        sp.add_argument("--db", type=Path, required=True)
        if name == "init":
            sp.add_argument("--params", type=Path, help="기본: module1_recurrence/models/c2_report_params.json")
            sp.add_argument("--models", type=Path, help="c2_report_fit 결과 .joblib")
        elif name == "import-tcga":
            sp.add_argument("--source_map", type=Path, required=True, help="mini local/source_map.csv (vp_id, source_id)")
            sp.add_argument("--means", type=Path, help="means 결과 npz (없으면 결과만 넣음)")
        elif name == "agree":
            sp.add_argument("--pseudo_rs", type=Path, required=True, help="data/tcga/pseudo_rs.csv (pseudo_rs.py 결과)")
            sp.add_argument("--charts", type=Path, help="가상 병원 tcga/charts (임상 위험별 일치 by_clinical)")
        elif name == "add":
            sp.add_argument("--patient", required=True)
            src = sp.add_mutually_exclusive_group(required=True)
            src.add_argument("--slide", type=Path)
            src.add_argument("--features", type=Path)
            sp.add_argument("--work", type=Path)
            sp.add_argument("--device")
            sp.add_argument("--fp32", action="store_true")
            sp.add_argument("--batch_size", type=int, default=128)
            sp.add_argument("--workers", type=int, default=8)
        else:
            sp.add_argument("--patient")
    args = ap.parse_args()
    {"means": cmd_means, "init": cmd_init, "import-tcga": cmd_import_tcga, "add": cmd_add, "agree": cmd_agree, "show": cmd_show}[args.cmd](args)


if __name__ == "__main__":
    main()
