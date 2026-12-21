#!/usr/bin/env node
// 실습 한 바퀴 연결 — 역량 자가진단 → 맞춤 연습(「한 명도 빠짐없이」) → 네 칸 실습 일지
//
// 처방·일지 함수는 게임 index.html 안의 <script id="bridge">에 한 벌만 있다.
// 이 파일은 그 스크립트를 Node에서 읽어 CLI·테스트에 쓴다. 외부 서비스(n8n 등)는 쓰지 않는다.
//
//   node bridge.mjs prescribe cases/case-mid.json [--base URL]   진단 → 게임 처방(JSON)
//   node bridge.mjs journal --tier 2 --seed 17 [--policy informed|random] [--case FILE]
//                                                                 화면 없이 한 판 두고 네 칸 실습 일지 초안 출력
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

export const GAME_HTML = fileURLToPath(new URL('../../loop-station/deliverables/20261208-225803-no-one-sits-out/index.html', import.meta.url));
export const DEFAULT_BASE = 'index.html';

/** 게임 index.html에서 <script id="…"> 원문을 꺼낸다. */
export function scriptSource(id, htmlPath = GAME_HTML) {
  const html = readFileSync(htmlPath, 'utf8');
  const m = html.match(new RegExp(`<script id="${id}">([\\s\\S]*?)</script>`));
  if (!m) throw new Error(`<script id="${id}"> not found in ${htmlPath}`);
  return m[1];
}

/** 처방·일지 함수 묶음(SPE_BRIDGE). 전역을 더럽히지 않도록 새 컨텍스트에서 올린다. */
export function loadBridge(htmlPath = GAME_HTML) {
  const ctx = {};
  vm.runInNewContext(scriptSource('bridge', htmlPath), ctx, { filename: 'index.html#bridge' });
  return ctx.SPE_BRIDGE;
}

/** 게임 엔진(SPE). 헤드리스로 한 판 둘 때 쓴다. */
export function loadEngine(htmlPath = GAME_HTML) {
  const ctx = {};
  vm.runInNewContext(scriptSource('engine', htmlPath), ctx, { filename: 'index.html#engine' });
  return ctx.SPE;
}

/** 화면 없이 한 판 두고(기준 정책) 네 칸 실습 일지 초안을 만든다. */
export function headlessJournal({ tier = 2, seed = 17, policy = 'informed', dx = null, date = '____', htmlPath = GAME_HTML } = {}) {
  const E = loadEngine(htmlPath);
  const B = loadBridge(htmlPath);
  const pol = policy === 'random' ? E.randomPolicy(E.mulberry32(seed)) : E.informedPolicy;
  const state = E.play({ tier, seed }, pol);
  const text = B.journalDraft({
    tierName: E.TIERS[state.tier].name, seed, date, log: state.log,
    students: state.students.map((s) => ({ type: s.type, typeLabel: E.TYPES[s.type].label, minSeen: s.minSeen })),
    score: E.score(state), helps: 0, dx, stationNames: E.STATIONS,
    signalLabels: { WHISTLE: E.SIGNALS.WHISTLE.label, FLAG: E.SIGNALS.FLAG.label }
  });
  return { text, state, score: E.score(state) };
}

function arg(argv, name, fallback) {
  const i = argv.indexOf(name);
  return i >= 0 && argv[i + 1] !== undefined ? argv[i + 1] : fallback;
}

function main(argv) {
  const [cmd, file] = argv;
  const base = arg(argv, '--base', DEFAULT_BASE);
  const readCase = (f) => {
    const c = JSON.parse(readFileSync(f, 'utf8'));
    return c.input || c;
  };
  if (cmd === 'prescribe' && file) {
    console.log(JSON.stringify(loadBridge().prescribe(readCase(file), { base }), null, 2));
  } else if (cmd === 'journal') {
    const tier = Number(arg(argv, '--tier', 2));
    const seed = Number(arg(argv, '--seed', 17));
    const policy = arg(argv, '--policy', 'informed');
    const caseFile = arg(argv, '--case', null);
    let dx = null;
    if (caseFile) {
      const B = loadBridge();
      const p = B.prescribe(readCase(caseFile));
      dx = B.readQuery('?' + p.gameQuery);
    }
    const today = new Date().toISOString().slice(0, 10);
    console.log(headlessJournal({ tier, seed, policy, dx, date: today }).text);
  } else {
    console.error('사용법: node bridge.mjs prescribe <case.json> [--base URL] | journal --tier 2 --seed 17 [--policy informed|random] [--case FILE]');
    process.exitCode = 2;
  }
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) main(process.argv.slice(2));
