/**
 * Voice <-> board sync (D-024).
 *
 * A step's narration is split into sentences and every action is attached to the sentence that talks about it
 * (shared keywords, in order; otherwise spread evenly). While playing:
 *   - the pen starts sentence k's drawings only when the voice reaches sentence k, and
 *   - the voice does not start sentence k+1 until sentence k's drawings are done (it waits, paused, if needed).
 * So the professor never talks about something that is not on the board yet, and never draws ahead of the talk.
 */
import type { LessonT } from '@/dsl/schema';

type Action = LessonT['steps'][number]['actions'][number];

const STOP = new Set(['this', 'that', 'with', 'from', 'into', 'have', 'here', 'there', 'then', 'than', 'they', 'what', 'when', 'which',
  'will', 'your', 'about', 'these', 'those', 'their', 'just', 'also', 'like', 'only', 'each', 'every', 'some', 'more', 'most', 'very',
  'hota', 'hoti', 'hote', 'karo', 'karte', 'karta', 'yahan', 'wahan', 'isko', 'usko', 'matlab', 'dekho', 'abhi', 'phir']);

const raw = (t: string) => t.replace(/[*!_`$\\{}()[\],.:;?"'’“”]/g, ' ').split(/\s+/).filter(Boolean);
const words = (t: string) => raw(t).map(w => w.toLowerCase());
/** Content words: 4+ letters, or acronyms like CPU / GPU / DFA; plural endings dropped. */
const keys = (t: string) => new Set(raw(t).filter(w => (w.length >= 4 || /^[A-Z0-9]{2,}$/.test(w)) && !STOP.has(w.toLowerCase()))
  .map(w => w.toLowerCase().replace(/(es|s)$/, '')));

/** Sentences of a narration, with the fraction of the spoken words at which each one ends. */
export function sentences(text: string): { text: string; end: number }[] {
  const parts = text.match(/[^.!?।]+[.!?।]+["')\]]*\s*|[^.!?।]+$/g)?.map(s => s.trim()).filter(Boolean) ?? [text];
  // very short pieces ("Yes." "Look.") ride with the next sentence
  const merged: string[] = [];
  for (const p of parts) {
    if (merged.length && words(merged[merged.length - 1]).length < 4) merged[merged.length - 1] += ' ' + p;
    else merged.push(p);
  }
  const total = Math.max(1, words(text).length);
  let acc = 0;
  return merged.map(s => { acc += words(s).length; return { text: s, end: Math.min(1, acc / total) }; });
}

/** Everything an action writes or names, as keywords. */
function actionKeys(a: Action): Set<string> {
  const out: string[] = [];
  const walk = (v: unknown, k = '') => {
    if (typeof v === 'string') { if (!['type', 'id', 'region', 'shape', 'direction', 'color', 'src'].includes(k)) out.push(v.replace(/[._]/g, ' ')); }
    else if (typeof v === 'number') out.push(String(v));
    else if (Array.isArray(v)) v.forEach(x => walk(x, k));
    else if (v && typeof v === 'object') Object.entries(v).forEach(([kk, x]) => walk(x, kk));
  };
  walk(a);
  return keys(out.join(' '));
}

/** Sentence index for each action: in order; the first sentence that shares most of the action's keywords
 *  (at least half of the best match), else spread evenly, a pointer (highlight, arrow) at most one sentence on. */
export function assign(actions: Action[], sents: { text: string }[]): number[] {
  const S = sents.length, N = actions.length;
  if (S <= 1) return actions.map(() => 0);
  const sk = sents.map(s => keys(s.text));
  let cur = 0;
  return actions.map((a, i) => {
    if (a.type === 'new_page' || a.type === 'heading') return cur;           // set the stage for what follows
    const ak = actionKeys(a);
    const score = sk.map((set, k) => (k < cur ? 0 : [...ak].filter(w => set.has(w)).length));
    const top = Math.max(...score);
    const spread = Math.min(S - 1, Math.floor((i * S) / N));
    if (top > 0) cur = score.findIndex(v => v > 0 && v >= top / 2);
    else cur = ak.size ? Math.max(cur, spread) : Math.min(Math.max(cur, spread), cur + 1);
    return cur;
  });
}

/** A one-shot latch: wait() resolves once open() has been called. */
export class Latch {
  private done = false; private waiters: (() => void)[] = [];
  open() { if (this.done) return; this.done = true; this.waiters.splice(0).forEach(f => f()); }
  wait(): Promise<void> { return this.done ? Promise.resolve() : new Promise(r => this.waiters.push(r)); }
  get isOpen() { return this.done; }
}

/** Where the voice must stop until the board catches up: at the end of sentence k, wait for its drawings. */
export interface Gate { at: number; wait: () => Promise<void>; pass: () => void }
