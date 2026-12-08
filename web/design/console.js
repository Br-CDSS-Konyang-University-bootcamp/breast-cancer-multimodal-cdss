/* BC-CDSS 업무 화면형 공통 동작: 탭, 카드로 이동, 자리 표시 조직 그림, 근거 창. 외부 라이브러리 없음. */
var CDSS = (function () {
  /* 같은 씨앗이면 항상 같은 그림 */
  function rnd(seed) { var s = seed; return function () { return (s = s * 16807 % 2147483647) / 2147483647; }; }

  function blob(cx, cy, R, seed, k) {
    var g = rnd(seed), n = 14, p = '', pts = [], i;
    for (i = 0; i < n; i++) { var a = i / n * Math.PI * 2, rr = R * (1 + k * (g() - .5)); pts.push([cx + Math.cos(a) * rr, cy + Math.sin(a) * rr * .82]); }
    for (i = 0; i < n; i++) {
      var A = pts[i], B = pts[(i + 1) % n], m = [(A[0] + B[0]) / 2, (A[1] + B[1]) / 2];
      p += (i ? '' : 'M' + ((pts[n - 1][0] + A[0]) / 2).toFixed(1) + ' ' + ((pts[n - 1][1] + A[1]) / 2).toFixed(1)) + 'Q' + A[0].toFixed(1) + ' ' + A[1].toFixed(1) + ' ' + m[0].toFixed(1) + ' ' + m[1].toFixed(1);
    }
    return p + 'Z';
  }

  /* 자리 표시 조직 그림 (H&E 느낌). 실제 화면에서는 모델이 만든 썸네일로 바꿈 */
  function tissue(W, H, seed, opt) {
    opt = opt || {};
    var g = rnd(seed), S = Math.min(W, H * 1.5), id = 'st' + seed;
    var lobes = opt.lobes || [[.42, .52, .30], [.66, .42, .2], [.27, .69, .14], [.72, .68, .15], [.55, .62, .18]];
    var o = '<defs><radialGradient id="' + id + '" cx="50%" cy="45%"><stop offset="0" stop-color="#f4c3d6"/><stop offset="1" stop-color="#e59ab9"/></radialGradient></defs>';
    lobes.forEach(function (l, i) { o += '<path d="' + blob(l[0] * W, l[1] * H, l[2] * S, seed + 11 + i, .35) + '" fill="url(#' + id + ')" opacity=".92"/>'; });
    lobes.forEach(function (l, i) { o += '<path d="' + blob(l[0] * W, l[1] * H, l[2] * S * .62, seed + 31 + i, .5) + '" fill="#ee9fc0" opacity=".55"/>'; });
    var d = '', N = Math.round(W * H / (opt.density || 260));
    for (var i = 0; i < N; i++) {
      var l = lobes[Math.floor(g() * lobes.length)], a = g() * 6.283, rr = Math.sqrt(g()) * l[2] * S * .78;
      d += '<circle cx="' + (l[0] * W + Math.cos(a) * rr).toFixed(1) + '" cy="' + (l[1] * H + Math.sin(a) * rr * .82).toFixed(1) + '" r="' + (.9 + g() * 1.6).toFixed(1) + '"/>';
    }
    (opt.hot || []).forEach(function (p) {
      for (var j = 0; j < 70; j++) { var a2 = g() * 6.283, r2 = Math.sqrt(g()) * p.r * S * .6; d += '<circle cx="' + (p.x * W + Math.cos(a2) * r2).toFixed(1) + '" cy="' + (p.y * H + Math.sin(a2) * r2).toFixed(1) + '" r="' + (1.4 + g() * 1.4).toFixed(1) + '"/>'; }
    });
    return o + '<g fill="#4b2f96" opacity=".62">' + d + '</g>';
  }

  /* 탭 묶음: 하나만 눌림. data-target이 있으면 그 카드로 이동해 잠깐 테두리 표시 */
  function tabs(root) {
    (root || document).querySelectorAll('.tabs').forEach(function (grp) {
      grp.addEventListener('click', function (e) {
        var b = e.target.closest('button'); if (!b) return;
        grp.querySelectorAll('button').forEach(function (x) { x.setAttribute('aria-pressed', x === b); });
        var t = b.dataset.target && document.getElementById(b.dataset.target);
        if (t) { t.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); t.classList.remove('flash'); void t.offsetWidth; t.classList.add('flash'); }
        grp.dispatchEvent(new CustomEvent('pick', { detail: b }));
      });
    });
  }

  /* 근거 ID 버튼 → 근거 창. 팀 서버 chunk_card와 같은 칸(출처 · 판 · 소단원 · 쪽 · text)을 그대로 보여 줌.
     원문은 요약하거나 고치지 않음. 화면이 CDSS.chunkSource(id)를 주면 그 청크를 씀 */
  var api = { chunkSource: function (id) { return { chunk_id: id }; } };
  function chunks() {
    var dlg = document.getElementById('chunk'); if (!dlg) return;
    var F = function (k) { return dlg.querySelector('[data-f=' + k + ']'); };
    document.addEventListener('click', function (e) {
      var b = e.target.closest('[data-chunk]'); if (!b) return;
      var id = b.dataset.chunk, ch = api.chunkSource(id) || { chunk_id: id };
      var hira = ch.doc_type ? ch.doc_type === 'reimbursement' : id.indexOf('hira') === 0;
      var none = '서버에서 채움';
      F('kind').textContent = hira ? '급여 기준' : '진료 지침';
      F('id').textContent = id;
      F('doc').textContent = [ch.source, ch.version].filter(Boolean).join(' ') || (hira ? '심평원 공고 (' + none + ')' : 'ESMO 지침 (' + none + ')');
      F('section').textContent = ch.section || none;
      F('page').textContent = ch.page_start ? ch.page_start + (ch.page_end && ch.page_end !== ch.page_start ? '–' + ch.page_end : '') + '쪽' : none;
      F('text').textContent = ch.text || '예시 화면이라 원문이 없습니다. 팀 서버에 붙이면 이 자리에 청크 파일의 text가 그대로 들어갑니다. 요약하거나 고치지 않습니다.';
      F('text').classList.toggle('empty', !ch.text);
      F('cut').textContent = ch.text && ch.text.length >= 600 ? '앞 600자까지 보여 줍니다. 전체 원문은 이 PC의 청크 파일에 있습니다.' : '';
      dlg.showModal();
    });
    dlg.querySelector('[data-close]').addEventListener('click', function () { dlg.close(); });
  }

  /* 처방 선택과 리포트 저장 (시안용: 이 브라우저의 localStorage에만 저장, 밖으로 보내지 않음).
     팀 서버에 붙일 때는 이 네 함수만 서버 저장으로 바꾸면 됨 (예: data/app/decisions/<patient_ref>/v<n>.json). */
  /* 환자 고르기: 주소의 ?patient= 가 먼저, 없으면 마지막에 고른 환자, 없으면 BC-0427.
     팀 서버에 붙일 때는 <select id="pt">의 목록을 /api/patients 로 채우면 됨. */
  var DEMO = 'BC-0427', KP = 'bc-cdss.patient';
  var PATIENT = (function () {
    var q = new URLSearchParams(location.search).get('patient');
    try { return q || localStorage.getItem(KP) || DEMO; } catch (e) { return q || DEMO; }
  })();
  function picker() {
    var sel = document.getElementById('pt'); if (!sel) return;
    if (![].some.call(sel.options, function (o) { return o.value === PATIENT; })) PATIENT = DEMO;
    sel.value = PATIENT;
    sel.addEventListener('change', function () {
      try { localStorage.setItem(KP, sel.value); } catch (e) { /* 못 저장해도 이번 화면은 바뀜 */ }
      var u = new URL(location.href); u.searchParams.delete('patient'); location.href = u.href;
    });
    var who = document.querySelector('.crumb .who');
    if (who) who.textContent = who.textContent.replace(DEMO, PATIENT);
    if (PATIENT !== DEMO) {
      var row = document.querySelector('.crumbrow'), n = document.createElement('div');
      n.className = 'demo-note';
      n.textContent = PATIENT + '의 예시 결과는 아직 없습니다. 아래 내용은 ' + DEMO + ' 예시입니다. 팀 서버에 붙이면 이 환자의 실제 결과가 들어갑니다.';
      if (row) row.after(n);
    }
  }
  var KD = 'bc-cdss.decision.' + PATIENT, KR = 'bc-cdss.reports.' + PATIENT;
  function now() { var d = new Date(), p = function (n) { return (n < 10 ? '0' : '') + n; };
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + 'T' + p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds()); }
  function read(k, dflt) { try { var v = localStorage.getItem(k); return v ? JSON.parse(v) : dflt; } catch (e) { return dflt; } }
  function write(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* 저장 못 함: 화면에는 그대로 보임 */ } return v; }
  function saveDecision(d) { d.patient_ref = PATIENT; d.by = 'DR-01'; d.saved_at = now(); return write(KD, d); }
  function loadDecision() { return read(KD, null); }
  function reports() { return read(KR, []); }
  function saveReport(r) { r.patient_ref = PATIENT; r.by = 'DR-01'; r.saved_at = now(); var all = reports(); all.push(r); write(KR, all); return r; }

  document.addEventListener('DOMContentLoaded', function () { picker(); tabs(); chunks(); });
  api.rnd = rnd; return Object.assign(api, { blob: blob, tissue: tissue, saveDecision: saveDecision, loadDecision: loadDecision, reports: reports, saveReport: saveReport });
})();
