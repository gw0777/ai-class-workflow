// index.html 안의 <script id="engine">을 그대로 읽어 Node에서 실행한다.
// 브라우저와 헤드리스가 같은 코드를 쓰므로 같은 시드·같은 행동이면 같은 결과가 나온다.
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

export const GAME_HTML = fileURLToPath(new URL('../index.html', import.meta.url));

/** index.html에서 엔진 스크립트 원문을 꺼낸다. */
export function engineSource(htmlPath = GAME_HTML) {
  const html = readFileSync(htmlPath, 'utf8');
  const m = html.match(/<script id="engine">([\s\S]*?)<\/script>/);
  if (!m) throw new Error(`engine script not found in ${htmlPath}`);
  return m[1];
}

/** 엔진을 현재 런타임에 올리고 SPE 객체를 돌려준다. */
export function loadEngine(htmlPath = GAME_HTML) {
  vm.runInThisContext(engineSource(htmlPath), { filename: 'index.html#engine' });
  if (!globalThis.SPE) throw new Error('SPE engine did not register');
  return globalThis.SPE;
}

/** 배포본 식별용: index.html 전체의 sha256. */
export function buildDigest(htmlPath = GAME_HTML) {
  return 'sha256:' + createHash('sha256').update(readFileSync(htmlPath)).digest('hex');
}
