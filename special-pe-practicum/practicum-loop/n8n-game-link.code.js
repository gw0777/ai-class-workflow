// n8n Code 노드 「게임 처방 (영역③→⑤ 연습)」 — Mode: Run Once for Each Item
// 놓는 자리: Competency Engine (영역①②) 바로 뒤. 출력에 practicumLoop(난도·집중 규칙·게임 링크)를 더한다.
// 자동 생성 파일: node special-pe-practicum/practicum-loop/bridge.mjs n8n-snippet > special-pe-practicum/practicum-loop/n8n-game-link.code.js
// 손으로 고치지 말 것 — 원본은 게임 index.html의 <script id="bridge">이다.
const GAME_BASE = 'index.html'; // 게임을 올린 주소로 바꾼다 (예: https://…/index.html)
const __bridge = {};
/* 실습 한 바퀴 연결 — n8n 역량진단 → 맞춤 연습(이 게임) → 네 칸 실습 일지
   브라우저와 Node(special-pe-practicum/practicum-loop/bridge.mjs)가 같은 코드를 쓴다.
   엔진 상태를 바꾸지 않는 순수 함수만 둔다. 준비도 식과 65/40 경계는 n8n Competency Engine·IF 노드와 같다. */
(function (root) {
  'use strict';

  var RULES = { K1: '맞는 지원 카드', K2: '같은 단계 반복', K3: '용구·공간 유지', K4: '자리 이동 예고', K5: '정지 신호' };
  var TYPE_CODE = { '자폐성장애': 'AUT', '지적장애': 'ID', '지체장애': 'PHY', '시각장애': 'VI', '청각장애': 'HI' };
  var TYPE_RULE = { AUT: 'K4', ID: 'K2', PHY: 'K3', VI: 'K5', HI: 'K5' };
  var GAP_RULES = { '장애유형 이해 부족': ['K1'], '안전·응급 지식 부족': ['K5'], '의사소통 전략 미흡': ['K5', 'K4'] };
  var EXP = { '없음': 1, '1-2회': 3, '여러 번': 5 };
  var BANDS = [
    { id: 'lead', min: 65, label: '주도지도', tier: 3, tierName: '공개 수업', cells: '네 칸을 혼자 한 바퀴 돈다. 다음 일지 ①에서 지난 교훈 반영 여부를 확인한다' },
    { id: 'coteach', min: 40, label: '공동지도', tier: 2, tierName: '통합 수업', cells: '①·②는 지도교사와 함께 세우고, ③·④는 직접 쓴다' },
    { id: 'assist', min: 0, label: '보조·관찰', tier: 1, tierName: '첫 수업', cells: '④ 지도 중심. 관찰 사실로 참여·이탈 패턴을 넓게 적는다' }
  ];

  function num(v) { var n = Number(v); return isFinite(n) && n > 0 ? n : 1; }
  function clampScore(v) { return Math.max(0, Math.min(100, Math.round(v))); }

  /** n8n Competency Engine과 같은 식: 5개 항목(1–5점) → round((합−5)/20×100). 이미 계산된 readinessScore가 있으면 그 값. */
  function readiness(d) {
    if (d.readinessScore !== undefined && d.readinessScore !== null && d.readinessScore !== '' && isFinite(Number(d.readinessScore))) {
      return clampScore(Number(d.readinessScore));
    }
    var items = [num(d.understanding), num(d.selfEfficacy), num(d.safety), num(d.communication), EXP[d.experience] || 1];
    var sum = items.reduce(function (a, b) { return a + b; }, 0);
    return clampScore(((sum - 5) / 20) * 100);
  }

  /** 결손 영역: n8n 출력(gaps 배열·gapsText 문자열)을 그대로 쓰고, 없으면 같은 기준(2점 이하, 경험 없음)으로 계산. */
  function gapsOf(d) {
    if (Array.isArray(d.gaps)) return d.gaps.slice();
    if (typeof d.gapsText === 'string' && d.gapsText && d.gapsText !== '주요 결손 없음') return d.gapsText.split(/\s*,\s*/);
    var g = [];
    if (Number(d.understanding) <= 2) g.push('장애유형 이해 부족');
    if (Number(d.selfEfficacy) <= 2) g.push('자기효능감 낮음');
    if (Number(d.safety) <= 2) g.push('안전·응급 지식 부족');
    if (Number(d.communication) <= 2) g.push('의사소통 전략 미흡');
    if ((EXP[d.experience] || 1) <= 1) g.push('현장 지도 경험 없음');
    return g;
  }

  function bandOf(score) {
    for (var i = 0; i < BANDS.length; i++) if (score >= BANDS[i].min) return BANDS[i];
    return BANDS[BANDS.length - 1];
  }

  /** 진단 결과 → 게임 처방: 준비도 단계별 수업 난도, 집중할 규칙(최대 3개), 일지에서 연습할 칸, 게임 링크. */
  function prescribe(d, opts) {
    d = d || {};
    opts = opts || {};
    var r = readiness(d), band = bandOf(r), gaps = gapsOf(d);
    var type = TYPE_CODE[d.disabilityType] || null;
    var focus = [];
    var add = function (k) { if (k && focus.indexOf(k) < 0) focus.push(k); };
    add(type && TYPE_RULE[type]);
    gaps.forEach(function (g) { (GAP_RULES[g] || []).forEach(add); });
    if (!focus.length) add('K1');
    focus = focus.slice(0, 3);
    var query = 'tier=' + band.tier + '&r=' + r + '&focus=' + focus.join(',') + (type ? '&type=' + type : '');
    var base = opts.base || 'index.html';
    return {
      readinessScore: r,
      band: band.label,
      bandId: band.id,
      tier: band.tier,
      tierName: band.tierName,
      disabilityType: d.disabilityType || null,
      gaps: gaps,
      focus: focus,
      focusLabels: focus.map(function (k) { return k + ' ' + RULES[k]; }),
      journalCells: band.cells,
      gameQuery: query,
      gameUrl: base + (base.indexOf('?') >= 0 ? '&' : '?') + query
    };
  }

  /** 게임 주소의 진단 연계 값을 읽는다. 값이 틀리면 null (게임은 평소대로 열린다). */
  function readQuery(search) {
    var p = {};
    String(search || '').replace(/^\?/, '').split('&').forEach(function (kv) {
      if (!kv) return;
      var i = kv.indexOf('=');
      var k = decodeURIComponent(i < 0 ? kv : kv.slice(0, i));
      p[k] = i < 0 ? '' : decodeURIComponent(kv.slice(i + 1).replace(/\+/g, ' '));
    });
    if (p.r === undefined || p.r === '' || !/^\d{1,3}$/.test(p.r) || Number(p.r) > 100) return null;
    var r = Number(p.r), band = bandOf(r);
    var focus = String(p.focus || '').split(',').filter(function (k, i, a) { return RULES[k] && a.indexOf(k) === i; }).slice(0, 3);
    var type = null;
    Object.keys(TYPE_CODE).forEach(function (label) { if (TYPE_CODE[label] === p.type) type = label; });
    return { r: r, band: band.label, bandId: band.id, tier: band.tier, tierName: band.tierName, focus: focus, typeLabel: type, cells: band.cells };
  }

  function letter(i) { return String.fromCharCode(65 + i); }
  function minutes(turn) { return ((turn - 1) * 5) + '–' + (turn * 5) + '분'; }

  /** 게임 기록(엔진 log)에서 본 사실만 모은다. */
  function facts(log, students) {
    var f = { hazards: [], rotations: [], hit: 0, repeat: 0, miss: 0, gearOn: 0, gearHold: 0, incidents: 0, shocks: 0 };
    (log || []).forEach(function (l) {
      var who = function (note) {
        return l.events.filter(function (ev) { return ev.notes.indexOf(note) >= 0; }).map(function (ev) { return letter(ev.student); });
      };
      l.events.forEach(function (ev) {
        ev.notes.forEach(function (n) {
          if (n === 'hit') f.hit++;
          else if (n === 'hit-repeat') { f.hit++; f.repeat++; }
          else if (n === 'gear-on') f.gearOn++;
          else if (n === 'gear-hold') f.gearHold++;
          else if (n.indexOf('miss:') === 0) f.miss++;
        });
      });
      if (l.hazard !== null && l.hazard !== undefined) {
        var hit = who('incident');
        f.incidents += hit.length;
        f.hazards.push({ turn: l.turn, station: l.hazard, signals: l.signals.slice(), stopped: who('safe-stop'), bumped: hit });
      }
      if (l.rotation) {
        var shock = who('rotation-shock');
        f.shocks += shock.length;
        f.rotations.push({ turn: l.turn, shock: shock, ready: who('rotation-ready') });
      }
    });
    f.hasType = function (t) { return (students || []).some(function (s) { return s.type === t; }); };
    return f;
  }

  var REAL = {
    K1: '실제 수업: 첫 5분 안에 담당 학생이 활동에 들어간다',
    K2: '실제 수업: 같은 단계를 2번 반복한 뒤 동작을 혼자 해낸다',
    K3: '실제 수업: 바꾼 용구로 그 스테이션 끝까지 참여한다',
    K4: '실제 수업: 자리 이동 때 자리 이탈 0회',
    K5: '실제 수업: 정지 신호 뒤 그 구역 학생 전원이 멈춘다'
  };
  var LESSON = {
    K1: '지원을 고르기 전에 그 학생에게 통했던 짝부터 떠올린다.',
    K2: '지적장애 학생에게는 같은 단계를 연달아 주어 반복 효과를 만든다.',
    K3: '용구·공간 수정은 자리 이동 직후에 해야 가장 오래 간다.',
    K4: '자리 이동 전에 다음 순서를 먼저 보여 준다.',
    K5: '공이 오기 전에 그 구역 학생이 알아챌 수 있는 신호부터 확인한다.'
  };

  /** 다음 수업 옵션 후보: 이번 판에서 감점된 원인 → 진단 연계 집중 규칙 → 쓰지 않은 규칙 → 일반 순서. */
  function optionList(f, students, dx, score, helps) {
    var out = [], seen = {};
    var push = function (o) { if (!seen[o.text]) { seen[o.text] = 1; out.push(o); } };
    var issues = [];
    if (f.incidents) issues.push({ k: 'K5', n: f.incidents, text: '공이 오는 구역의 학생 구성을 먼저 보고, 알아챌 수 있는 신호를 모두 고른다 (호루라기·깃발)', why: '이번 판 부딪힘 ' + f.incidents + '회', metric: '부딪힘 0회' });
    if (f.shocks) issues.push({ k: 'K4', n: f.shocks, text: '자리 이동 직전 5분 안에 그림 일정표로 다음 순서를 보여 준다', why: '예고 없는 이동에 흔들림 ' + f.shocks + '회', metric: '흔들림 0회' });
    if (f.miss) issues.push({ k: 'K1', n: f.miss, text: '학생별로 효과가 난 지원 짝을 표로 만들어 두고 그 짝부터 쓴다', why: '반응 없음 ' + f.miss + '회', metric: '반응 없음 ' + Math.floor(f.miss / 2) + '회 이하' });
    issues.sort(function (a, b) { return b.n - a.n; });
    issues.forEach(push);
    var generic = {
      K1: { k: 'K1', text: '학생마다 맞는 지원 카드를 먼저 확인하고 쓴다', why: '진단 연계 집중 규칙', metric: '반응 없음 0회' },
      K2: { k: 'K2', text: '지적장애 학생에게 같은 단계 지원을 두 번 연달아 쓴다', why: f.hasType('ID') && !f.repeat ? '반복 효과를 아직 쓰지 않음' : '진단 연계 집중 규칙', metric: '반복 효과 2회 이상' },
      K3: { k: 'K3', text: '지체장애 학생의 용구·공간은 자리 이동 직후에 바꾼다', why: f.hasType('PHY') && !f.gearOn ? '용구·공간 바꾸기를 쓰지 않음' : '진단 연계 집중 규칙', metric: '용구 유지 3구간 이상' },
      K4: { k: 'K4', text: '자리 이동 전 5분에 자폐성장애 학생에게 그림 일정표를 준다', why: '진단 연계 집중 규칙', metric: '흔들림 0회' },
      K5: { k: 'K5', text: '공 사건마다 그 구역 학생이 알아챌 신호를 확인하고 고른다', why: '진단 연계 집중 규칙', metric: '부딪힘 0회' }
    };
    (dx && dx.focus ? dx.focus : []).forEach(function (k) {
      if (!out.some(function (o) { return o.k === k; })) push(generic[k]);
    });
    if (f.hasType('ID') && !f.repeat) push(generic.K2);
    if (f.hasType('PHY') && !f.gearOn) push(generic.K3);
    var low = (students || []).map(function (s, i) { return { i: i, min: s.minSeen }; }).sort(function (a, b) { return a.min - b.min; })[0];
    if (low) push({ k: 'K1', text: '참여도가 가장 낮았던 학생 ' + letter(low.i) + '(최저 ' + low.min + ')에게 첫 5분 지원을 먼저 쓴다', why: '가장 먼저 벤치 쪽으로 밀린 학생', metric: '최저 참여도 ' + Math.min(100, low.min + 15) + ' 이상' });
    if (helps) push({ k: 'K1', text: '수석교사 AI에게 묻기 전에 멈춤 화면의 규칙 표를 먼저 떠올린다', why: '도움 ' + helps + '번', metric: '도움 ' + Math.max(0, helps - 1) + '번 이하' });
    // 감점 원인이 적어도 옵션은 3개 이상(일지 규칙): 잘 지킨 운영을 '지킬 것'으로 남긴다
    if (out.length < 3 && f.hazards.length && !f.incidents) push({ k: 'K5', text: '공 사건 전에 그 구역 학생이 알아챌 신호를 먼저 확인하는 순서를 지킨다', why: '공 사건 ' + f.hazards.length + '번 모두 부딪힘 0회, 지킬 운영', metric: '부딪힘 0회 유지' });
    if (out.length < 3 && f.rotations.length && !f.shocks) push({ k: 'K4', text: '자리 이동 전 5분에 다음 순서를 보여 주는 순서를 지킨다', why: '자리 이동 ' + f.rotations.length + '번 모두 흔들림 0회, 지킬 운영', metric: '흔들림 0회 유지' });
    push({ k: 'K1', text: '다음 난도 수업에서 같은 운영을 시험한다', why: '이번 판 점수 ' + score + '점', metric: '등급 유지' });
    return out;
  }

  /** 네 칸 실습 일지 초안(practicum-journal-4mode.md의 빈 양식 순서). 게임 연습 기록에서 만든 초안이며 실제 수업 일지를 대신하지 않는다. */
  function journalDraft(input) {
    var stations = input.stationNames || ['던지기', '달리기', '균형'];
    var signalLabel = input.signalLabels || { WHISTLE: '호루라기', FLAG: '깃발' };
    var students = input.students || [];
    var sc = input.score || { score: 0, band: { label: '' }, allIn: true };
    var dx = input.dx || null;
    var f = facts(input.log, students);
    var opts = optionList(f, students, dx, sc.score, input.helps || 0);
    var chosen = opts[0];
    var target = sc.score >= 90 ? '점수 ' + sc.score + '점 이상 유지' : '점수 ' + Math.min(100, sc.score + 10) + '점 이상';
    var low = students.map(function (s, i) { return s.minSeen < 30 ? letter(i) : null; }).filter(Boolean);
    var L = [];
    L.push('# 네 칸 실습 일지 — 게임 연습 초안');
    L.push('');
    L.push('차시: 게임 연습 (한 명도 빠짐없이 · ' + (input.tierName || '') + ' · 수업 번호 ' + input.seed + ')  날짜: ' + (input.date || '____'));
    L.push('학생: 가상 학생 ' + students.length + '명 (' + students.map(function (s, i) { return letter(i) + ' ' + (s.typeLabel || s.type); }).join(', ') + ')');
    L.push(dx ? '준비도: ' + dx.r + '점 (' + dx.band + ') — n8n 역량진단 연계' + (dx.typeLabel ? ', 담당 학습자 ' + dx.typeLabel : '') : '준비도: ____점 (보조·관찰 / 공동지도 / 주도지도)');
    if (dx) L.push('일지에서 연습할 칸: ' + dx.cells);
    if (dx && dx.focus.length) L.push('집중 규칙: ' + dx.focus.map(function (k) { return k + ' ' + RULES[k]; }).join(', '));
    L.push('');
    L.push('지난 교훈 반영:  [ ] 반영함 → 어떻게: ____   [ ] 반영 안 함 → 이유: ____');
    L.push('');
    L.push('## ① 옵션 (미래 · 분산) — 3개 이상, 각 이유');
    opts.slice(0, Math.max(3, Math.min(4, opts.length))).forEach(function (o, i) { L.push((i + 1) + '. ' + o.text + ' — ' + o.why); });
    L.push('');
    L.push('## ② 가설 (미래 · 집중) — 고른 1개 + 숫자 기준');
    L.push('고른 것: 1. ' + chosen.text);
    L.push('이유: ' + chosen.why);
    L.push('확인 기준(숫자): 같은 수업 번호(' + input.seed + ')로 다시 해서 ' + chosen.metric + ', ' + target);
    L.push(REAL[chosen.k] ? '실제 수업으로 옮기면: ' + REAL[chosen.k].replace('실제 수업: ', '') : '');
    L.push('');
    L.push('멘탈 시뮬레이션 체크:  [ ] 안전 점검 (매뉴얼 ④, 정지 신호를 누가 알아채는지)  [ ] 학생 자리에서 보임/들림  [ ] 안 될 때 대안: ____');
    L.push('');
    L.push('## ③ 액관해 (과거·현재 · 집중) — 게임에서 본 사실만');
    L.push('- 결과: ' + sc.score + '점 (게임 등급 ' + sc.band.label + '), 참여도 30 아래로 떨어진 학생 ' + (low.length ? low.length + '명(' + low.join(', ') + ')' : '없음'));
    if (!f.hazards.length) L.push('- 공 사건: 없음');
    f.hazards.forEach(function (h) {
      var sig = h.signals.length ? h.signals.map(function (s) { return signalLabel[s] || s; }).join('·') : '고르지 않음';
      L.push('- 공 사건 ' + minutes(h.turn) + ' ' + (stations[h.station] || h.station) + ' 구역, 고른 신호 ' + sig + ' → 신호 보고 멈춤 ' + h.stopped.length + '명' + (h.stopped.length ? '(' + h.stopped.join(', ') + ')' : '') + ', 부딪힘 ' + h.bumped.length + '명' + (h.bumped.length ? '(' + h.bumped.join(', ') + ')' : ''));
    });
    if (!f.rotations.length) L.push('- 자리 이동: 없음');
    f.rotations.forEach(function (r) {
      L.push('- 자리 이동 ' + minutes(r.turn) + ' 끝 → 흔들림 ' + r.shock.length + '명' + (r.shock.length ? '(' + r.shock.join(', ') + ')' : '') + ', 순서 알고 이동 ' + r.ready.length + '명' + (r.ready.length ? '(' + r.ready.join(', ') + ')' : ''));
    });
    L.push('- 지원: 효과 ' + f.hit + '번 (그중 반복 효과 ' + f.repeat + '번), 반응 없음 ' + f.miss + '번, 용구 바꿈 ' + f.gearOn + '번·유지 ' + f.gearHold + '구간');
    L.push('- 수석교사 AI 도움: ' + (input.helps || 0) + '번');
    L.push('');
    L.push('## ④ 지도 (과거·현재 · 분산) — 알게 된 것 + 교훈 1줄');
    var learned = [];
    if (f.incidents) learned.push('호루라기·깃발은 알아챌 수 있는 학생만 멈췄다 (부딪힘 ' + f.incidents + '회).');
    else if (f.hazards.length) learned.push('공 사건 ' + f.hazards.length + '번 모두 그 구역 학생이 신호를 보고 멈췄다.');
    if (f.shocks) learned.push('예고 없이 자리를 옮기면 자폐성장애 학생이 흔들렸다 (' + f.shocks + '회).');
    if (f.repeat) learned.push('같은 단계를 연달아 준 학생은 효과가 더 컸다 (반복 효과 ' + f.repeat + '번).');
    if (f.miss) learned.push('같은 카드가 모든 학생에게 통하지 않았다 (반응 없음 ' + f.miss + '번).');
    if (!learned.length) learned.push('감점 원인 없이 40분을 운영했다.');
    learned.slice(0, 3).forEach(function (t) { L.push('- ' + t); });
    L.push('다음 차시 교훈: ' + (LESSON[chosen.k] || ''));
    L.push('');
    L.push('---');
    L.push('※ 게임 연습 기록으로 만든 초안이다. 실제 수업 일지는 실제로 본 사실로 다시 쓴다. 학생은 이니셜·번호로 적고 진단명·연락처 원문은 쓰지 않는다. 게임 등급은 공식 평가를 대신하지 않는다.');
    return L.filter(function (line, i, a) { return !(line === '' && a[i - 1] === ''); }).join('\n');
  }

  /** 진단 연계 집중 규칙별 결과 한 줄씩 (결과 화면용). */
  function focusReport(dx, log, students) {
    if (!dx || !dx.focus.length) return [];
    var f = facts(log, students);
    return dx.focus.map(function (k) {
      if (k === 'K5') return k + ' 정지 신호: 공 사건 ' + f.hazards.length + '번, 부딪힘 ' + f.incidents + '회';
      if (k === 'K4') return k + ' 자리 이동 예고: 자리 이동 ' + f.rotations.length + '번, 흔들림 ' + f.shocks + '회';
      if (k === 'K2') return k + ' 같은 단계 반복: 반복 효과 ' + f.repeat + '번';
      if (k === 'K3') return k + ' 용구·공간 유지: 바꿈 ' + f.gearOn + '번, 유지 ' + f.gearHold + '구간';
      return k + ' 맞는 지원 카드: 효과 ' + f.hit + '번, 반응 없음 ' + f.miss + '번';
    });
  }

  root.SPE_BRIDGE = {
    RULES: RULES, TYPE_CODE: TYPE_CODE, BANDS: BANDS,
    readiness: readiness, gapsOf: gapsOf, bandOf: bandOf, prescribe: prescribe, readQuery: readQuery,
    facts: facts, journalDraft: journalDraft, focusReport: focusReport
  };
})(__bridge);
return { ...$json, practicumLoop: __bridge.SPE_BRIDGE.prescribe($json, { base: GAME_BASE }) };
