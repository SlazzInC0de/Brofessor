// Browser regression checks (Phase 7). Run through run.sh, which starts the servers for each scenario.
// node harden.js <scenario>   scenarios: stopped | cached | stale | doubt | point
const { chromium } = require('playwright');
const OUT = __dirname + '/shots/';
require('fs').mkdirSync(OUT, { recursive: true });
const WEB = process.env.WEB || 'http://localhost:4321';
const scen = process.argv[2];
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
  const errs = [], out = { scen };
  p.on('pageerror', e => errs.push(e.message));
  p.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) errs.push(m.text()); });
  const play = async () => { await p.click('.icon-btn[aria-label="Mute voice"]'); await p.click('.start-btn'); };
  const runToEnd = async () => {
    const seen = new Set();
    for (let i = 0; i < 120 && !(await p.$('.end')); i++) {
      const t = (await p.textContent('.step-name').catch(() => '')) || ''; const m = t.match(/^(\d+)\/(\d+)/); if (m) seen.add(t.split(' ')[0]);
      await p.keyboard.press('ArrowRight'); await p.waitForTimeout(250);
    }
    return [...seen];
  };

  if (scen === 'stopped') {
    await p.goto(WEB + '/lesson/?topic=Binary%20search%20tree%20insertion&level=Standard&lang=english');
    await p.waitForSelector('.gen-stopped', { timeout: 30000 });
    out.banner = (await p.textContent('.gen-stopped span')).slice(0, 80);
    out.startEnabled = !(await p.$eval('.start-btn', e => e.disabled));
    await p.screenshot({ path: OUT + 'h-stopped.png' });
    await play();
    out.stepsSeen = await runToEnd();
    out.ended = !!(await p.$('.end'));
    out.retryButton = !!(await p.$('.gen-stopped button:has-text("Try again")'));
  }
  if (scen === 'cached') {
    const url = WEB + '/lesson/?topic=Binary%20search%20tree%20insertion&level=Standard&lang=english';
    await p.goto(url); await p.waitForFunction(() => document.querySelectorAll('.seg:not(.pending)').length === 6, null, { timeout: 30000 });
    await p.goto(url);                                   // second visit: cached, everything arrives in one burst
    await p.waitForSelector('.start-btn:not([disabled])');
    await p.waitForTimeout(600);
    out.segments = await p.$$eval('.seg', n => n.length);
    out.outline = await p.$$eval('.outline li', n => n.length);
    await play();
    out.stepsSeen = await runToEnd();
    out.transcriptItems = await (async () => { await p.click('text=Open transcript'); return p.$$eval('.tr-list li', n => n.length); })();
  }
  if (scen === 'stale') {
    await p.goto(WEB + '/lesson/?id=bst-insertion');
    await p.waitForSelector('.start-btn:not([disabled])'); await play();
    await p.waitForFunction(() => (document.querySelector('.step-name')?.textContent || '').startsWith('2/'), null, { timeout: 30000 });
    await p.keyboard.press('KeyD'); await p.waitForSelector('.side-panel.doubt');
    await p.fill('.ask textarea', 'Why does 35 go left?'); await p.keyboard.press('Enter');
    await p.waitForSelector('.thinking');
    await p.click('.side-close');                       // close before the answer arrives (the model takes ~2 s)
    await p.waitForTimeout(3500);
    out.marksAfterClose = await p.$$eval('.doubt-mark', n => n.length);
    out.sheetAfterClose = await p.$eval('.board.doubt-sheet', e => e.classList.contains('on'));
    out.playing = await p.getAttribute('.ctl.play', 'aria-label');
    // now ask, then jump to another step while it is thinking
    await p.keyboard.press('KeyD'); await p.fill('.ask textarea', 'And why right of 30?'); await p.keyboard.press('Enter');
    await p.waitForSelector('.thinking');
    await p.click('.seg >> nth=4');                     // jump chapters
    await p.waitForTimeout(3500);
    out.marksAfterJump = await p.$$eval('.doubt-mark', n => n.length);
    out.sheetAfterJump = await p.$eval('.board.doubt-sheet', e => e.classList.contains('on'));
    // a normal doubt still works
    await p.keyboard.press('KeyD'); await p.fill('.ask textarea', 'Why left?'); await p.keyboard.press('Enter');
    await p.waitForSelector('.resolve', { timeout: 15000 }); await p.waitForTimeout(500);
    out.normalSheet = await p.$eval('.board.doubt-sheet', e => e.classList.contains('on'));
  }
  if (scen === 'doubt') {
    await p.goto(WEB + '/lesson/?id=bst-insertion');
    await p.waitForSelector('.start-btn:not([disabled])'); await play();
    await p.waitForFunction(() => (document.querySelector('.step-name')?.textContent || '').startsWith('2/'), null, { timeout: 30000 });
    await p.keyboard.press('KeyD'); await p.waitForSelector('.side-panel.doubt');
    out.pausedOnOpen = await p.getAttribute('.ctl.play', 'aria-label');
    await p.fill('.ask textarea', 'Why does 35 go to the left of 50?'); await p.keyboard.press('Enter');
    await p.waitForSelector('.resolve', { timeout: 15000 }); await p.waitForTimeout(1500);
    out.marked = await p.$$eval('.doubt-mark', n => n.length);
    out.sheetOn = await p.$eval('.board.doubt-sheet', e => e.classList.contains('on'));
    await p.click('.resolve .primary'); await p.waitForTimeout(400);
    out.resumed = await p.getAttribute('.ctl.play', 'aria-label');
    out.marksAfter = await p.$$eval('.doubt-mark', n => n.length);
    await runToEnd(); await p.waitForSelector('.end');
    out.recap = await p.$$eval('.recap-card', n => n.length);
  }
  if (scen === 'point') {
    const bodies = [];
    p.on('request', r => { if (r.url().endsWith('/api/doubt')) bodies.push(JSON.parse(r.postData() || '{}')); });
    await p.goto(WEB + '/lesson/?id=bst-insertion');
    await p.waitForSelector('.start-btn:not([disabled])'); await play();
    await p.waitForFunction(() => (document.querySelector('.step-name')?.textContent || '').startsWith('2/'), null, { timeout: 30000 });
    await p.waitForTimeout(800);
    // sweep the board with the mouse until the hover tag names a tree node
    const box = await p.$eval('svg.board:not(.doubt-sheet)', e => { const r = e.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; });
    let target = null;
    for (let gy = 0.12; gy < 0.6 && !target; gy += 0.025) for (let gx = 0.03; gx < 0.5 && !target; gx += 0.012) {
      const x = box.x + box.w * gx, y = box.y + box.h * gy;
      await p.mouse.move(x, y); await p.waitForTimeout(16);
      const t = await p.$eval('.pick-tag', e => e.textContent).catch(() => null);
      if (t && /node \d+/.test(t)) target = { x, y, t };
    }
    out.hoverTag = target?.t;
    if (target) {
      await p.mouse.click(target.x, target.y);
      await p.waitForSelector('.side-panel.doubt');
      out.paused = await p.getAttribute('.ctl.play', 'aria-label');
      out.circled = await p.$$eval('.doubt-mark', n => n.length);
      out.prompt = await p.textContent('.chat-empty p');
      await p.click('.chat-empty .chips button >> nth=0');
      await p.waitForSelector('.resolve', { timeout: 15000 });
      out.about = await p.textContent('.msg.me .about');
      out.sentFocus = bodies[0]?.focus;
      await p.screenshot({ path: OUT + 'point.png' });
    }
  }
  out.errs = errs;
  console.log(JSON.stringify(out));
  await b.close();
  const expect = {
    stopped: o => o.startEnabled && o.ended && o.retryButton && o.stepsSeen.length === 2 && /stopped after 2 of 6/.test(o.banner),
    cached: o => o.segments === 6 && o.outline === 6 && o.transcriptItems === 6 && o.stepsSeen.length === 6,
    stale: o => o.marksAfterClose === 0 && !o.sheetAfterClose && o.marksAfterJump === 0 && !o.sheetAfterJump && o.normalSheet,
    point: o => /node \d+/.test(o.hoverTag || '') && o.paused === 'Play' && o.circled === 1 && /node \d+/.test(o.prompt) && /^About node \d+$/.test(o.about) && /^t1\.\d+$/.test(o.sentFocus || ''),
    doubt: o => o.pausedOnOpen === 'Play' && o.marked === 1 && o.sheetOn && o.resumed === 'Pause' && o.marksAfter === 0 && o.recap === 1,
  }[scen];
  if (!expect || !expect(out) || errs.length) { console.error('FAIL', scen); process.exit(1); }
  console.log('PASS', scen);
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
