#!/usr/bin/env node
// 헤드리스 러너: 기준 정책(무작위·정보 기반) 비교, 규칙 절제 실험, 한 판 기록.
//   node agents/run.mjs baselines [--split train|heldout] [--n 100]
//   node agents/run.mjs ablation  [--split heldout] [--n 100]
//   node agents/run.mjs episode   --tier 2 --seed 17 [--policy informed|random]
import { pathToFileURL } from 'node:url';
import { loadEngine } from './engine-loader.mjs';

const E = loadEngine();

// 시드 구간 (env-card.md와 같다): 학습 1–99999, 평가(held-out) 100000–199999
export const SPLITS = {
  train: (n) => Array.from({ length: n }, (_, i) => 1 + i),
  heldout: (n) => Array.from({ length: n }, (_, i) => 100000 + i),
};

function policyFor(name, seed) {
  if (name === 'informed') return E.informedPolicy;
  if (name === 'random') return E.randomPolicy(E.mulberry32(seed + 7));
  throw new Error(`unknown policy: ${name}`);
}

/** 한 판을 끝까지 두고 행동 목록과 결과를 돌려준다. */
export function episode({ tier, seed, policy = 'informed', rules }) {
  const state = E.createGame({ tier, seed, rules });
  const pol = policyFor(policy, seed);
  const actions = [];
  let guard = 1000;
  while (!state.done && guard-- > 0) {
    const a = pol(state);
    E.step(state, a);
    actions.push(a);
  }
  return { state, actions, score: E.score(state), hash: E.hash(state) };
}

/** 정해진 행동 목록을 그대로 다시 둔다 (규칙만 바꿔 비교할 때 사용). */
export function replay({ tier, seed, actions, rules }) {
  const state = E.createGame({ tier, seed, rules });
  const legalNow = (a) => E.legalActions(state).some((b) => b.type === a.type && b.student === a.student && b.support === a.support && b.signal === a.signal);
  for (const a of actions) {
    if (state.done) break;
    E.step(state, legalNow(a) ? a : { type: 'end' });
  }
  return { state, score: E.score(state), hash: E.hash(state) };
}

function summarize(scores) {
  const n = scores.length;
  const mean = scores.reduce((a, s) => a + s.score, 0) / n;
  const bands = { lead: 0, coteach: 0, assist: 0 };
  scores.forEach((s) => { bands[s.band.id] += 1; });
  return {
    n, mean: Math.round(mean * 10) / 10,
    bands, allInRate: Math.round((scores.filter((s) => s.allIn).length / n) * 1000) / 1000,
    incidentsMean: Math.round((scores.reduce((a, s) => a + s.incidents, 0) / n) * 100) / 100,
  };
}

export function baselines({ split = 'heldout', n = 100 } = {}) {
  const seeds = SPLITS[split](n);
  const out = {};
  for (const tier of [1, 2, 3]) {
    out[`tier${tier}`] = {
      random: summarize(seeds.map((seed) => episode({ tier, seed, policy: 'random' }).score)),
      informed: summarize(seeds.map((seed) => episode({ tier, seed, policy: 'informed' }).score)),
    };
  }
  return { split, seeds: [seeds[0], seeds[seeds.length - 1]], ...out };
}

export function ablation({ split = 'heldout', n = 100 } = {}) {
  const seeds = SPLITS[split](n);
  const out = {};
  for (const tier of [1, 2, 3]) {
    const sourced = [], replayed = [], replanned = [];
    let changed = 0;
    for (const seed of seeds) {
      const base = episode({ tier, seed, policy: 'informed' });
      const rules = E.ablatedRules(seed);
      const same = replay({ tier, seed, actions: base.actions, rules });
      if (same.hash !== base.hash) changed += 1;
      sourced.push(base.score);
      replayed.push(same.score);
      replanned.push(episode({ tier, seed, policy: 'informed', rules }).score);
    }
    out[`tier${tier}`] = {
      sourcedRules: summarize(sourced),
      sameActionsAblatedRules: summarize(replayed),
      informedUnderAblatedRules: summarize(replanned),
      outcomeChangedRate: changed / seeds.length,
    };
  }
  return { split, seeds: [seeds[0], seeds[seeds.length - 1]], ...out };
}

function arg(name, fallback) {
  const i = process.argv.indexOf(`--${name}`);
  return i > 0 ? process.argv[i + 1] : fallback;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const cmd = process.argv[2] || 'baselines';
  const split = arg('split', 'heldout');
  const n = Number(arg('n', 100));
  if (cmd === 'baselines') console.log(JSON.stringify(baselines({ split, n }), null, 2));
  else if (cmd === 'ablation') console.log(JSON.stringify(ablation({ split, n }), null, 2));
  else if (cmd === 'episode') {
    const ep = episode({ tier: Number(arg('tier', 1)), seed: Number(arg('seed', 1)), policy: arg('policy', 'informed') });
    console.log(JSON.stringify({ score: ep.score, hash: ep.hash, actions: ep.actions }, null, 2));
  } else {
    console.error('usage: run.mjs baselines|ablation|episode [--split train|heldout] [--n 100] [--tier 1] [--seed 1] [--policy informed|random]');
    process.exit(2);
  }
}
