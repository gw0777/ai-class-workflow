// 실습 한 바퀴 연결 테스트 — node --test special-pe-practicum/practicum-loop/tests/
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import {
  loadBridge, loadEngine, workflowCode, runCodeNode, runN8nChain, n8nSnippet, headlessJournal
} from '../bridge.mjs';

const HERE = fileURLToPath(new URL('..', import.meta.url));
const B = loadBridge();
const E = loadEngine();
const CASES = readdirSync(new URL('../cases/', import.meta.url)).filter((f) => f.endsWith('.json'))
  .map((f) => JSON.parse(readFileSync(new URL(`../cases/${f}`, import.meta.url), 'utf8')));

test('준비도·결손 영역 계산이 n8n Competency Engine 코드와 1,875개 조합 모두 같다', () => {
  const code = workflowCode('Competency Engine');
  let n = 0;
  for (const understanding of [1, 2, 3, 4, 5]) for (const selfEfficacy of [1, 2, 3, 4, 5])
    for (const safety of [1, 2, 3, 4, 5]) for (const communication of [1, 2, 3, 4, 5])
      for (const experience of ['없음', '1-2회', '여러 번']) {
        const input = { understanding, selfEfficacy, safety, communication, experience, disabilityType: '지적장애' };
        const n8n = runCodeNode(code, input);
        assert.equal(B.readiness(input), n8n.readinessScore);
        assert.deepEqual([...B.gapsOf(input)], [...n8n.gaps]); // vm 컨텍스트마다 Array 원형이 달라 펼쳐서 비교
        n++;
      }
  assert.equal(n, 1875);
});

test('65/40 경계가 n8n IF 노드·게임 엔진 K6 등급과 0–100점 모두 같다', () => {
  const ids = { lead: '주도지도', coteach: '공동지도', assist: '보조·관찰' };
  for (let v = 0; v <= 100; v++) {
    const n8nBand = v >= 65 ? '주도지도' : v >= 40 ? '공동지도' : '보조·관찰';
    assert.equal(B.bandOf(v).label, n8nBand, `score ${v}`);
    const engineBand = E.score({ history: [v], incidents: 0, students: [] }).band.id;
    assert.equal(ids[engineBand], n8nBand, `engine score ${v}`);
  }
});

test('사례 3개: 폼 입력 → Competency Engine → 게임 처방 노드(n8n 코드 그대로) 결과가 기대값과 같다', () => {
  assert.equal(CASES.length, 3);
  for (const c of CASES) {
    const out = runN8nChain(c.input, { base: 'https://example.test/game/index.html' });
    assert.equal(out.readinessScore, c.expect.readinessScore, c.id);
    const p = out.practicumLoop;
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
  assert.match(text, /준비도: 50점 \(공동지도\) — n8n 역량진단 연계, 담당 학습자 자폐성장애/);
  assert.match(text, /일지에서 연습할 칸: ①·②는 지도교사와 함께/);
  assert.match(text, /집중 규칙: K4 자리 이동 예고, K5 정지 신호/);
  const rep = B.focusReport(dx, E.play({ tier: 2, seed: 17 }, E.informedPolicy).log, []);
  assert.equal(rep.length, 2);
  assert.match(rep[0], /^K4 자리 이동 예고: 자리 이동 2번, 흔들림 0회$/);
});

test('커밋된 n8n Code 노드 파일이 게임의 bridge 스크립트와 같다 (재생성 필요 없음)', () => {
  const committed = readFileSync(new URL('../n8n-game-link.code.js', import.meta.url), 'utf8');
  assert.equal(committed, n8nSnippet());
});

test('CLI: prescribe·n8n-run이 JSON을 낸다', () => {
  for (const cmd of ['prescribe', 'n8n-run']) {
    const out = execFileSync(process.execPath, ['bridge.mjs', cmd, 'cases/case-mid.json'], { cwd: HERE, encoding: 'utf8' });
    const j = JSON.parse(out);
    const p = cmd === 'prescribe' ? j : j.practicumLoop;
    assert.equal(p.band, '공동지도');
  }
});
