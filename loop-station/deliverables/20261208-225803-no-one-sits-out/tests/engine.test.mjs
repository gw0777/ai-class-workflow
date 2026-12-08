// 결정 규칙(K1~K6)·결정성·합법 행동·관찰 누설 단위 테스트
//   node --test tests/
import test from 'node:test';
import assert from 'node:assert/strict';
import { loadEngine } from '../agents/engine-loader.mjs';
import { episode, replay, SPLITS } from '../agents/run.mjs';

const E = loadEngine();
const B = E.BALANCE;

function gameWith(tier, seed, type) {
  const g = E.createGame({ tier, seed });
  g.hazards = {}; // 규칙 하나만 보도록 공 사건을 비운다 (K5는 직접 넣는다)
  const i = g.students.findIndex((s) => s.type === type);
  assert.ok(i >= 0, `tier ${tier} seed ${seed} has ${type}`);
  return { g, i };
}
const decayOf = (g, i) => g.cfg.decay + g.jitter[g.turn - 1][i];
const plain = (v) => JSON.parse(JSON.stringify(v));

test('K1 핵심 적합화: 유형에 맞는 지원만 참여도를 올린다', () => {
  for (const type of ['AUT', 'VI', 'HI']) {
    const { g, i } = gameWith(2, 5, type);
    const before = g.students[i].participation;
    const d = decayOf(g, i);
    E.step(g, { type: 'support', student: i, support: E.DEFAULT_RULES.core[type] });
    E.step(g, { type: 'end' });
    assert.equal(g.students[i].participation, Math.max(0, Math.min(100, before - d + B.coreGain)), type);
  }
  const { g, i } = gameWith(2, 5, 'VI');
  const before = g.students[i].participation;
  const d = decayOf(g, i);
  E.step(g, { type: 'support', student: i, support: 'SHOW' });
  const r = E.step(g, { type: 'end' });
  assert.equal(g.students[i].participation, before - d, '맞지 않는 지원은 효과 0');
  assert.ok(r.turnResult.events[i].notes.includes('miss:SHOW'));
});

test('K2 반복: 지적장애 학생은 같은 단계 지원을 연달아 받으면 추가 효과', () => {
  const { g, i } = gameWith(2, 9, 'ID');
  const p0 = g.students[i].participation;
  const d1 = decayOf(g, i);
  E.step(g, { type: 'support', student: i, support: 'STEP' });
  E.step(g, { type: 'end' });
  const p1 = g.students[i].participation;
  assert.equal(p1, Math.min(100, p0 - d1 + B.repeatGain));
  const d2 = decayOf(g, i);
  E.step(g, { type: 'support', student: i, support: 'STEP' });
  const r = E.step(g, { type: 'end' });
  assert.ok(r.turnResult.events[i].notes.includes('hit-repeat'));
  assert.equal(g.students[i].participation, Math.min(100, p1 - d2 + B.repeatGain + B.repeatBonus));
});

test('K3 용구·공간 수정: 지체장애 학생에게 유지되고 자리 이동 때 풀린다', () => {
  const { g, i } = gameWith(2, 3, 'PHY');
  E.step(g, { type: 'support', student: i, support: 'GEAR' });
  E.step(g, { type: 'end' }); // 1턴
  assert.equal(g.students[i].gear, true);
  assert.equal(E.legalActions(g).some((a) => a.student === i && a.support === 'GEAR'), false, '유지 중에는 다시 설치 불가');
  const p = g.students[i].participation;
  E.step(g, { type: 'end' }); // 2턴: 지원 없이도 유지 효과
  assert.equal(g.students[i].participation, Math.min(100, p + B.gearHold));
  E.step(g, { type: 'end' }); // 3턴 = 자리 이동 턴(통합 수업)
  assert.equal(g.students[i].gear, false, '자리 이동 뒤 풀림');
  const other = gameWith(2, 3, 'VI');
  E.step(other.g, { type: 'support', student: other.i, support: 'GEAR' });
  E.step(other.g, { type: 'end' });
  assert.equal(other.g.students[other.i].gear, false, '다른 유형에는 설치되지 않음');
});

test('K4 예측 가능한 루틴: 자폐성장애 학생은 준비 없는 자리 이동에 흔들린다', () => {
  const run = (prepare) => {
    const { g, i } = gameWith(1, 11, 'AUT');
    while (g.turn < 4) E.step(g, { type: 'end' });
    if (prepare === 'now') E.step(g, { type: 'support', student: i, support: 'STRUCT' });
    const before = g.students[i].participation;
    const d = decayOf(g, i);
    const r = E.step(g, { type: 'end' }); // 4턴 끝 = 자리 이동
    return { r, i, before, d, after: g.students[i].participation };
  };
  const cold = run('none');
  assert.ok(cold.r.turnResult.events[cold.i].notes.includes('rotation-shock'));
  assert.equal(cold.after, Math.max(0, Math.max(0, cold.before - cold.d) - B.rotationShock));
  const ready = run('now');
  assert.ok(ready.r.turnResult.events[ready.i].notes.includes('rotation-ready'));
  // 바로 앞 5분에 준비해도 인정
  const { g, i } = gameWith(1, 11, 'AUT');
  while (g.turn < 3) E.step(g, { type: 'end' });
  E.step(g, { type: 'support', student: i, support: 'STRUCT' });
  E.step(g, { type: 'end' });
  const r = E.step(g, { type: 'end' });
  assert.ok(r.turnResult.events[i].notes.includes('rotation-ready'));
});

test('K5 정지 신호: 시각장애는 소리만, 청각장애는 깃발만 지각한다', () => {
  const cases = [
    ['VI', ['WHISTLE'], false], ['VI', ['FLAG'], true],
    ['HI', ['FLAG'], false], ['HI', ['WHISTLE'], true],
    ['ID', ['WHISTLE'], false], ['ID', ['FLAG'], false], ['ID', [], true],
  ];
  for (const [type, signals, incident] of cases) {
    const { g, i } = gameWith(2, 21, type);
    g.hazards = { 1: g.students[i].station };
    signals.forEach((sg) => E.step(g, { type: 'signal', signal: sg }));
    const r = E.step(g, { type: 'end' });
    assert.equal(r.turnResult.events[i].notes.includes('incident'), incident, `${type} ${signals}`);
  }
});

test('K6 결과 등급: 65/40 경계 (실습 준비도 컷오프와 같은 경계)', () => {
  const fake = (avg, incidents = 0) => ({ history: [avg], incidents, students: [{ minSeen: 50 }] });
  assert.equal(E.score(fake(65)).band.id, 'lead');
  assert.equal(E.score(fake(64)).band.id, 'coteach');
  assert.equal(E.score(fake(40)).band.id, 'coteach');
  assert.equal(E.score(fake(39)).band.id, 'assist');
  assert.equal(E.score(fake(70, 1)).score, 70 - B.incidentScore);
  assert.equal(E.score(fake(2, 3)).score, 0, '0 아래로 내려가지 않음');
});

test('결정성: 같은 시드·같은 행동이면 같은 결과', () => {
  for (const tier of [1, 2, 3]) {
    const a = episode({ tier, seed: 4242 });
    const b = replay({ tier, seed: 4242, actions: a.actions });
    assert.equal(a.hash, b.hash);
    assert.deepEqual(plain(a.score), plain(b.score));
  }
  const hashes = new Set([1, 2, 3, 4, 5].map((seed) => episode({ tier: 2, seed }).hash));
  assert.ok(hashes.size > 1, '시드가 바뀌면 판이 달라진다');
});

test('합법 행동: 포인트·중복·신호 시점을 지킨다', () => {
  const g = E.createGame({ tier: 2, seed: 7 });
  assert.equal(E.legalActions(g).some((a) => a.type === 'signal'), false, '공이 없는 5분에는 신호 없음');
  assert.throws(() => E.step(g, { type: 'signal', signal: 'FLAG' }), /illegal/);
  E.step(g, { type: 'support', student: 0, support: 'STRUCT' });
  assert.throws(() => E.step(g, { type: 'support', student: 0, support: 'STRUCT' }), /illegal/, '같은 지원 중복 불가');
  while (g.points > 0) {
    const a = E.legalActions(g).find((x) => x.type === 'support');
    E.step(g, a);
  }
  assert.deepEqual(plain(E.legalActions(g)), [{ type: 'end' }], '포인트가 없으면 끝내기만');
});

test('관찰은 정답 대응표를 드러내지 않는다', () => {
  const obs = JSON.stringify(E.observe(E.createGame({ tier: 3, seed: 2 })));
  assert.equal(/core|perceives|rules|jitter|hazards/.test(obs), false);
});

test('절제 규칙은 모든 유형의 핵심 적합화를 바꾸고 신호 지각을 맞바꾼다', () => {
  for (const seed of [1, 2, 3, 100000]) {
    const r = E.ablatedRules(seed);
    for (const t of Object.keys(E.DEFAULT_RULES.core)) assert.notEqual(r.core[t], E.DEFAULT_RULES.core[t], t);
    assert.deepEqual(plain(r.perceives.VI), ['FLAG']);
    assert.deepEqual(plain(r.perceives.HI), ['WHISTLE']);
  }
});

test('학습·평가 시드 구간은 겹치지 않는다', () => {
  const train = new Set(SPLITS.train(500));
  assert.equal(SPLITS.heldout(500).some((s) => train.has(s)), false);
});
