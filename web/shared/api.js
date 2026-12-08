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

export const api = {
  patients: () => request("GET", "/api/patients"),
  modules: (patientId) => request("GET", `/api/modules?patient=${q(patientId)}`),
  results: (patientId) => request("GET", `/api/results?patient=${q(patientId)}`),
  run: (moduleId, patientId) => request("POST", `/api/modules/${q(moduleId)}/run`, { patient_id: patientId }),
};
