"""4-B screen: similar past patients for the patient confirmed on the team's screen 1.

Usage (laptop or server, standard library + numpy/pandas only, local only):
    python app/screen4b.py [--db db/hoptimus_v7] [--team <team repo folder>] [--port 8502]
then open http://127.0.0.1:8502

Input, as on the team screens:
  - a confirmed_state file (screen 1 saves data/input/confirmed/<ref>/v<n>.json; virtual-chart gold
    files are in tests/fixtures/virtual_charts/<case>/expected/confirmed_state.json)
  - optionally the patient's slide .h5 (team module 1 format) and other .h5 of the same hospital
  - or a TCGA patient in the DB as a stand-in (its own hospital is excluded)
Each result is saved as out/<patient_ref>/<time>.json (schemas/similar_patients.schema.json).
The team code is not imported or changed; only the confirmed_state JSON format is read.
"""
import argparse
import json
import sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from retrieval.api import (embed_h5_info, find_similar, load, query_from_confirmed, query_from_db,  # noqa: E402
                           query_vector, render_card, site_vectors)

PAGE = Path(__file__).with_name("screen4b.html")
OUT = HERE / "out"


def confirmed_files(team: Path | None) -> list[dict]:
    found = [(p, "4-B 예시") for p in sorted((HERE / "examples").glob("*.json"))]
    if team and team.exists():
        found += [(p, "화면 1 저장") for p in sorted((team / "data" / "input" / "confirmed").glob("*/v*.json"))]
        found += [(p, "가상 차트 정답") for p in
                  sorted((team / "tests" / "fixtures" / "virtual_charts").glob("*/expected/confirmed_state.json"))]
    out = []
    for p, kind in found:
        try:
            cs = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        q = query_from_confirmed(cs)
        out.append({"path": str(p), "kind": kind, "patient_ref": cs.get("patient_ref"),
                    "version": cs.get("version"), "subtype": q["subtype"], "pt_group": q["pt_group"],
                    "pn_group": q["pn_group"], "decision_context": cs.get("decision_context")})
    return out


def existing(path: str, suffix: str) -> Path:
    p = Path(path.strip().strip('"'))
    if p.suffix.lower() != suffix or not p.is_file():
        raise ValueError(f"{suffix} 파일이 없습니다: {path}")
    return p


def run_search(db, req: dict) -> dict:
    k = max(1, min(int(req.get("k") or 10), 20))
    emb = req.get("embedding") or None
    if req.get("mode") == "pid":
        pid = (req.get("pid") or "").strip()
        if pid not in set(db.pts.pid):
            raise ValueError(f"DB에 없는 환자입니다: {pid}")
        q, vec, tss = query_from_db(db, pid, emb)
        if not req.get("use_slide", True):
            vec = None
        res = find_similar(db, q, vec, k, emb, exclude_pids=[pid], exclude_tss=[tss])
    else:
        cs = json.loads(existing(req.get("confirmed") or "", ".json").read_text(encoding="utf-8"))
        q = query_from_confirmed(cs)
        if not q["subtype"]:
            raise ValueError("확정 파일에 아형(subtype)이 없습니다")
        vec = None
        if (req.get("h5") or "").strip():
            purity = float(req["purity"]) if req.get("purity") not in (None, "") else None
            info = embed_h5_info(existing(req["h5"], ".h5"), purity)
            q["slide_tiles"] = info["tiles"]
            site = site_vectors([existing(s, ".h5") for s in req.get("site_h5", []) if s.strip()], purity, info["tiles"])
            vec = query_vector(db, info["vector"], emb, site)
        res = find_similar(db, q, vec, k, emb)
    ref = res["query"].get("patient_ref") or "unknown"
    out = OUT / "".join(ch for ch in ref if ch.isalnum() or ch in "-_")
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{datetime.now():%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"result": res, "card": render_card(res), "saved": str(path)}


def make_handler(db, team):
    class H(BaseHTTPRequestHandler):
        def _send(self, code, body, ctype="application/json; charset=utf-8"):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/api/info":
                self._send(200, {"db": db.path.name, "patients": len(db.pts),
                                 "embeddings": [e for e in ("vec_center5", "vec_matched", "vec_learned") if e in db.emb],
                                 "default_embedding": db.default_embedding(),
                                 "pids": sorted(db.pts.pid), "confirmed": confirmed_files(team)})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            if self.path != "/api/search":
                return self._send(404, {"error": "not found"})
            try:
                req = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                self._send(200, run_search(db, req))
            except (ValueError, KeyError, OSError) as e:
                self._send(400, {"error": str(e)})

        def log_message(self, *args):
            pass

    return H


def default_team() -> Path | None:
    """Team code with schemas/confirmed_state.json: modules/prescription in the integrated repo or the
    folder above, else the newest prescription_model_breast_cancer-mainN next to it, else none."""
    for team in (HERE.parent / "prescription", HERE.parent):  # integrated repo: modules/prescription (mini)
        if (team / "schemas" / "confirmed_state.json").exists():
            return team
    found = sorted(HERE.parent.glob("prescription_model_breast_cancer-main*"),
                   key=lambda p: int(p.name.rsplit("main", 1)[1]) if p.name.rsplit("main", 1)[1].isdigit() else -1)
    return found[-1] if found else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, default=HERE / "db" / "hoptimus_v7")
    ap.add_argument("--team", type=Path, default=default_team(), help="team repository (default: the folder above module4b)")
    ap.add_argument("--port", type=int, default=8502)
    a = ap.parse_args()
    db = load(a.db)
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(db, a.team))
    print(f"4-B screen: http://127.0.0.1:{a.port}  (DB {db.path.name}, {len(db.pts)} patients, team {a.team})")
    srv.serve_forever()


if __name__ == "__main__":
    main()
