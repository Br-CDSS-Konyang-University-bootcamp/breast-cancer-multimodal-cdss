// 서버 API 호출 (server/app.py). 모듈 화면은 ctx.run() · ctx.results()로 쓰므로 보통 직접 부를 일이 없습니다.

async function request(method, url, body) {
  const res = await fetch(url, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

const q = (id) => encodeURIComponent(id);

// 파일 올리기 (큰 파일 · 진행률). onProgress(0–1). 결과 {path, size}
function upload(patientId, file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/api/upload?patient=${q(patientId)}&name=${encodeURIComponent(file.name)}`);
    xhr.upload.onprogress = (e) => { if (e.lengthComputable && onProgress) onProgress(e.loaded / e.total); };
    xhr.onload = () => {
      let data = {};
      try { data = JSON.parse(xhr.responseText); } catch { /* 빈 응답 */ }
      xhr.status < 300 ? resolve(data) : reject(new Error(data.error || `HTTP ${xhr.status}`));
    };
    xhr.onerror = () => reject(new Error("업로드 실패 (연결 끊김)"));
    xhr.send(file);
  });
}

export const api = {
  upload,
  patients: () => request("GET", "/api/patients"),
  modules: (patientId) => request("GET", `/api/modules?patient=${q(patientId)}`),
  results: (patientId) => request("GET", `/api/results?patient=${q(patientId)}`),
  // inputs: 화면이 주는 추가 입력 (예: { slide: "경로" }). 없으면 예전 그대로
  run: (moduleId, patientId, inputs) =>
    request("POST", `/api/modules/${q(moduleId)}/run`, inputs ? { patient_id: patientId, inputs } : { patient_id: patientId }),
};
