#!/usr/bin/env node
// 실습 한 바퀴 연결 — n8n 역량진단 → 맞춤 연습(「한 명도 빠짐없이」) → 네 칸 실습 일지
//
// 처방·일지 함수는 게임 index.html 안의 <script id="bridge">에 한 벌만 있다.
// 이 파일은 그 스크립트를 Node에서 읽어 CLI·n8n Code 노드 코드·테스트에 쓴다.
//
//   node bridge.mjs prescribe cases/case-mid.json [--base URL]   진단 → 게임 처방(JSON)
//   node bridge.mjs n8n-run   cases/case-mid.json [--base URL]   n8n 노드 코드 그대로: Competency Engine → 게임 링크 노드
//   node bridge.mjs n8n-snippet                                  n8n Code 노드에 붙일 코드 출력
//   node bridge.mjs journal --tier 2 --seed 17 [--policy informed|random] [--case FILE]
//                                                                 화면 없이 한 판 두고 네 칸 실습 일지 초안 출력
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

export const GAME_HTML = fileURLToPath(new URL('../../loop-station/deliverables/20261208-225803-no-one-sits-out/index.html', import.meta.url));
export const WORKFLOW = fileURLToPath(new URL('../n8n/ape-practicum-diagnosis.workflow.json', import.meta.url));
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

/** n8n 워크플로 export에서 노드의 jsCode를 꺼낸다 (예: 'Competency Engine (영역①②)'). */
export function workflowCode(nodeNamePrefix, path = WORKFLOW) {
  const wf = JSON.parse(readFileSync(path, 'utf8'));
  const node = wf.nodes.find((n) => n.name.startsWith(nodeNamePrefix));
  if (!node || !node.parameters || !node.parameters.jsCode) throw new Error(`code node "${nodeNamePrefix}" not found`);
  return node.parameters.jsCode;
}

/** n8n Code 노드(Run Once for Each Item)에 붙일 코드. bridge 스크립트 원문을 그대로 넣는다. */
export function n8nSnippet(htmlPath = GAME_HTML) {
  const src = scriptSource('bridge', htmlPath)
    .replace('})(typeof globalThis !== \'undefined\' ? globalThis : this);', '})(__bridge);');
  if (!src.includes('})(__bridge);')) throw new Error('bridge script tail changed; update n8nSnippet()');
  return [
    '// n8n Code 노드 「게임 처방 (영역③→⑤ 연습)」 — Mode: Run Once for Each Item',
    '// 놓는 자리: Competency Engine (영역①②) 바로 뒤. 출력에 practicumLoop(난도·집중 규칙·게임 링크)를 더한다.',
    '// 자동 생성 파일: node special-pe-practicum/practicum-loop/bridge.mjs n8n-snippet > special-pe-practicum/practicum-loop/n8n-game-link.code.js',
    '// 손으로 고치지 말 것 — 원본은 게임 index.html의 <script id="bridge">이다.',
    "const GAME_BASE = 'index.html'; // 게임을 올린 주소로 바꾼다 (예: https://…/index.html)",
    'const __bridge = {};',
    src.trim(),
    'return { ...$json, practicumLoop: __bridge.SPE_BRIDGE.prescribe($json, { base: GAME_BASE }) };',
    ''
  ].join('\n');
}

/** n8n Code 노드 하나를 Run Once for Each Item 방식으로 흉내 내 실행한다. */
export function runCodeNode(code, item) {
  const ctx = { $json: JSON.parse(JSON.stringify(item)) };
  return vm.runInNewContext(`(function () {\n${code}\n})()`, ctx, { filename: 'n8n-code-node.js' });
}

/** 폼 입력 → Competency Engine(워크플로 export의 실제 코드) → 게임 처방 노드. */
export function runN8nChain(formInput, { base = DEFAULT_BASE, htmlPath = GAME_HTML } = {}) {
  const engineOut = runCodeNode(workflowCode('Competency Engine'), formInput);
  const snippet = n8nSnippet(htmlPath).replace("const GAME_BASE = 'index.html';", `const GAME_BASE = ${JSON.stringify(base)};`);
  return runCodeNode(snippet, engineOut);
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
  } else if (cmd === 'n8n-run' && file) {
    const out = runN8nChain(readCase(file), { base });
    console.log(JSON.stringify({ readinessScore: out.readinessScore, gapsText: out.gapsText, disabilityNote: out.disabilityNote, practicumLoop: out.practicumLoop }, null, 2));
  } else if (cmd === 'n8n-snippet') {
    process.stdout.write(n8nSnippet());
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
    console.error('사용법: node bridge.mjs prescribe|n8n-run <case.json> [--base URL] | n8n-snippet | journal --tier 2 --seed 17 [--policy informed|random] [--case FILE]');
    process.exitCode = 2;
  }
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) main(process.argv.slice(2));
