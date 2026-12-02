/**
 * Speech for a step. In order of preference:
 *   1. neural voice from the Brofessor API (/api/tts), with word timings for exact karaoke captions
 *   2. pre-generated files in /audio/<lesson>/<lang>/<step>.mp3
 *   3. the best browser voice
 */
import type { Gate } from './sync';

export type Lang = 'english' | 'hinglish';
interface Word { w: string; t: number; d: number }
interface Info { url: string; words: Word[]; duration_ms: number }

const score = (v: SpeechSynthesisVoice) => {
  const n = v.name.toLowerCase();
  return (n.includes('natural') || n.includes('online') ? 3 : 0) + (n.includes('google') ? 2 : 0) + (v.localService ? 0 : 1);
};
function pickVoice(code: string) {
  const all = speechSynthesis.getVoices();
  const exact = all.filter(v => v.lang?.replace('_', '-') === code);
  const pool = exact.length ? exact : all.filter(v => v.lang?.startsWith(code.split('-')[0]));
  return pool.sort((a, b) => score(b) - score(a))[0] ?? null;
}

export class Narrator {
  voiceOn = true;
  /** Base URL of the Brofessor API when it can make narration audio; null = browser voice only. */
  api: string | null = null;
  /** Voice chosen in the voice menu ("edge:hi-IN-MadhurNeural", "gemini:Kore"...); '' = server default. */
  private voiceId = '';
  private fails: Record<string, number> = {};
  private audio: HTMLAudioElement | null = null;
  private resolveCur: (() => void) | null = null;
  private noAudio: Record<string, boolean> = {};
  private apiDead: Record<string, boolean> = {};
  private infos = new Map<string, Promise<Info | null>>();
  private preloaded = new Map<string, HTMLAudioElement>();
  private run = 0;
  private paused = false;
  private held = false;           // stopped at a gate, waiting for the board to catch up
  private rate = 1;
  /** Progress through the spoken words, 0..1 (word-accurate when timings are known). */
  onProgress: (frac: number) => void = () => {};

  constructor(private lessonId: string) { if (typeof speechSynthesis !== 'undefined') speechSynthesis.getVoices(); }

  stop() {
    this.run++; this.held = false;
    if (this.audio) { this.audio.onended = this.audio.onerror = this.audio.ontimeupdate = null; this.audio.pause(); this.audio = null; }
    if (typeof speechSynthesis !== 'undefined') speechSynthesis.cancel();
    const r = this.resolveCur; this.resolveCur = null; r?.();
  }
  pause() { this.paused = true; if (this.audio) this.audio.pause(); else if (typeof speechSynthesis !== 'undefined') speechSynthesis.pause(); }
  resume() {
    this.paused = false;
    if (this.held) return;                                   // the gate resumes it once the drawing is done
    if (this.audio) this.audio.play().catch(() => {}); else if (typeof speechSynthesis !== 'undefined') speechSynthesis.resume();
  }
  setRate(r: number) { this.rate = r; if (this.audio) this.audio.playbackRate = r; }
  get audioFrac() { return this.audio && this.audio.duration ? this.audio.currentTime / this.audio.duration : null; }

  /** Switch voice: cached infos/audio belong to the old voice, and a voice that failed before gets a fresh chance. */
  setVoiceId(v: string) {
    if (v === this.voiceId) return;
    this.voiceId = v; this.infos.clear(); this.preloaded.clear(); this.apiDead = {}; this.fails = {};
  }

  private info(key: string, lang: Lang): Promise<Info | null> {
    const id = `${lang}/${this.voiceId}/${key}`;
    if (!this.api || this.apiDead[lang]) return Promise.resolve(null);
    let p = this.infos.get(id);
    if (!p) {
      const ctl = new AbortController(); const timer = setTimeout(() => ctl.abort(), 45000);
      const q = this.voiceId ? `?voice=${encodeURIComponent(this.voiceId)}` : '';
      p = fetch(`${this.api}/api/tts/${encodeURIComponent(this.lessonId)}/${lang}/${encodeURIComponent(key)}${q}`, { signal: ctl.signal })
        .then(r => (r.ok ? r.json() as Promise<Info> : null))
        .catch(() => null)
        .then(j => {
          clearTimeout(timer);
          if (!j) {
            this.infos.delete(id);
            // one slow or failed step is not a dead server: only give up on it after 3 failures in a row
            if ((this.fails[lang] = (this.fails[lang] ?? 0) + 1) >= 3) this.apiDead[lang] = true;
          } else this.fails[lang] = 0;
          return j;
        });
      this.infos.set(id, p);
    }
    return p;
  }

  /** Ask the server for the next step's audio while this one plays, so there is no gap. */
  prefetch(key: string, lang: Lang) {
    if (!this.voiceOn) return;
    void this.info(key, lang).then(i => {
      if (!i || this.preloaded.has(i.url)) return;
      const a = new Audio(this.api + i.url); a.preload = 'auto'; this.preloaded.set(i.url, a);
    });
  }

  /** Resolves when the step's narration finishes (or is stopped). At each gate the voice holds until the board catches up. */
  speak(key: string, display: string, speech: string, lang: Lang, rate: number, gates: Gate[] = []): Promise<void> {
    this.stop();
    this.rate = rate; this.held = false;
    if (!this.voiceOn) return Promise.resolve();
    const run = this.run;
    let gi = 0;                                              // next gate (shared by every fallback path)
    return new Promise<void>(res0 => {
      const alive = () => run === this.run;
      // whatever ends the speech, the remaining gates still have to open in order (the board waits on them)
      const res = () => {
        const rest = async () => {
          while (gi < gates.length && alive()) { await gates[gi].wait(); if (!alive()) break; gates[gi].pass(); gi++; }
          res0();
        };
        void rest();
      };
      this.resolveCur = res0;

      const viaBrowser = () => {
        if (!alive()) return;
        if (typeof speechSynthesis === 'undefined') return res();
        let text = display, v: SpeechSynthesisVoice | null;
        if (lang === 'english') v = pickVoice('en-IN') || pickVoice('en-US');
        else { v = pickVoice('hi-IN'); if (v) text = speech; else v = pickVoice('en-IN'); }
        // cut the text at the gates (fractions of its words) and speak piece by piece, waiting at each gate
        const ws = text.split(/\s+/).filter(Boolean);
        const cuts = gates.slice(gi).map(g => Math.round(g.at * ws.length));
        const pieces: string[] = []; let from = 0;
        for (const c of [...cuts, ws.length]) { pieces.push(ws.slice(from, Math.max(from, c)).join(' ')); from = Math.max(from, c); }
        let done = 0;
        const sayPiece = (i: number) => {
          if (!alive()) return;
          if (i >= pieces.length) return res();
          const piece = pieces[i];
          const next = async () => {
            done += piece.split(/\s+/).filter(Boolean).length;
            if (i < pieces.length - 1 && gi < gates.length) {
              this.held = true; await gates[gi].wait(); this.held = false;
              if (!alive()) return; gates[gi].pass(); gi++;
            }
            sayPiece(i + 1);
          };
          if (!piece.trim()) { void next(); return; }
          const u = new SpeechSynthesisUtterance(piece);
          if (v) { u.voice = v; u.lang = v.lang; }
          u.rate = Math.min(1.6, 0.95 * this.rate);
          const timer = setTimeout(() => void next(), piece.length * 120 / this.rate + 3000);
          let ended = false;
          u.onend = u.onerror = () => { if (ended) return; ended = true; clearTimeout(timer); void next(); };
          u.onboundary = e => this.onProgress((done + piece.slice(0, e.charIndex).split(/\s+/).filter(Boolean).length) / Math.max(1, ws.length));
          speechSynthesis.speak(u);
        };
        sayPiece(0);
      };

      const play = (src: string, words: Word[] | null, onFail: () => void, reuse?: HTMLAudioElement) => {
        if (!alive()) return;
        const a = reuse ?? new Audio(src);
        a.currentTime = 0; a.playbackRate = this.rate; this.audio = a;
        let k = 0;
        a.ontimeupdate = () => {
          if (words && words.length) {
            const t = a.currentTime * 1000;
            while (k + 1 < words.length && words[k + 1].t <= t) k++;
            if (k > 0 && words[k].t > t) k = 0;
            this.onProgress(t < words[0].t ? 0 : (k + 0.5) / words.length);
          } else if (a.duration) this.onProgress(a.currentTime / a.duration);
        };
        // gate times in seconds: from word timings when known, else a share of the audio length
        const gateT = (at: number) => {
          if (words && words.length) { const w = words[Math.max(0, Math.min(words.length - 1, Math.ceil(at * words.length) - 1))]; return (w.t + w.d) / 1000 + 0.05; }
          return a.duration && isFinite(a.duration) ? at * a.duration : Infinity;
        };
        const watch = () => {
          if (!alive() || this.audio !== a) return;
          if (!this.held && gi < gates.length && a.currentTime >= gateT(gates[gi].at)) {
            const g = gates[gi];
            this.held = true; a.pause();
            void g.wait().then(() => {
              if (!alive() || this.audio !== a) return;
              g.pass(); gi++; this.held = false;
              if (!this.paused) a.play().catch(() => {});
              requestAnimationFrame(watch);
            });
            return;
          }
          requestAnimationFrame(watch);
        };
        a.onended = () => { this.audio = null; this.held = false; this.onProgress(1); res(); };
        a.onerror = () => { this.audio = null; this.held = false; onFail(); };
        if (!this.paused) a.play().catch(() => { this.audio = null; onFail(); });
        requestAnimationFrame(watch);
      };

      const viaFile = () => {
        if (!alive()) return;
        if (this.noAudio[lang]) return viaBrowser();
        play(`/audio/${this.lessonId}/${lang}/${key}.mp3`, null, () => { this.noAudio[lang] = true; viaBrowser(); });
      };

      if (!this.api || this.apiDead[lang]) return viaFile();
      void this.info(key, lang).then(i => {
        if (!alive()) return;
        if (!i) return viaFile();
        const url = this.api + i.url;
        play(url, i.words, () => viaFile(), this.preloaded.get(i.url));
        this.preloaded.delete(i.url);
      });
    });
  }
}
