// 실습 한 바퀴 연결 테스트 — node --test special-pe-practicum/practicum-loop/tests/
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { loadBridge, loadEngine, headlessJournal } from '../bridge.mjs';

const HERE = fileURLToPath(new URL('..', import.meta.url));
const B = loadBridge();
const E = loadEngine();
const CASES = readdirSync(new URL('../cases/', import.meta.url)).filter((f) => f.endsWith('.json'))
  .map((f) => JSON.parse(readFileSync(new URL(`../cases/${f}`, import.meta.url), 'utf8')));

// 역량진단 식의 명세: 5개 항목 합 → round((합−5)/20×100), 2점 이하·경험 없음은 결손 영역 (외부 서비스 없이 이 명세로 검증)
const EXP = { '없음': 1, '1-2회': 3, '여러 번': 5 };
function specReadiness(d) { return Math.round(((d.understanding + d.selfEfficacy + d.safety + d.communication + EXP[d.experience] - 5) / 20) * 100); }
function specGaps(d) {
  return [[d.understanding <= 2, '장애유형 이해 부족'], [d.selfEfficacy <= 2, '자기효능감 낮음'], [d.safety <= 2, '안전·응급 지식 부족'],
    [d.communication <= 2, '의사소통 전략 미흡'], [EXP[d.experience] <= 1, '현장 지도 경험 없음']].filter((x) => x[0]).map((x) => x[1]);
}

test('준비도·결손 영역 계산이 역량진단 명세와 1,875개 조합 모두 같다 (화면 자가진단 select 값은 문자열)', () => {
  let n = 0;
  for (const understanding of [1, 2, 3, 4, 5]) for (const selfEfficacy of [1, 2, 3, 4, 5])
    for (const safety of [1, 2, 3, 4, 5]) for (const communication of [1, 2, 3, 4, 5])
      for (const experience of ['없음', '1-2회', '여러 번']) {
        const input = { understanding, selfEfficacy, safety, communication, experience };
        const asForm = Object.fromEntries(Object.entries(input).map(([k, v]) => [k, String(v)]));
        assert.equal(B.readiness(input), specReadiness(input));
        assert.equal(B.readiness(asForm), specReadiness(input));
        assert.deepEqual([...B.gapsOf(input)], specGaps(input)); // vm 컨텍스트마다 Array 원형이 달라 펼쳐서 비교
        assert.deepEqual([...B.gapsOf(asForm)], specGaps(input));
        n++;
      }
  assert.equal(n, 1875);
});

test('65/40 경계가 실습 역할 기준·게임 엔진 K6 등급과 0–100점 모두 같다', () => {
  const ids = { lead: '주도지도', coteach: '공동지도', assist: '보조·관찰' };
  for (let v = 0; v <= 100; v++) {
    const roleBand = v >= 65 ? '주도지도' : v >= 40 ? '공동지도' : '보조·관찰';
    assert.equal(B.bandOf(v).label, roleBand, `score ${v}`);
    const engineBand = E.score({ history: [v], incidents: 0, students: [] }).band.id;
    assert.equal(ids[engineBand], roleBand, `engine score ${v}`);
  }
});

test('사례 3개: 진단 입력 → 처방 결과가 기대값과 같고, 링크에 실습생 이름이 없다', () => {
  assert.equal(CASES.length, 3);
  for (const c of CASES) {
    const p = B.prescribe(c.input, { base: 'https://example.test/game/index.html' });
    assert.equal(p.readinessScore, c.expect.readinessScore, c.id);
    assert.equal(p.band, c.expect.band, c.id);
    assert.equal(p.tier, c.expect.tier, c.id);
    assert.deepEqual([...p.focus], c.expect.focus, c.id);
    assert.ok(p.gameUrl.startsWith('https://example.test/game/index.html?tier='), c.id);
    assert.ok(!p.gameUrl.includes(encodeURIComponent(c.input.traineeName)) && !p.gameUrl.includes(c.input.traineeName), `${c.id}: 실습생 이름이 링크에 들어가면 안 된다`);
  }
});

test('게임 링크를 게임이 그대로 읽는다 (처방 → readQuery 왕복)', () => {
  for (const c of CASES) {
    const p = B.prescribe(c.input);
    const dx = B.readQuery('?' + p.gameQuery);
    assert.equal(dx.r, p.readinessScore);
    assert.equal(dx.tier, p.tier);
    assert.equal(dx.band, p.band);
    assert.deepEqual([...dx.focus], [...p.focus]);
    assert.equal(dx.typeLabel, c.input.disabilityType);
  }
});

test('틀린 진단 링크는 무시한다 (게임은 평소대로 열린다)', () => {
  for (const q of ['', '?tier=2', '?r=abc', '?r=101', '?r=-3', '?r=55.5']) assert.equal(B.readQuery(q), null, q);
  assert.deepEqual([...B.readQuery('?r=50&focus=K9,K5,K5,<script>').focus], ['K5']);
  assert.equal(B.readQuery('?r=50&type=XX').typeLabel, null);
});

test('네 칸 실습 일지 초안: 양식 순서·옵션 3개 이상·숫자 기준·사실이 엔진 기록과 일치', () => {
  for (const [tier, seed, policy] of [[1, 17, 'informed'], [2, 17, 'informed'], [3, 17, 'informed'], [2, 17, 'random'], [3, 100042, 'random']]) {
    const { text, state } = headlessJournal({ tier, seed, policy, date: '2026-12-09' });
    const tag = `${tier}/${seed}/${policy}`;
    const order = ['## ① 옵션', '## ② 가설', '## ③ 액관해', '## ④ 지도'].map((h) => text.indexOf(h));
    assert.ok(order.every((i) => i > 0) && order.every((v, i, a) => i === 0 || v > a[i - 1]), `${tag}: 네 칸 순서`);
    const opt = text.slice(order[0], order[1]).split('\n').filter((l) => /^\d+\. /.test(l));
    assert.ok(opt.length >= 3, `${tag}: 옵션 ${opt.length}개`);
    assert.match(text, /확인 기준\(숫자\): .*\d/, `${tag}: 숫자 기준`);
    assert.match(text, /다음 차시 교훈: \S/, `${tag}: 교훈 1줄`);
    const bumped = [...text.matchAll(/부딪힘 (\d+)명/g)].reduce((a, m) => a + Number(m[1]), 0);
    assert.equal(bumped, state.incidents, `${tag}: 부딪힘 수 = 엔진 incidents`);
    for (const s of state.students) assert.ok(!text.includes(s.name), `${tag}: 학생 이름(${s.name}) 대신 문자로 적는다`);
    assert.ok(!text.includes('적응'), `${tag}: 용어`);
  }
});

test('진단 연계 일지는 준비도·연습할 칸·집중 규칙을 적는다', () => {
  const mid = CASES.find((c) => c.id === 'case-mid');
  const dx = B.readQuery('?' + B.prescribe(mid.input).gameQuery);
  const { text } = headlessJournal({ tier: 2, seed: 17, policy: 'random', dx, date: '2026-12-09' });
  assert.match(text, /준비도: 50점 \(공동지도\) — 역량진단 연계, 담당 학습자 자폐성장애/);
  assert.match(text, /일지에서 연습할 칸: ①·②는 지도교사와 함께/);
  assert.match(text, /집중 규칙: K4 자리 이동 예고, K5 정지 신호/);
  const rep = B.focusReport(dx, E.play({ tier: 2, seed: 17 }, E.informedPolicy).log, []);
  assert.equal(rep.length, 2);
  assert.match(rep[0], /^K4 자리 이동 예고: 자리 이동 2번, 흔들림 0회$/);
});

test('CLI: prescribe는 JSON을, journal은 네 칸 초안을 낸다', () => {
  const p = JSON.parse(execFileSync(process.execPath, ['bridge.mjs', 'prescribe', 'cases/case-mid.json'], { cwd: HERE, encoding: 'utf8' }));
  assert.equal(p.band, '공동지도');
  const j = execFileSync(process.execPath, ['bridge.mjs', 'journal', '--tier', '2', '--seed', '17', '--case', 'cases/case-mid.json'], { cwd: HERE, encoding: 'utf8' });
  assert.match(j, /## ④ 지도/);
  assert.ok(!/n8n/.test(j), '일지에 외부 서비스 이름이 없다');
});

test('n8n을 쓰지 않는다: 게임·처방 코드·CLI 어디에도 n8n 의존이 없다', () => {
  const html = readFileSync(new URL('../../../loop-station/deliverables/20261208-225803-no-one-sits-out/index.html', import.meta.url), 'utf8');
  assert.ok(!/n8n/i.test(html), '게임 파일');
  assert.ok(!/workflow\.json|runCodeNode|n8nSnippet/.test(readFileSync(new URL('../bridge.mjs', import.meta.url), 'utf8')), 'bridge.mjs');
});
