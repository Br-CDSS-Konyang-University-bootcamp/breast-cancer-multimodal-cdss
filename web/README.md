# web/ — 화면 작업공간 (HTML · CSS · JavaScript)

화면은 빌드 도구 없이 HTML · CSS · JS 파일 그대로 씁니다. 서버(`python -m server.app`)를 켜 두고 파일을 고친 뒤 **새로고침**하면 바로 보입니다.

```
web/
├─ index.html              화면 껍데기 (위 막대 · 사이드바 · 경로 줄 · 작업 영역, 시안 뼈대)  ← 공용
├─ shared/                 ← 공용: 고치기 전에 팀과 합의
│  ├─ tokens.css           디자인 값: 색 · 글꼴 · 글자 크기 · 간격 · 모서리
│  ├─ base.css             껍데기 배치(shell-) + 공용 부품(ui-): 카드 · 버튼 · 배지 · 표 · 알림
│  ├─ ui.js                공용 도구: el() · badge() · keyValue() · renderResult() · renderError()
│  ├─ api.js               서버 호출
│  └─ shell.js             환자 고르기 · 단계 묶음 · 사이드바 상태 표시 · 모듈 화면 열기
├─ modules/<id>/           ← 모듈 담당자가 자유롭게 편집
│  ├─ panel.html           배치 (조각 HTML)
│  ├─ panel.css            이 화면만의 스타일
│  └─ panel.js             이 화면만의 기능
└─ design/                 ← 화면 디자인 틀 (시안 7개 · 모양 입히는 도구). 설명서 design/README.md
```

화면 모양의 기준은 `design/` 시안이에요 (`http://127.0.0.1:8000/design/index.html`). 각 모듈 `panel.css` 맨 앞의
"시안 껍데기" 블록은 `design/tools/build_panels.py`가 넣으니 직접 고치지 말고, 구성(카드 배치 · 강조할 값)만 담당자가 맞춥니다.

| 폴더 | 담당 |
|---|---|
| `modules/lymph_node/` | A |
| `modules/recurrence/` | C |
| `modules/similar_cases/` | D |
| `modules/prescription/` | 공동 (mini) |
| `modules/report/` | D |

## 공용으로 통일하는 것 (`shared/`)

- **색 · 글꼴 · 간격은 `tokens.css` 값만 씁니다.** 모듈 CSS에 `#3b3f99` 같은 색을 직접 쓰지 말고 `var(--accent-predict)`처럼 씁니다.
  필요한 값이 없으면 팀에 말하고 `tokens.css`에 추가합니다.
- **카드 · 버튼 · 배지 · 표 · 알림은 `ui-` 부품을 씁니다.** 그래야 모든 화면이 같아 보입니다.

  | 부품 | 클래스 |
  |---|---|
  | 카드 | `ui-card` (제목줄 `ui-card-head`, 제목 `ui-card-title`, 소제목 `ui-section-title`) |
  | 버튼 | `ui-btn`, 주 버튼 `ui-btn ui-btn-primary` |
  | 배지 | `ui-badge` + `ui-badge-ok` / `-warn` / `-danger` / `-info` |
  | 알림 | `ui-alert` + `ui-alert-warn` / `-danger` |
  | 표 | `ui-table` |
  | 배치 | `ui-stack`(세로), `ui-row`(가로), `ui-grid`(카드 격자), `ui-muted`(흐린 글자) |

- `shared/`와 `index.html`을 바꾸면 모든 화면이 바뀌므로 PR에 다른 담당자를 리뷰어로 넣습니다.

## 모듈마다 독립인 것 (`modules/<id>/`)

자기 폴더 안의 배치 · 스타일 · 기능은 마음대로 바꿔도 됩니다. 다른 모듈에 영향을 주지 않도록 아래 세 가지만 지킵니다.

1. **`panel.html`은 조각 HTML입니다.** `<html>` · `<head>` · `<body>` · `<script>` · `<link>` · `<style>`을 넣지 않습니다.
   스크립트는 `panel.js`, 스타일은 `panel.css`에 둡니다.
2. **`panel.css`는 파일 전체를 `[data-module="<id>"] { ... }` 하나로 감쌉니다** (CSS 중첩). 껍데기가 모듈 화면을
   `data-module="<id>"` 상자 안에 그리기 때문에, 이렇게 감싸면 스타일이 다른 화면으로 새지 않습니다.
   ```css
   [data-module="recurrence"] {
     & .risk-gauge { height: 12px; background: var(--surface-muted); }
     & .risk-gauge.high { background: var(--danger-bg); }
   }
   ```
3. **`panel.js`는 `mount(root, ctx)`를 내보냅니다.** 화면 요소는 `document`가 아니라 `root` 안에서 찾습니다
   (`root.querySelector(...)`). 타이머 · 전역 이벤트를 걸었다면 정리 함수를 돌려줍니다 (다른 모듈로 옮길 때 불림).
   ```js
   export function mount(root, ctx) {
     // ctx.patient   환자 정보 (id, age, histology, subtype, stage, ...)
     // ctx.module    사이드바 정보 (id, title, kind, stage, owner)
     // ctx.ui        공용 도구 (shared/ui.js)
     // ctx.run()     서버에서 이 모듈 실행 → {module, patient_id, created_at, summary, data}
     //               ctx.run({...})처럼 추가 입력을 주면 module.py의 run(patient, results, inputs)로 감
     // ctx.results() 이 환자로 실행한 모든 모듈 결과 {모듈 id: 결과}
     // ctx.upload(file, onProgress)  파일을 서버(runs/<환자>/uploads/)에 올림 → {path, size}
     const timer = setInterval(() => {}, 1000);
     return () => clearInterval(timer);   // 정리 함수 (없으면 안 돌려줘도 됨)
   }
   ```

이미지 · 아이콘 같은 모듈 전용 파일도 자기 폴더에 두고 `modules/<id>/...` 경로로 씁니다.
외부 CDN은 쓰지 않습니다 (병원망에서 막힐 수 있음). 라이브러리가 필요하면 파일을 자기 폴더에 넣습니다.

`python -m pytest`의 `tests/test_web.py`가 위 세 가지를 확인합니다.
