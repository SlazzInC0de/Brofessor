import { Board } from './board';
import { Stop } from './clock';
import { Narrator, type Lang } from './narration';
import { sentences, assign, Latch, type Gate } from './sync';
import type { LessonT } from '@/dsl/schema';

export interface PlayerState {
  step: number; stepFrac: number; paused: boolean; started: boolean; done: boolean;
  ready: number;            // steps available (grows while a lesson is being generated)
  waiting: boolean;         // the class caught up with the generator and is waiting for the next step
  caption: string; captionWord: number; pages: { title: string; live: boolean; viewing: boolean }[];
}

/** Runs a lesson step by step: draws the step's actions while narrating it; jump/skip/pause aware. */
export class Player {
  board: Board;
  narrator: Narrator;
  lang: Lang;
  state: PlayerState = { step: -1, stepFrac: 0, paused: true, started: false, done: false, ready: 0, waiting: false, caption: '', captionWord: -1, pages: [] };
  private expected: number | null = null;
  private waiters = new Map<number, () => void>();
  private listeners = new Set<(s: PlayerState) => void>();
  private stepStart = 0; private stepEst = 6000; private elapsed = 0; private last = 0; private driven = 0;
  private raf = 0;
  private skipLatch = new Latch();

  constructor(svg: SVGSVGElement, public lesson: LessonT) {
    this.board = new Board(svg, lesson);
    this.state.ready = lesson.steps.length;
    this.narrator = new Narrator(lesson.id);
    this.lang = lesson.languages.includes('hinglish') ? 'hinglish' : 'english';
    this.narrator.onProgress = f => { this.driven = performance.now(); this.setWord(f); };
    this.board.onPages = () => this.emit({ pages: this.pageList() });
    const loop = (now: number) => {
      const dt = now - (this.last || now); this.last = now;
      const s = this.state;
      if (s.started && !s.paused && !s.done && s.step >= 0) {
        this.elapsed += dt * this.board.clock.speed;
        const af = this.narrator.audioFrac;
        const f = Math.min(0.97, af ?? this.elapsed / this.stepEst);
        if (Math.abs(f - s.stepFrac) > 0.01) this.emit({ stepFrac: f });
        if (now - this.driven > 1500) this.setWord(Math.min(1, this.elapsed / this.stepEst));
      }
      this.raf = requestAnimationFrame(loop);
    };
    this.raf = requestAnimationFrame(loop);
  }

  /** For streamed lessons: how many steps the plan promises. Lowered when generation stops early,
   *  so the class ends cleanly after the steps that did arrive instead of waiting forever. */
  setExpected(n: number) {
    this.expected = n;
    for (const [i, release] of [...this.waiters]) if (i >= n) { release(); this.waiters.delete(i); }
    if (this.state.waiting && this.lesson.steps.length >= n) this.emit({ waiting: false });
  }
  /** Append the next step that arrived from the generator (in order; a step already here is ignored). */
  addStep(step: LessonT['steps'][number]) {
    if (this.lesson.steps.some(s => s.id === step.id)) return;
    this.lesson.steps.push(step);
    const i = this.lesson.steps.length - 1;
    this.waiters.get(i)?.(); this.waiters.delete(i);
    this.emit({ ready: this.lesson.steps.length });
  }
  get total() { return this.expected ?? this.lesson.steps.length; }
  private stepReady(i: number) { return i < this.lesson.steps.length ? Promise.resolve() : new Promise<void>(r => this.waiters.set(i, r)); }

  subscribe(fn: (s: PlayerState) => void) { this.listeners.add(fn); fn(this.state); return () => this.listeners.delete(fn); }
  private emit(p: Partial<PlayerState>) { this.state = { ...this.state, ...p }; this.listeners.forEach(f => f(this.state)); }
  private pageList() { const b = this.board; return b.pages.map((p, i) => ({ title: p.title, live: i === b.cur, viewing: i === b.viewing })); }

  private words(t: string) { return t.split(/\s+/).filter(Boolean).length; }
  private setWord(f: number) { const n = this.words(this.state.caption); const i = Math.min(n - 1, Math.floor(f * n)); if (i !== this.state.captionWord) this.emit({ captionWord: i }); }

  narrationText(i: number) { const n = this.lesson.steps[i].narration; return this.lang === 'hinglish' && n.hi ? n.hi : n.en; }

  async preload() { await this.board.preload(); }

  /** Start (or jump) at step `from`. Earlier steps are redrawn instantly. */
  async play(from = 0) {
    const b = this.board, clock = b.clock;
    const token = ++clock.run;
    this.narrator.stop(); b.reset(); b.camera.locked = false; b.camera.full();
    clock.paused = false;
    this.emit({ started: true, paused: false, done: false, step: from, stepFrac: 0 });
    try {
      for (let i = 0; i < this.total; i++) {
        if (i >= this.lesson.steps.length) {
          this.emit({ waiting: true, caption: 'Writing the next step…', captionWord: -1 });
          await this.stepReady(i);
          if (token !== clock.run) throw new Stop();
          if (i >= this.lesson.steps.length) break;          // generation stopped: end with what arrived
          this.emit({ waiting: false });
        }
        const st = this.lesson.steps[i];
        const catchUp = i < from;
        clock.skipping = catchUp;
        if (!catchUp) {
          const text = this.narrationText(i);
          this.elapsed = 0; this.stepEst = Math.max(3500, text.length * 62); this.driven = 0;
          this.emit({ step: i, stepFrac: 0, caption: text, captionWord: -1 });
        }
        const text = this.narrationText(i);
        // sync (D-024): sentence k's drawings start when the voice reaches sentence k; the voice waits at the end
        // of sentence k until those drawings are done
        const sents = catchUp ? [{ text, end: 1 }] : sentences(text);
        const group = assign(st.actions, sents);
        const reached = sents.map(() => new Latch()), drawn = sents.map(() => new Latch());
        reached[0].open();
        const skip = this.skipLatch = new Latch();
        const gates: Gate[] = sents.slice(0, -1).map((s, k) => ({ at: s.end, wait: () => drawn[k].wait(), pass: () => reached[k + 1].open() }));
        const speech = catchUp ? Promise.resolve()
          : this.narrator.voiceOn
            ? this.narrator.speak(st.id, text, (this.lang === 'hinglish' && st.narration.hi_speech) || text, this.lang, clock.speed, gates)
            : this.silentNarration(sents, gates, text, token);
        const next = this.lesson.steps[i + 1];
        if (!catchUp && next) this.narrator.prefetch(next.id, this.lang);
        for (let k = 0; k < sents.length; k++) {
          if (!clock.skipping && !catchUp) await Promise.race([reached[k].wait(), skip.wait()]);
          if (token !== clock.run) throw new Stop();
          for (let j = 0; j < st.actions.length; j++) if (group[j] === k) await b.run(st.actions[j], token);
          drawn[k].open();
        }
        if (!clock.skipping) await speech; else this.narrator.stop();
        clock.skipping = false;
        if (!catchUp) { this.emit({ stepFrac: 1, captionWord: 9999 }); await clock.wait(450, token); }
      }
      b.camera.full();
      this.emit({ done: true, waiting: false, paused: true, step: this.lesson.steps.length - 1, stepFrac: 1, captionWord: 9999, pages: this.pageList() });
      clock.paused = true;
    } catch (e) { if (!(e instanceof Stop)) { console.error(e); throw e; } }
  }

  togglePause() {
    const c = this.board.clock;
    if (!this.state.started) { void this.play(0); return; }
    if (this.board.viewing !== this.board.cur) this.board.showPage(this.board.cur);
    c.paused = !c.paused;
    c.paused ? this.narrator.pause() : this.narrator.resume();
    this.emit({ paused: c.paused });
  }
  skip() { if (this.state.started && !this.state.done) { this.board.clock.skipping = true; this.narrator.stop(); this.skipLatch.open(); } }

  /** Voice off: the caption still moves sentence by sentence, and waits for the board like the voice does. */
  private async silentNarration(sents: { text: string; end: number }[], gates: Gate[], text: string, token: number) {
    const clock = this.board.clock, total = Math.max(2500, text.length * 55);
    let from = 0;
    try {
      for (let k = 0; k < sents.length; k++) {
        const to = sents[k].end, ms = Math.max(400, total * (to - from));
        await clock.tween(ms, f => this.setWord(from + (to - from) * f), token);
        from = to;
        if (k < gates.length) { await gates[k].wait(); gates[k].pass(); }
      }
    } catch { /* stopped */ }
  }
  setSpeed(s: number) { this.board.clock.speed = s; this.narrator.setRate(s); }
  setLang(l: Lang) { this.lang = l; }
  setFollow(on: boolean) { const c = this.board.camera; c.follow = on; c.zoom = matchMedia('(max-width:720px)').matches ? 2.1 : 1.6; if (!on) c.full(); }
  /** Use the API's neural voice (with word timings) when the server offers it. */
  setTtsApi(base: string | null) { this.narrator.api = base; }
  setVoice(on: boolean) { this.narrator.voiceOn = on; if (!on) this.narrator.stop(); }
  setVoiceId(id: string) { this.narrator.setVoiceId(id); }
  showPage(i: number) {
    this.board.showPage(i);
    if (i !== this.board.cur && !this.board.clock.paused && !this.state.done) { this.board.clock.paused = true; this.narrator.pause(); this.emit({ paused: true }); }
  }
  /** Doubts (D-025): circle the part of the lesson board an answer is about. Returns false if it is not on the live page. */
  mark(ref: string | null) {
    const b = this.board;
    this.unmark();
    if (!ref) return false;
    const id = ref.split('.')[0], e = b.entities.get(id);
    if (!e || !b.pages[b.cur]?.layers.g.contains(e.g)) return false;
    let p; try { p = b.resolve(ref); } catch { return false; }
    if (b.viewing !== b.cur) b.showPage(b.cur);
    const rx = p.box ? p.box.w / 2 + 18 : (p.r ?? 26) + 16, ry = p.box ? p.box.h / 2 + 14 : (p.r ?? 26) + 12;
    const NS = 'http://www.w3.org/2000/svg';
    const g = document.createElementNS(NS, 'g'); g.setAttribute('class', 'doubt-mark');
    const path = document.createElementNS(NS, 'path');
    // a hand-drawn loop: slightly more than one turn, not a perfect ellipse
    const pts: string[] = [];
    for (let k = 0; k <= 44; k++) { const t = -0.4 + k / 44 * (Math.PI * 2 + 0.6), w = 1 + 0.05 * Math.sin(k * 0.9); pts.push(`${(p.x + Math.cos(t) * rx * w).toFixed(1)},${(p.y + Math.sin(t) * ry * w).toFixed(1)}`); }
    path.setAttribute('d', 'M' + pts.join(' L')); path.setAttribute('pathLength', '1');
    g.appendChild(path); b.pages[b.cur].layers.g.appendChild(g);
    b.camera.target(p.x, p.y);
    return true;
  }
  unmark() { this.board.svg.querySelectorAll('.doubt-mark').forEach(n => n.remove()); }

  private flowText(id: string, key: string) {
    for (const st of this.lesson.steps) for (const a of st.actions)
      if (a.type === 'flowchart' && a.id === id) { const n = a.nodes.find(n => n.id === key); if (n) return `"${n.text}"`; }
    return partLabel('flowchart', key);
  }

  /** Point-and-ask: the referenceable thing under a screen point on the live page (smallest match wins). */
  pick(clientX: number, clientY: number): { ref: string; label: string } | null {
    const b = this.board, page = b.pages[b.cur]?.layers.g;
    const m = b.svg.getScreenCTM(); if (!m || !page || b.viewing !== b.cur) return null;
    const pt = new DOMPoint(clientX, clientY).matrixTransform(m.inverse()), x = pt.x, y = pt.y;
    let best: { ref: string; label: string; d: number } | null = null;
    for (const [id, e] of b.entities) {
      if (!page.contains(e.g)) continue;
      const kind = e.g.getAttribute('class') ?? '';
      for (const [key, p] of Object.entries(e.parts)) {
        let d: number;
        if (p.box) d = x >= p.box.x - 6 && x <= p.box.x + p.box.w + 6 && y >= p.box.y - 6 && y <= p.box.y + p.box.h + 6 ? 0 : Infinity;
        else { const r = Math.hypot(x - p.x, y - p.y); d = r <= (p.r ?? 16) + 12 ? r / 100 : Infinity; }
        if (d < (best?.d ?? Infinity)) best = { ref: `${id}.${key}`, label: kind === 'flowchart' ? this.flowText(id, key) : partLabel(kind, key), d };
      }
      const bx = e.box, inside = x >= bx.x - 4 && x <= bx.x + bx.w + 4 && y >= bx.y - 4 && y <= bx.y + bx.h + 4;
      if (inside) { const area = 1 + bx.w * bx.h / 1e5; if (area < (best?.d ?? Infinity)) best = { ref: id, label: KIND[kind] ?? 'this part of the board', d: area }; }
    }
    return best ? { ref: best.ref, label: best.label } : null;
  }
  /** Each page of the board as a standalone SVG (for the printed notes). */
  snapshots(): string[] {
    const b = this.board, defs = b.svg.querySelector('defs')?.outerHTML ?? '';
    return b.pages.map(pg => {
      const g = pg.layers.g.cloneNode(true) as SVGGElement;
      g.style.display = ''; g.querySelectorAll('.doubt-mark,.hits').forEach(n => n.remove());
      return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 1000">${defs}${g.outerHTML}</svg>`;
    });
  }
  /** Was the class playing? Pause it for a doubt and say so. */
  holdForDoubt() {
    const s = this.state, playing = s.started && !s.paused && !s.done;
    if (playing) this.togglePause();
    return playing;
  }
  destroy() { cancelAnimationFrame(this.raf); this.board.clock.run++; this.narrator.stop(); this.board.destroy(); }
}

const KIND: Record<string, string> = {
  tree: 'the tree', array: 'the array', table: 'the table', flowchart: 'the flowchart', automaton: 'the automaton',
  turtle: 'the figure', figure: 'the figure', note: 'this note',
};

/** A human name for a part reference, shown in the doubt chat ("node 35", "row 2, column 1"). */
export function partLabel(kind: string, key: string): string {
  if (kind === 'tree') return `node ${key}`;
  if (kind === 'array') return `cell ${key}`;
  if (kind === 'table') {
    const rc = key.match(/^r(\d+)c(\d+)$/); if (rc) return `row ${+rc[1] + 1}, column ${+rc[2] + 1}`;
    const r = key.match(/^r(\d+)$/); if (r) return `row ${+r[1] + 1}`;
    const h = key.match(/^h(\d+)$/); if (h) return `column ${+h[1] + 1} header`;
  }
  if (kind === 'automaton') return key.includes('>') ? `transition ${key.replace('>', ' → ')}` : `state ${key}`;
  if (kind === 'turtle') return `vertex ${key.replace(/^v/, '')}`;
  if (kind === 'flowchart') return `step "${key}"`;
  return key.replace(/[_-]+/g, ' ');
}
