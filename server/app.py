"""통합 화면 서버. 프로젝트 폴더에서:

    python -m server.app              # http://127.0.0.1:8000
    python -m server.app --port 8010

web/ 파일을 그대로 보여 주고, /api/ 아래로 환자 · 모듈 · 결과를 JSON으로 준다.
    GET  /api/patients                    환자 명단
    GET  /api/modules?patient=<id>        사이드바 목록 (실행 못 하면 disabled_reason)
    GET  /api/results?patient=<id>        그 환자로 실행한 모듈 결과
    POST /api/modules/<모듈>/run          {"patient_id": "<id>", "inputs": {...}?} → 실행 결과 (runs/에 저장)
                                          inputs는 화면이 주는 추가 입력 (예: 새 슬라이드 경로). 받는 모듈만 씀
    POST /api/upload?patient=<id>&name=<파일 이름>   본문 = 파일 바이트 그대로 → runs/<환자>/uploads/에 저장, {"path"}
                                          (예: 화면에서 고르거나 끌어 놓은 H&E 슬라이드. 저장 경로를 inputs로 다시 넘김)
"""
from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import ModuleType
from urllib.parse import parse_qs, unquote, urlparse

from server import patients, registry

WEB_DIR = registry.ROOT / "web"
# 윈도우는 레지스트리 설정에 따라 .js를 text/plain으로 줄 수 있어 직접 정한다 (ES 모듈은 JS 형식이어야 열림)
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".ico": "image/x-icon",
}


class NotFound(Exception):
    pass


def make_handler(modules: dict[str, ModuleType]) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlparse(self.path)
            if url.path.startswith("/api/"):
                self._api("GET", url)
            else:
                self._static(url.path)

        def do_POST(self):
            url = urlparse(self.path)
            if url.path.startswith("/api/"):
                self._api("POST", url)
            else:
                self._json(404, {"error": "없는 주소"})

        def _api(self, method, url):
            parts = url.path.strip("/").split("/")
            query = parse_qs(url.query)
            try:
                if method == "GET" and parts == ["api", "patients"]:
                    return self._json(200, patients.list_patients())
                if method == "GET" and parts == ["api", "modules"]:
                    return self._json(200, registry.listing(modules, self._patient(query.get("patient", [""])[0])))
                if method == "GET" and parts == ["api", "results"]:
                    return self._json(200, registry.results(self._patient(query.get("patient", [""])[0])["id"]))
                if method == "POST" and parts == ["api", "upload"]:
                    patient = self._patient(query.get("patient", [""])[0])
                    size = int(self.headers.get("Content-Length") or 0)
                    path = registry.save_upload(patient["id"], query.get("name", [""])[0], self.rfile, size)
                    return self._json(200, {"path": str(path), "size": size})
                if method == "POST" and len(parts) == 4 and parts[1] == "modules" and parts[3] == "run" and parts[2] in modules:
                    body = self._body()
                    patient = self._patient(str(body.get("patient_id", "")))
                    return self._json(200, registry.run(modules, parts[2], patient, body.get("inputs")))
                raise NotFound("없는 주소")
            except NotFound as e:
                self._json(404, {"error": str(e)})
            except ValueError as e:      # 잘못된 업로드 이름 · 크기 등
                self._json(400, {"error": str(e)})
            except registry.NotRunnable as e:
                self._json(409, {"error": str(e)})
            except Exception as e:  # 모듈 오류가 서버를 멈추지 않게 화면으로 돌려준다
                self._json(500, {"error": f"{type(e).__name__}: {e}"})

        def _patient(self, patient_id: str) -> dict:
            patient = patients.get(patient_id)
            if patient is None:
                raise NotFound(f"환자 없음: {patient_id}")
            return patient

        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(length) or b"{}")

        def _static(self, path: str):
            rel = "index.html" if path == "/" else unquote(path).lstrip("/")
            target = (WEB_DIR / rel).resolve()
            if not target.is_relative_to(WEB_DIR.resolve()) or not target.is_file():
                return self._json(404, {"error": "없는 파일"})
            self._send(200, TYPES.get(target.suffix, "application/octet-stream"), target.read_bytes())

        def _json(self, status: int, obj):
            self._send(status, TYPES[".json"], json.dumps(obj, ensure_ascii=False).encode("utf-8"))

        def _send(self, status: int, content_type: str, body: bytes):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")  # 화면 파일을 고치면 새로고침만으로 보이게
            self.end_headers()
            self.wfile.write(body)

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="유방암 치료 멀티모달 CDSS 통합 화면")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), make_handler(registry.load_all()))
    print(f"http://{args.host}:{args.port} (멈추려면 Ctrl+C)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
