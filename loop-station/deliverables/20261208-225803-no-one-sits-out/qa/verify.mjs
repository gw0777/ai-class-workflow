#!/usr/bin/env node
// Game-Anything 방식 6가지 검사를 이 게임에 맞게 자동으로 돌리고 qa/verification.json에 남긴다.
//   node qa/verify.mjs            (스크린샷은 qa/local/ — 커밋하지 않는 로컬 증거)
// 자동 결과는 입장 관문(entry gate)일 뿐이다. 사람 플레이 판정은 qa/acceptance.json에서 따로 받는다.
import { mkdirSync, writeFileSync, readFileSync } from 'node:fs';
import vm from 'node:vm';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';
import { GAME_HTML, buildDigest, loadEngine } from '../agents/engine-loader.mjs';
import { baselines, ablation, episode } from '../agents/run.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const LOCAL = path.join(HERE, 'local');
const URL0 = pathToFileURL(GAME_HTML).href;
const E = loadEngine();

const checks = [];
function record(id, title, pass, details, pendingHuman = null) {
  checks.push({ id, title, pass, details, ...(pendingHuman ? { human: { status: 'pending', needs: pendingHuman } } : {}) });
  console.log(`${pass ? 'PASS' : 'FAIL'} ${id} — ${title}`);
}

function loadPlaywright() {
  try { return createRequire(import.meta.url)('playwright'); } catch { return null; }
}

// 연출(모션)이 끝날 때까지 기다린다. 동작 줄이기·fast 모드에서는 바로 돌아온다.
async function waitIdle(page, timeout = 12000) {
  await page.waitForFunction(() => !window.__game.busy(), null, { timeout, polling: 100 });
}

// 이해하기 단계를 사람처럼 클릭해서 끝까지 간다. wrong=true면 카드·예측을 한 번씩 일부러 틀려 본다.
async function walkIntro(page, { wrong = false, stopAfter = Infinity } = {}) {
  const r = { steps: 0, kinds: {}, doSolved: 0, fails: [], predictFeedback: null, spotOnFail: null, completed: false };
  const seen = new Set();
  const mark = (st) => { if (!seen.has(st.i)) { seen.add(st.i); r.kinds[st.kind] = (r.kinds[st.kind] || 0) + 1; r.steps = seen.size; } };
  let wrongCard = wrong, wrongPredict = wrong;
  for (let guard = 0; guard < 120; guard++) {
    await waitIdle(page, 20000);
    const st = await page.evaluate(() => window.__game.intro());
    if (!st) { r.completed = true; break; }
    if (st.i > stopAfter) break;
    if (st.auto) { await page.waitForTimeout(200); continue; }
    mark(st);
    if (st.kind === 'predict' && st.choices) {
      await page.locator('#talkBtns .choice').nth(wrongPredict ? (st.answer + 1) % st.choices : st.answer).click();
      if (wrongPredict) {
        await page.waitForFunction(() => { const s = window.__game.intro(); return s && !s.auto; }, null, { timeout: 20000 });
        await waitIdle(page, 20000);
        r.predictFeedback = (await page.evaluate(() => window.__game.intro().text));
        wrongPredict = false;
      }
      continue;
    }
    if (st.kind === 'do' && !st.solved) {
      if (wrongCard && st.want[0].type === 'support') {
        wrongCard = false;
        await page.locator('.kid').nth(st.want[0].student).click();
        await page.click('.sbtn[data-sup="SHOW"]');
        await page.click('#endBtn');
        await waitIdle(page, 20000);
        await page.waitForTimeout(100);
        const after = await page.evaluate(() => ({ text: window.__game.intro().text, solved: window.__game.intro().solved, spot: document.querySelectorAll('.sbtn.spot').length }));
        r.fails.push(after.text); r.spotOnFail = after.spot; r.failNotSolved = !after.solved;
        continue;
      }
      for (const a of st.want) {
        if (a.type === 'support') { await page.locator('.kid').nth(a.student).click(); await page.click(`.sbtn[data-sup="${a.support}"]`); }
        else if (a.type === 'signal') await page.click(`.sbtn[data-sig="${a.signal}"]`);
        else await page.click('#endBtn');
      }
      await waitIdle(page, 20000);
      await page.waitForTimeout(100);
      if ((await page.evaluate(() => window.__game.intro())).solved) r.doSolved += 1;
      continue;
    }
    await page.click('#talkNext');
    await page.waitForTimeout(60);
  }
  return r;
}

async function browserChecks(pw) {
  mkdirSync(LOCAL, { recursive: true });
  const browser = await pw.chromium.launch();
  const out = { errors: [], shots: [], parity: [], layout: [], newcomer: {}, play: {} };
  const watch = (page, tag) => {
    page.on('console', (m) => { if (m.type() === 'error') out.errors.push(`${tag}: ${m.text()}`); });
    page.on('pageerror', (e) => out.errors.push(`${tag}: ${e.message}`));
  };

  // 1) 실제 입력으로 열고 → 이해하기(수석교사 AI)를 끝까지 → 고르고, 끝까지 두고, 다시 하기
  {
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
    watch(page, 'play');
    await page.goto(`${URL0}?tier=2&seed=17`);
    out.play.startVisible = await page.isVisible('#startOv.show');
    out.newcomer.goalText = (await page.textContent('#startOv .lead')).trim();
    out.newcomer.hook = (await page.textContent('#startOv .hook')).trim();
    out.newcomer.startButton = (await page.textContent('#goBtn')).trim();
    const t0 = Date.now();
    await page.click('#goBtn');
    out.newcomer.intro = await walkIntro(page, { wrong: false });
    out.newcomer.intro.ms = Date.now() - t0;
    out.newcomer.gameAfterIntro = await page.evaluate(() => window.__game.intro() === null && window.__game.observe().turn === 1 && window.__game.observe().students.length === 5);
    out.newcomer.hintAfterStart = await page.isVisible('#hint');
    out.newcomer.hintText = (await page.textContent('#hint')).trim();
    const firstHash = await page.evaluate(() => window.__game.hash());
    // 학생 → 지원 카드 → 다음 5분 (사람이 하는 클릭 그대로)
    await page.locator('.kid').nth(0).click();
    await page.locator('.sbtn[data-sup]:not([disabled])').first().click();
    out.newcomer.hintAfterSupport = (await page.textContent('#hint')).trim();
    await page.click('#endBtn');
    // 모션이 켜져 있으면 원인→결과 연출이 끝난 뒤에 기록·결과가 나온다
    await waitIdle(page);
    out.play.logAfterFirstTurn = await page.locator('#log li').count();
    out.newcomer.hintGoneAfterFirstTurn = !(await page.isVisible('#hint'));
    // 나머지는 정보 기반 정책으로 끝까지 (같은 엔진, 같은 창구)
    await page.evaluate(() => {
      const g = window.__game;
      let guard = 400;
      while (!g.observe().done && guard-- > 0) g.act(g.suggest());
    });
    await waitIdle(page);
    out.play.resultVisible = await page.isVisible('#endOv.show');
    out.play.resultScore = Number(await page.textContent('#endScore'));
    out.play.band = (await page.textContent('#endBand')).trim();
    await page.click('#againBtn');
    out.play.retryHash = await page.evaluate(() => window.__game.hash());
    out.play.retrySame = out.play.retryHash === firstHash;
    out.play.retrySkipsIntro = await page.evaluate(() => window.__game.intro() === null);
    await page.close();
  }

  // 1-b) 이해하기에서 틀려 보기: 처음 보는 사람에게는 건너뛰기가 없고, 틀리면 이유와 함께 다시 하게 한다
  {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    const page = await ctx.newPage();
    watch(page, 'intro-errors');
    await page.goto(`${URL0}?fast=1&tier=1&seed=3`);
    await page.click('#goBtn');
    out.introErrors = { skipHiddenFirstTime: !(await page.isVisible('#talkSkip')) };
    // '보기' 단계에서는 카드를 눌러도 수업이 움직이지 않는다 (먼저 이해)
    const h0 = await page.evaluate(() => window.__game.hash());
    await page.keyboard.press('n');
    out.introErrors.blockedBeforeUnderstanding = (await page.evaluate(() => window.__game.hash())) === h0;
    out.introErrors.walk = await walkIntro(page, { wrong: true, stopAfter: 7 });
    await page.evaluate(() => window.__game.start(1, 3));
    await ctx.close();
  }

  // 2) 브라우저 ↔ 헤드리스 동일성 (같은 시드·같은 행동)
  {
    const page = await browser.newPage();
    watch(page, 'parity');
    await page.goto(`${URL0}?fast=1&autostart=1&tier=1&seed=1`);
    for (const [tier, seed] of [[1, 17], [2, 17], [3, 17], [2, 100003], [3, 100042]]) {
      const node = episode({ tier, seed, policy: 'informed' });
      const browserHash = await page.evaluate(({ tier, seed, actions }) => {
        window.__game.start(tier, seed);
        actions.forEach((a) => window.__game.act(a));
        return window.__game.hash();
      }, { tier, seed, actions: node.actions });
      out.parity.push({ tier, seed, node: node.hash, browser: browserHash, same: node.hash === browserHash });
    }
    await page.close();
  }

  // 3) 화면: 데스크톱·휴대폰 × 라이트·다크 — 첫 화면, 공 사건이 있는 한복판, 결과
  const viewports = [['desktop', { width: 1280, height: 800 }], ['phone', { width: 390, height: 844 }]];
  for (const [vp, size] of viewports) {
    for (const scheme of ['light', 'dark']) {
      const ctx = await browser.newContext({ viewport: size, colorScheme: scheme, deviceScaleFactor: 1 });
      const page = await ctx.newPage();
      watch(page, `${vp}-${scheme}`);
      await page.goto(`${URL0}?fast=1&tier=2&seed=17`);
      const tag = `${vp}-${scheme}`;
      const shot = async (name) => { const f = path.join(LOCAL, `${tag}-${name}.png`); await page.screenshot({ path: f }); out.shots.push(path.relative(HERE, f)); };
      await shot('1-start');
      await page.click('#goBtn');
      await shot('2-intro');
      const introLayout = await page.evaluate(() => {
        const t = document.querySelector('#talk').getBoundingClientRect();
        return { talkVisible: t.height > 0, talkInView: t.bottom <= window.innerHeight + 1, hscroll: document.scrollingElement.scrollWidth > window.innerWidth + 1 };
      });
      await page.evaluate(() => window.__game.start(2, 17));
      // 공이 굴러오는 5분까지 진행 (정보 기반 정책으로 그 전까지 둔다)
      await page.evaluate(() => {
        const g = window.__game;
        let guard = 300;
        while (g.observe().hazardStation === null && !g.observe().done && guard-- > 0) g.act(g.suggest());
      });
      if (tag === 'desktop-light') {
        // 신호를 고르기 전: 수석교사 AI 머리 위에 '!' → 누르면 이 구역 학생이 알아챌 신호를 알려 준다
        out.coach = await page.evaluate(() => ({ bubble: document.querySelector('#coachBub').hidden ? '' : document.querySelector('#coachBub').textContent }));
        await page.click('#coach');
        out.coach.advice = (await page.textContent('#talkSr')).trim();
        await shot('2b-coach');
        await page.click('#talkNext');
        out.coach.closed = !(await page.isVisible('#talk'));
      }
      await page.evaluate(() => {
        const g = window.__game;
        let guard = 300;
        // 공이 굴러오는 5분: 끝내기 직전까지만 두고 멈춘다
        while (guard-- > 0) { const a = g.suggest(); if (a.type === 'end') break; g.act(a); }
        const hz = g.observe().hazardStation;
        const i = g.observe().students.findIndex((s) => s.station === hz);
        if (i >= 0) g.select(i);
      });
      if (tag === 'desktop-light') out.coach.bubbleAfterSignals = await page.evaluate(() => document.querySelector('#coachBub').hidden ? '' : document.querySelector('#coachBub').textContent);
      await shot('2-hazard');
      const layout = await page.evaluate(() => {
        const gym = document.querySelector('#gym').getBoundingClientRect();
        const ks = [...document.querySelectorAll('.kid')].map((k) => k.getBoundingClientRect());
        let overlaps = 0;
        for (let a = 0; a < ks.length; a++) for (let b = a + 1; b < ks.length; b++) {
          const A = ks[a], Bx = ks[b];
          const ix = Math.min(A.right, Bx.right) - Math.max(A.left, Bx.left);
          const iy = Math.min(A.bottom, Bx.bottom) - Math.max(A.top, Bx.top);
          if (ix > 6 && iy > 6) overlaps++;
        }
        const outside = ks.filter((r) => r.left < gym.left - 2 || r.right > gym.right + 2 || r.top < gym.top - 30 || r.bottom > gym.bottom + 2).length;
        const tooSmall = [...document.querySelectorAll('.kid, .sbtn, .btn')].filter((el) => {
          const r = el.getBoundingClientRect();
          return r.width > 0 && (r.height < 40 || r.width < 40);
        }).length;
        const unnamed = [...document.querySelectorAll('button')].filter((b) => !(b.getAttribute('aria-label') || b.textContent).trim()).length;
        const c = document.querySelector('#coach').getBoundingClientRect();
        const coachOverlaps = ks.filter((A) => Math.min(A.right, c.right) - Math.max(A.left, c.left) > 6 && Math.min(A.bottom, c.bottom) - Math.max(A.top, c.top) > 6).length;
        const coachInside = c.left >= gym.left - 2 && c.right <= gym.right + 2 && c.top >= gym.top - 24 && c.bottom <= gym.bottom + 2;
        return { overlaps, outside, tooSmall, unnamed, coachOverlaps, coachInside, hscroll: document.scrollingElement.scrollWidth > window.innerWidth + 1 };
      });
      out.layout.push({ tag, ...layout, intro: introLayout });
      await page.evaluate(() => { const g = window.__game; let guard = 300; while (!g.observe().done && guard-- > 0) g.act(g.suggest()); });
      await shot('3-result');
      await ctx.close();
    }
  }

  // 4) 동작 줄이기 환경: 몸짓 애니메이션도, 원인→결과 연출도 없이 바로 결과가 나온다
  {
    const ctx = await browser.newContext({ reducedMotion: 'reduce' });
    const page = await ctx.newPage();
    watch(page, 'reduced-motion');
    await page.goto(`${URL0}?tier=3&seed=5`);
    await page.click('#goBtn');
    out.reducedMotion = await page.evaluate(() => [...document.querySelectorAll('.kid .fig, .kid .px, .coach .px')].map((el) => getComputedStyle(el).animationName).filter((x) => x !== 'none').join(',') || 'none');
    out.reducedMotionIntro = await page.evaluate(() => ({ typed: document.querySelector('#talkText').textContent === document.querySelector('#talkSr').textContent, typing: document.querySelector('#talk').classList.contains('typing') }));
    await page.evaluate(() => window.__game.start(3, 5));
    await page.click('#endBtn');
    out.reducedMotionFx = await page.evaluate(() => ({
      motion: window.__game.motion(), busy: window.__game.busy(),
      fxNodes: document.querySelectorAll('#fx > *').length, log: document.querySelectorAll('#log li').length,
    }));
    await ctx.close();
  }

  // 5) 모션 그래픽: 원인→결과 연출이 실제로 돌고, 엔진 결과는 그대로다
  {
    const node = episode({ tier: 2, seed: 17, policy: 'informed' });
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
    watch(page, 'motion');
    await page.goto(`${URL0}?tier=2&seed=17`);
    await page.evaluate(() => window.__game.start(2, 17));
    const m = { motionOn: await page.evaluate(() => window.__game.motion()) };
    m.activityAnimations = await page.evaluate(() => {
      const names = new Set();
      document.querySelectorAll('.kid .fig, .kid .px, .kid .tball').forEach((el) => {
        getComputedStyle(el).animationName.split(',').map((x) => x.trim()).filter((x) => x && x !== 'none').forEach((x) => names.add(x));
      });
      return [...names].sort();
    });
    const turn = () => page.evaluate(() => window.__game.observe().turn);
    let i = 0;
    const playUntilEnd = async () => { // 다음 '끝내기' 직전까지 기록된 행동 그대로
      while (i < node.actions.length && node.actions[i].type !== 'end') {
        const a = node.actions[i++];
        await page.evaluate((x) => window.__game.act(x), a);
      }
    };
    // (가) 첫 5분: 실제 클릭 → 연출 중 → 저절로 끝남
    await playUntilEnd();
    await page.click('#endBtn'); i++;
    await page.waitForTimeout(500);
    m.first = await page.evaluate(() => ({
      busy: window.__game.busy(),
      fxNodes: document.querySelectorAll('#fx > *').length,
      endLabel: document.querySelector('#endBtn').textContent.trim(),
      hiddenWhilePlaying: document.body.classList.contains('playing'),
    }));
    const t0 = Date.now();
    await waitIdle(page);
    m.first.settleMs = Date.now() - t0 + 500;
    m.first.idleAfter = !(await page.evaluate(() => window.__game.busy()));
    m.first.fxClearedAfter = (await page.locator('#fx > *').count()) === 0;
    // (나) 공 사건이 있는 5분: 신호 → 멈춤/쿵 이 학생 몸에 보인다
    while (i < node.actions.length) {
      await playUntilEnd();
      if (i >= node.actions.length) break;
      const hz = await page.evaluate(() => window.__game.observe().hazardStation);
      await page.click('#endBtn'); i++;
      if (hz !== null && !m.hazard) {
        await page.waitForTimeout(1500);
        m.hazard = await page.evaluate(() => ({
          freezeOrBump: document.querySelectorAll('.kid.freeze, .kid.bump').length,
          labels: [...document.querySelectorAll('#fx .tag2')].map((t) => t.textContent),
          ballPath: document.querySelectorAll('#fx .rball').length,
        }));
        // (다) 연출 중에 '다음 5분'을 다시 누르면 건너뛰기만 하고 5분이 더 흐르지 않는다
        const before = await turn();
        await page.click('#endBtn');
        m.skip = { turnBefore: before, turnAfter: await turn(), busyAfter: await page.evaluate(() => window.__game.busy()) };
        m.skip.noExtraTurn = m.skip.turnAfter === before;
        break;
      }
      await waitIdle(page);
    }
    // (라) 나머지는 창구로 빠르게, 마지막 연출은 건너뛰기 → 브라우저 결과 = 헤드리스 결과
    while (i < node.actions.length) { const a = node.actions[i++]; await page.evaluate((x) => window.__game.act(x), a); }
    await page.evaluate(() => window.__game.skip());
    m.final = { browser: await page.evaluate(() => window.__game.hash()), node: node.hash };
    m.final.same = m.final.browser === m.final.node;
    m.final.resultVisible = await page.isVisible('#endOv.show');
    m.final.timelineCells = await page.locator('#endOv .tl .c').count();
    await page.screenshot({ path: path.join(LOCAL, 'motion-result.png') });
    out.shots.push('local/motion-result.png');
    // (마) 같은 수업에서 신호를 하나도 안 고르면: 공이 지나가며 학생이 '쿵' 하고 흔들린다
    await page.evaluate(() => window.__game.start(2, 17));
    for (const a of node.actions) {
      if (a.type === 'signal') continue;
      if (a.type === 'end') {
        const hz = await page.evaluate(() => window.__game.observe().hazardStation);
        if (hz !== null) break;
      }
      await page.evaluate((x) => { window.__game.act(x); window.__game.skip(); }, a);
    }
    await page.click('#endBtn');
    await page.waitForTimeout(1500);
    m.missed = await page.evaluate(() => ({
      bump: document.querySelectorAll('.kid.bump').length,
      labels: [...document.querySelectorAll('#fx .tag2')].map((t) => t.textContent),
    }));
    await page.screenshot({ path: path.join(LOCAL, 'motion-missed-signal.png') });
    out.shots.push('local/motion-missed-signal.png');
    await page.evaluate(() => window.__game.skip());
    out.motion = m;
    await page.close();
  }

  // 6) 실습 한 바퀴 연결: 진단 링크(또는 시작 화면 자가진단) → 시작 화면 안내 → 한 판 → 집중 규칙 결과 → 네 칸 실습 일지(복사·내려받기)
  {
    const bridgeSrc = readFileSync(GAME_HTML, 'utf8').match(/<script id="bridge">([\s\S]*?)<\/script>/)[1];
    const bctx = {};
    vm.runInNewContext(bridgeSrc, bctx);
    const B = bctx.SPE_BRIDGE;
    const Q = '?tier=2&seed=17&r=50&focus=K4,K5&type=AUT';
    const pl = {};
    for (const [tag, size, scheme] of [['desktop-light', { width: 1280, height: 800 }, 'light'], ['phone-dark', { width: 390, height: 844 }, 'dark']]) {
      const ctx = await browser.newContext({ viewport: size, colorScheme: scheme, deviceScaleFactor: 1, acceptDownloads: true });
      const page = await ctx.newPage();
      watch(page, `loop-${tag}`);
      await page.goto(`${URL0}${Q}&fast=1`);
      const r = {};
      r.startNote = await page.evaluate(() => { const n = document.querySelector('#dxNote'); return n.hidden ? '' : n.textContent; });
      r.startTier = await page.evaluate(() => document.querySelector('.tierbtn[aria-pressed="true"]').dataset.tier);
      const node = episode({ tier: 2, seed: 17, policy: 'informed' });
      r.hash = await page.evaluate((actions) => { window.__game.start(2, 17); actions.forEach((a) => window.__game.act(a)); return window.__game.hash(); }, node.actions);
      r.hashSame = r.hash === node.hash;
      await page.waitForSelector('#endOv.show', { timeout: 5000 });
      r.endFocus = await page.$$eval('#dxEndList li', (li) => li.map((x) => x.textContent));
      await page.click('#journalBtn');
      await page.waitForSelector('#journalOv.show', { timeout: 3000 });
      const text = await page.inputValue('#journalText');
      r.headers = ['## ① 옵션', '## ② 가설', '## ③ 액관해', '## ④ 지도'].map((h) => text.indexOf(h)).every((v, i, a) => v > 0 && (i === 0 || v > a[i - 1]));
      const date = (text.match(/날짜: (\d{4}-\d{2}-\d{2})/) || [])[1];
      const E2 = loadEngine();
      const st = E2.play({ tier: 2, seed: 17 }, E2.informedPolicy);
      const nodeText = B.journalDraft({
        tierName: E2.TIERS[2].name, seed: 17, date, log: st.log,
        students: st.students.map((s) => ({ type: s.type, typeLabel: E2.TYPES[s.type].label, minSeen: s.minSeen })),
        score: E2.score(st), helps: 0, dx: B.readQuery(Q), stationNames: E2.STATIONS,
        signalLabels: { WHISTLE: E2.SIGNALS.WHISTLE.label, FLAG: E2.SIGNALS.FLAG.label }
      });
      r.sameAsNode = text === nodeText;
      r.mentionsDx = /준비도: 50점 \(공동지도\) — 역량진단 연계/.test(text) && /집중 규칙: K4 자리 이동 예고, K5 정지 신호/.test(text);
      r.layout = await page.evaluate(() => {
        const sheet = document.querySelector('#journalOv .sheet').getBoundingClientRect();
        const btns = [...document.querySelectorAll('#journalOv .btn')].map((b) => b.getBoundingClientRect());
        const ta = document.querySelector('#journalText').getBoundingClientRect();
        return {
          hscroll: document.documentElement.scrollWidth > window.innerWidth + 1,
          tooSmall: btns.filter((b) => b.height < 40).length,
          outside: btns.filter((b) => b.left < sheet.left - 1 || b.right > sheet.right + 1).length,
          textareaVisible: ta.height > 120 && ta.width > 200
        };
      });
      await page.screenshot({ path: path.join(LOCAL, `${tag}-4-journal.png`) });
      out.shots.push(`local/${tag}-4-journal.png`);
      await page.click('#journalCopy');
      await page.waitForFunction(() => /복사했|복사하지 못했/.test(document.querySelector('#journalStatus').textContent), null, { timeout: 3000 }).catch(() => {});
      r.copyStatus = await page.textContent('#journalStatus');
      const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 5000 }), page.click('#journalSave')]);
      r.downloadName = dl.suggestedFilename();
      r.downloadSame = readFileSync(await dl.path(), 'utf8') === text + '\n';
      await page.keyboard.press('Escape');
      r.escClosed = !(await page.isVisible('#journalOv'));
      r.focusBack = await page.evaluate(() => document.activeElement && document.activeElement.id);
      // 진단 링크가 없으면 평소대로 (안내·집중 규칙 칸이 숨겨진다)
      await page.goto(`${URL0}?fast=1&tier=1&seed=3`);
      r.plainHidesDx = await page.evaluate(() => document.querySelector('#dxNote').hidden && window.__game.dx() === null);
      // 시작 화면 1분 자가진단: 화면에서 고른 값 → 같은 처방 함수 → 안내·추천 수업이 바뀐다 (외부 서비스 없음)
      const form = { understanding: '4', selfEfficacy: '3', safety: '3', communication: '2', experience: '1-2회', disabilityType: '자폐성장애' };
      await page.click('#selfDx summary');
      for (const [k, v] of Object.entries(form)) await page.selectOption(`#selfDxForm select[name="${k}"]`, v);
      r.selfDxLayout = await page.evaluate(() => {
        const sheet = document.querySelector('#startOv .sheet').getBoundingClientRect();
        const ctl = [...document.querySelectorAll('#selfDxForm select, #selfDxForm button')].map((e) => e.getBoundingClientRect());
        return { hscroll: document.documentElement.scrollWidth > window.innerWidth + 1, outside: ctl.filter((b) => b.left < sheet.left - 1 || b.right > sheet.right + 1).length, tooSmall: ctl.filter((b) => b.height < 34).length };
      });
      await page.screenshot({ path: path.join(LOCAL, `${tag}-5-selfdx.png`) });
      out.shots.push(`local/${tag}-5-selfdx.png`);
      await page.click('#selfDxBtn');
      const sd = await page.evaluate(() => ({ dx: window.__game.dx(), note: document.querySelector('#dxNote').hidden ? '' : document.querySelector('#dxNote').textContent, tier: document.querySelector('.tierbtn[aria-pressed="true"]').dataset.tier, closed: !document.querySelector('#selfDx').open }));
      const expectDx = B.readQuery('?' + B.prescribe(form).gameQuery);
      r.selfDx = { note: sd.note, tier: sd.tier, closed: sd.closed, same: JSON.stringify(sd.dx) === JSON.stringify(expectDx) };
      pl[tag] = r;
      await ctx.close();
    }
    // claude.ai 뷰어 안: 직접 내려받기는 막혀 있으므로 downloads 기능(claude.use)으로 저장한다.
    // 기능이 있으면 save()에 같은 파일 이름·내용이 가고, 없으면(null) 내려받기 버튼을 숨긴다.
    const viewer = {};
    for (const mode of ['granted', 'absent']) {
      const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1, acceptDownloads: true });
      await ctx.addInitScript((m) => {
        window.__saved = [];
        const ns = m === 'granted' ? Object.freeze({ save: (o) => { window.__saved.push({ filename: o.filename, data: o.data }); return Promise.resolve({ status: 'saved' }); } }) : null;
        window.claude = Object.freeze({ use: (name) => new Promise((res) => setTimeout(() => res(name === 'downloads' ? ns : null), 50)) });
      }, mode);
      const page = await ctx.newPage();
      watch(page, `loop-viewer-${mode}`);
      let blobDownloads = 0;
      page.on('download', () => { blobDownloads += 1; });
      await page.goto(`${URL0}${Q}&fast=1`);
      const node = episode({ tier: 2, seed: 17, policy: 'informed' });
      await page.evaluate((actions) => { window.__game.start(2, 17); actions.forEach((a) => window.__game.act(a)); }, node.actions);
      await page.waitForSelector('#endOv.show', { timeout: 5000 });
      await page.click('#journalBtn');
      await page.waitForSelector('#journalOv.show', { timeout: 3000 });
      await page.waitForTimeout(300);
      const text = await page.inputValue('#journalText');
      const v = { saveVisible: await page.isVisible('#journalSave') };
      if (v.saveVisible) {
        await page.click('#journalSave');
        await page.waitForFunction(() => /내려받았|내려받을 수 없|취소/.test(document.querySelector('#journalStatus').textContent), null, { timeout: 3000 }).catch(() => {});
      }
      v.status = await page.textContent('#journalStatus');
      v.saved = await page.evaluate(() => window.__saved);
      v.savedOk = v.saved.length === 1 && /^practicum-journal-\d{4}-\d{2}-\d{2}-tier2-seed17\.md$/.test(v.saved[0].filename) && v.saved[0].data === text + '\n';
      await page.waitForTimeout(300);
      v.blobDownloads = blobDownloads;
      viewer[mode] = v;
      await ctx.close();
    }
    pl.viewer = viewer;
    out.practicumLoop = pl;
  }

  await browser.close();
  return out;
}

const digest = buildDigest();
console.log(`candidate ${digest}`);

const base = baselines({ split: 'heldout', n: 100 });
const abl = ablation({ split: 'heldout', n: 100 });
writeFileSync(path.join(HERE, 'baselines.json'), JSON.stringify(base, null, 2) + '\n');
writeFileSync(path.join(HERE, 'ablation.json'), JSON.stringify(abl, null, 2) + '\n');

const pw = loadPlaywright();
let b = null;
if (pw) b = await browserChecks(pw);
else console.log('Playwright 없음: 브라우저 검사 건너뜀 (헤드리스 검사만 실행)');

// ① 열리고 플레이된다 — 모션 연출을 켠 채로, 연출이 게임 결과를 바꾸지 않는다
const mo = b && b.motion;
const plv = b && b.practicumLoop ? ['desktop-light', 'phone-dark'].map((k) => b.practicumLoop[k]).filter(Boolean) : [];
const vw = b && b.practicumLoop && b.practicumLoop.viewer;
const viewerOk = !!vw && vw.granted.saveVisible && vw.granted.savedOk && /내려받았습니다/.test(vw.granted.status) && vw.granted.blobDownloads === 0
  && !vw.absent.saveVisible && vw.absent.saved.length === 0 && vw.absent.blobDownloads === 0;
const loopOk = plv.length === 2 && plv.every((r) => /준비도 50점\(공동지도\)/.test(r.startNote) && /K4 자리 이동 예고, K5 정지 신호/.test(r.startNote) && r.startTier === '2'
  && r.hashSame && r.endFocus.length === 2 && r.headers && r.sameAsNode && r.mentionsDx && /복사했습니다/.test(r.copyStatus)
  && /^practicum-journal-\d{4}-\d{2}-\d{2}-tier2-seed17\.md$/.test(r.downloadName) && r.downloadSame && r.escClosed && r.focusBack === 'journalBtn' && r.plainHidesDx
  && r.selfDx.same && r.selfDx.tier === '2' && r.selfDx.closed && /준비도 50점\(공동지도\)/.test(r.selfDx.note) && /K4 자리 이동 예고, K5 정지 신호/.test(r.selfDx.note)
  && !r.selfDxLayout.hscroll && r.selfDxLayout.outside === 0 && r.selfDxLayout.tooSmall === 0) && viewerOk;
const motionOk = !!mo && mo.motionOn && mo.first.busy && mo.first.fxNodes > 0 && mo.first.idleAfter && mo.first.fxClearedAfter
  && ['f-throw', 'f-run', 'f-bal'].filter((n) => mo.activityAnimations.includes(n)).length >= 2
  && !!mo.hazard && mo.hazard.freezeOrBump > 0 && mo.hazard.ballPath === 1
  && !!mo.missed && mo.missed.bump > 0 && mo.missed.labels.includes('신호를 놓쳐 쿵!') && mo.missed.labels.includes('신호 없음')
  && !!mo.skip && mo.skip.noExtraTurn && !mo.skip.busyAfter
  && mo.final.same && mo.final.resultVisible && mo.final.timelineCells > 0
  && b.reducedMotion === 'none' && b.reducedMotionIntro && b.reducedMotionIntro.typed && !b.reducedMotionIntro.typing
  && b.reducedMotionFx && !b.reducedMotionFx.motion && !b.reducedMotionFx.busy && b.reducedMotionFx.fxNodes === 0 && b.reducedMotionFx.log > 0;
record('opens-and-plays', '열리고, 끝까지 두고, 다시 할 수 있다 (모션 연출·실습 일지 연결 포함)',
  !!b && b.errors.length === 0 && b.play.startVisible && b.play.logAfterFirstTurn > 0 && b.play.resultVisible && b.play.retrySame && b.play.retrySkipsIntro && motionOk && loopOk,
  b ? { consoleErrors: b.errors, ...b.play, motion: b.motion, reducedMotionFx: b.reducedMotionFx, practicumLoop: b.practicumLoop } : 'browser not run');

// ② 처음 보는 사람이 할 일을 안다: 수석교사 AI의 이해하기(보기→직접 해 보기)를 거쳐야 수업이 시작된다 (자동 대리 지표 — 사람 관찰은 대기)
const ie = b && b.introErrors;
const introOk = !!b && b.newcomer.intro.completed && b.newcomer.intro.doSolved === 3 && b.newcomer.gameAfterIntro
  && !!ie && ie.skipHiddenFirstTime && ie.blockedBeforeUnderstanding && ie.walk.failNotSolved && ie.walk.spotOnFail > 0
  && /정답은/.test(ie.walk.predictFeedback || '') && !!b.coach && b.coach.bubble === '!' && /공이 와요/.test(b.coach.advice) && b.coach.closed && b.coach.bubbleAfterSignals === '';
record('newcomer-knows', '처음 보는 사람이 수석교사 AI의 안내로 규칙을 보고 직접 해 본 뒤 수업을 시작한다 (자동 대리 지표)',
  !!b && !!b.newcomer.goalText && introOk && b.newcomer.hintAfterStart && b.newcomer.hintGoneAfterFirstTurn && b.layout.every((l) => l.unnamed === 0),
  b ? { ...b.newcomer, introErrors: b.introErrors, coach: b.coach } : 'browser not run',
  '처음 보는 실습생 1명이 5초 시점에 자기 할 일을 말하고, 1분 안에 첫 지원을 쓰는지 관찰');

// ③ 선택한 스타일로 보기 좋다 (자동: 겹침·넘침·터치 크기 / 사람: 시각 검토 대기)
record('looks-good', '데스크톱·휴대폰, 라이트·다크에서 깨지지 않는다 (자동 배치 검사)',
  !!b && b.layout.every((l) => l.overlaps === 0 && l.outside === 0 && l.tooSmall === 0 && !l.hscroll && l.coachOverlaps === 0 && l.coachInside && l.intro.talkVisible && l.intro.talkInView && !l.intro.hscroll)
    && plv.length === 2 && plv.every((r) => !r.layout.hscroll && r.layout.tooSmall === 0 && r.layout.outside === 0 && r.layout.textareaVisible),
  b ? { layout: b.layout, journalLayout: Object.fromEntries(Object.entries(b.practicumLoop || {}).map(([k, v]) => [k, v.layout])), screenshots: b.shots, reducedMotionAnimation: b.reducedMotion, reducedMotionIntro: b.reducedMotionIntro } : 'browser not run',
  '시각 검토자가 qa/local/ 스크린샷을 보고 판정');

// ④ 재미있고 공정하다: 정보 기반 > 무작위, 난도 상승
const tiers = ['tier1', 'tier2', 'tier3'];
const informedBeats = tiers.every((t) => base[t].informed.mean > base[t].random.mean + 30);
const ramps = base.tier1.informed.mean > base.tier2.informed.mean && base.tier2.informed.mean > base.tier3.informed.mean;
record('fun-and-fair', '규칙을 아는 플레이가 무작위보다 확실히 낫고, 수업이 갈수록 어려워진다',
  informedBeats && ramps,
  { split: base.split, means: Object.fromEntries(tiers.map((t) => [t, { random: base[t].random.mean, informed: base[t].informed.mean }])) },
  '실습생이 같은 시드를 1회차·5회차로 플레이한 점수 기록');

// ⑤ 기록된 규칙이 결과를 결정한다: 규칙을 섞으면 같은 행동의 결과가 바뀌고 점수가 무너진다
const ruleDecides = tiers.every((t) => abl[t].outcomeChangedRate === 1 && abl[t].sourcedRules.mean - abl[t].sameActionsAblatedRules.mean >= 30);
record('rules-decide', '결정 규칙을 섞으면(절제) 같은 시드·같은 행동의 결과가 달라진다',
  ruleDecides,
  Object.fromEntries(tiers.map((t) => [t, { sourced: abl[t].sourcedRules.mean, sameActionsAblated: abl[t].sameActionsAblatedRules.mean, informedUnderAblated: abl[t].informedUnderAblatedRules.mean, changedRate: abl[t].outcomeChangedRate }])));

// ⑥ 재현·학습 가능: 헤드리스 2회 동일 + 브라우저와 동일
const again = [[1, 17], [2, 17], [3, 17]].every(([tier, seed]) => episode({ tier, seed }).hash === episode({ tier, seed }).hash);
record('replays-and-trains', '같은 시드·같은 행동은 헤드리스 두 번, 브라우저와도 같은 결과',
  again && !!b && b.parity.every((p) => p.same),
  { headlessRepeat: again, parity: b ? b.parity : 'browser not run', legalActionMask: true, observationHidesRules: !/core|perceives/.test(JSON.stringify(E.observe(E.createGame({ tier: 3, seed: 1 })))) });

const report = {
  version: 1,
  candidate: { file: 'index.html', buildDigest: digest },
  ranAt: new Date().toISOString(),
  runner: `node ${process.version}${pw ? ', playwright chromium' : ''}`,
  checks,
  allAutomatedPassed: checks.every((c) => c.pass),
  note: '자동 결과는 입장 관문이다. 사람 판정(안정성·플레이·외관·반응 4등급, 시각 검토, 소유자 수락)은 qa/acceptance.json에서 pending 상태다.',
};
writeFileSync(path.join(HERE, 'verification.json'), JSON.stringify(report, null, 2) + '\n');
console.log(`\n${checks.filter((c) => c.pass).length}/${checks.length} automated checks passed → qa/verification.json`);
process.exit(report.allAutomatedPassed ? 0 : 1);
