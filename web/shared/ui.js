// 공용 화면 도구. 모듈 화면(panel.js)은 ctx.ui로 받아 씁니다.

/** 요소 만들기: el("div", { class: "ui-card", onclick: fn }, "글자", 자식요소) */
export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : String(value));
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

/** 상태 배지. tone: ok | warn | danger | info | neutral */
export function badge(text, tone = "neutral") {
  return el("span", { class: tone === "neutral" ? "ui-badge" : `ui-badge ui-badge-${tone}` }, text);
}

/** 객체 → 이름 · 값 표 */
export function keyValue(obj) {
  const rows = Object.entries(obj).map(([key, value]) =>
    el("tr", {}, el("th", {}, key), el("td", {}, typeof value === "object" && value !== null
      ? el("span", { class: "ui-code" }, JSON.stringify(value))
      : String(value))));
  return el("table", { class: "ui-table" }, el("tbody", {}, rows));
}

/** 서버 결과({summary, data, created_at})를 기본 모양으로 보여 줌. 모듈이 자기 모양을 만들면 안 써도 됨 */
export function renderResult(target, result) {
  target.replaceChildren(
    el("div", { class: "ui-card-head" },
      el("h3", { class: "ui-section-title" }, result.summary),
      el("span", { class: "ui-muted" }, result.created_at)),
    keyValue(result.data));
}

export function renderError(target, err) {
  target.replaceChildren(el("div", { class: "ui-alert ui-alert-danger" }, `오류: ${err.message || err}`));
}
