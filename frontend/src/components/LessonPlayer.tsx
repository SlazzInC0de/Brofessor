'use client';
import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { Handwritten } from './Handwritten';
import { Lesson, Step, type LessonT, type ActionT } from '@/dsl/schema';
import { API_URL } from '@/lib/api';
import { Player, type PlayerState } from '@/board/engine/player';
import { Board } from '@/board/engine/board';
import * as I from './Icons';
import { VoicePicker } from './VoicePicker';
import { DoubtChat, Rich, type Doubt } from './DoubtChat';

const SPEEDS = [0.9, 1, 1.25, 1.5, 2];
const PACE: Record<string, number> = { Basics: 0.9, Standard: 1, 'Quick revision': 1.25 };

export interface Source { id?: string; gen?: string; topic?: string; material?: string; focus?: string; level?: string; lang?: 'english' | 'hinglish' }
type Plan = { id: string; title: string }[];

export default function LessonPlayer({ id, gen, topic, material, focus, level: levelIn, lang: langIn }: Source) {
  const svgRef = useRef<SVGSVGElement>(null);
  const playerRef = useRef<Player | null>(null);
  const [lesson, setLesson] = useState<LessonT | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [s, setS] = useState<PlayerState | null>(null);
  const [lang, setLang] = useState<'english' | 'hinglish'>('english');
  const [speed, setSpeed] = useState(1);
  const [level, setLevel] = useState('Standard');
  const [cc, setCc] = useState(true);
  const [voice, setVoice] = useState(true);
  const [follow, setFollow] = useState(false);
  const [transcript, setTranscript] = useState(false);
  const [showEnd, setShowEnd] = useState(true);
  const [quiz, setQuiz] = useState<Record<number, number>>({});
  const [plan, setPlan] = useState<Plan | null>(null);          // streamed lessons: the outline arrives first
  const [genState, setGenState] = useState<'idle' | 'planning' | 'writing' | 'done' | 'stopped'>('idle');
  const [genError, setGenError] = useState<string | null>(null);  // generation stopped after some steps arrived
  const [attempt, setAttempt] = useState(0);                     // "Try again" starts a fresh generation
  const [demo, setDemo] = useState(false);                       // server has no AI key: topics replay a recording
  // One source of truth for a streamed lesson: steps by their SSE index. The player is fed strictly in order,
  // so a fast first batch, a duplicate event or a late event from an old attempt can never repeat a step.
  const streamed = useRef<LessonT['steps']>([]);
  const fed = useRef(0);
  const voiceId = useRef('');                                    // chosen in the voice menu, applied to every new player
  // doubts (D-012, D-025): the class pauses, the chat answers, a doubt sheet may be sketched over the board
  const [doubts, setDoubts] = useState<Doubt[]>([]);
  const [doubtOpen, setDoubtOpen] = useState(false);
  const [sheetOn, setSheetOn] = useState(false);
  const [notes, setNotes] = useState<string[]>([]);              // board pages as SVG, for the printed notes
  const sheetSvg = useRef<SVGSVGElement>(null);
  const sheetBoard = useRef<Board | null>(null);
  const resumeAfter = useRef(false);
  // every open chat is a session; closing it, jumping steps or leaving the lesson ends it, and an answer that
  // arrives for an ended session only fills in the chat text: it never circles or sketches on the board
  const doubtSession = useRef(0);
  const doubtSeq = useRef(0);
  // point-and-ask: what the student tapped on the board, and what the pointer is over right now
  const [pointed, setPointed] = useState<{ ref: string; label: string } | null>(null);
  const [hover, setHover] = useState<{ x: number; y: number; label: string } | null>(null);
  const hoverRaf = useRef(0);

  const feed = () => {
    const p = playerRef.current, arr = streamed.current;
    let n = 0; while (arr[n]) n++;                               // contiguous steps received so far
    if (p) while (fed.current < n) p.addStep(arr[fed.current++]);
    return n;
  };

  // load + validate the lesson (sample file, cached generated lesson, or a live generation stream)
  useEffect(() => {
    let off = false;
    const fail = (e: unknown) => !off && setError(String((e as Error)?.message || e));
    const load = (url: string) => fetch(url).then(r => { if (!r.ok) throw new Error('Lesson not found'); return r.json(); })
      .then(j => { const res = Lesson.safeParse(j); if (!res.success) throw new Error('Invalid lesson: ' + res.error.issues.slice(0, 3).map(i => `${i.path.join('.')}: ${i.message}`).join('; ')); if (!off) setLesson(res.data); })
      .catch(fail);
    if (topic || material) {
      streamed.current = []; fed.current = 0;
      setError(null); setGenError(null); setPlan(null); setLesson(null); setGenState('planning');
      const q = new URLSearchParams({ level: levelIn || 'Standard', language: langIn || 'english',
        ...(material ? { material, ...(focus ? { focus } : {}) } : { topic: topic! }) });
      const es = new EventSource(`${API_URL}/api/generate?${q}`);
      let planned = 0, finished = false;
      es.addEventListener('plan', ev => {
        if (off || planned) return;
        const d = JSON.parse((ev as MessageEvent).data);
        planned = d.steps.length;
        setPlan(d.steps); setGenState('writing');
        setLesson({ id: d.id, title: d.title, subject: d.subject ?? undefined, layout: d.layout ?? 'classic', languages: d.languages ?? ['english'], credit: d.credit ?? undefined, teaching_profile: d.teaching_profile ?? undefined, steps: [] });
      });
      es.addEventListener('step', ev => {
        if (off) return;
        const d = JSON.parse((ev as MessageEvent).data);
        const i = Number(d.index);
        if (!Number.isInteger(i) || i < 0 || streamed.current[i]) return;      // duplicate or malformed
        const res = Step.safeParse(d.step);
        if (!res.success) return;                       // the backend validates too; skip anything malformed
        streamed.current[i] = res.data;
        const n = feed();
        setLesson(l => l ? { ...l, steps: streamed.current.slice(0, n) } : l);
      });
      es.addEventListener('done', ev => {
        if (off) return;
        finished = true;
        const d = JSON.parse((ev as MessageEvent).data);
        const n = feed();
        setGenState('done'); setLesson(l => l ? { ...l, steps: streamed.current.slice(0, n), quiz: d.quiz ?? undefined } : l);
        if (playerRef.current) { if (d.quiz) playerRef.current.lesson.quiz = d.quiz; if (n < planned) playerRef.current.setExpected(n); }
        es.close();
      });
      es.addEventListener('error', ev => {
        es.close();                                     // never let EventSource reconnect: that would start a second generation
        if (off || finished) return;
        const data = (ev as MessageEvent).data;
        let msg = `Could not reach the Brofessor API at ${API_URL}. Is the backend running?`;
        if (data) { try { msg = JSON.parse(data).message || msg; } catch { /* keep the default */ } }
        const n = feed();
        if (n === 0) { fail(msg); return; }
        // keep the class: the steps that arrived stay playable, and the class ends after them
        setGenError(msg); setGenState('stopped');
        playerRef.current?.setExpected(n);
      });
      return () => { off = true; es.close(); };
    }
    void load(gen ? `${API_URL}/api/lessons/${encodeURIComponent(gen)}` : `/lessons/${id}.json`);
    return () => { off = true; };
  }, [id, gen, topic, material, focus, levelIn, langIn, attempt]);

  // create the player once the board exists (once per lesson and attempt, not on every streamed step)
  useEffect(() => {
    if (!lesson || !svgRef.current) return;
    const live = !!(topic || material);
    const p = new Player(svgRef.current, { ...lesson, steps: live ? [] : [...lesson.steps] });
    playerRef.current = p;
    if (live && plan) { fed.current = 0; p.setExpected(plan.length); const n = feed(); if (genState === 'stopped' || genState === 'done') p.setExpected(n); }
    p.setVoiceId(voiceId.current);
    setLang(p.lang);
    if (langIn) { p.setLang(langIn); setLang(langIn); }
    if (levelIn) setLevel(levelIn);
    const narrow = matchMedia('(max-width:720px)').matches;
    p.setFollow(narrow); setFollow(narrow);
    void p.preload();
    // neural narration from the API when it is running and has a voice provider; otherwise the browser voice
    fetch(`${API_URL}/api/health`).then(r => r.json()).then(h => { setDemo(!!h?.demo); if (h?.tts && playerRef.current === p) p.setTtsApi(API_URL); }).catch(() => {});
    const unsub = p.subscribe(setS);
    return () => { unsub(); p.destroy(); playerRef.current = null; doubtSession.current++; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lesson?.id, attempt]);

  // tab title: the lesson, not the app name on every page
  useEffect(() => { if (lesson?.title) document.title = `${lesson.title} · Brofessor`; }, [lesson?.title]);

  // keyboard: space = pause, right = next step, D = ask a doubt
  const openDoubtRef = useRef(() => {});
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest('input,textarea')) return;
      if (e.code === 'Space' && !(e.target as HTMLElement).closest('button')) { e.preventDefault(); playerRef.current?.togglePause(); }
      if (e.code === 'ArrowRight') playerRef.current?.skip();
      if (e.code === 'KeyD' && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); openDoubtRef.current(); }
    };
    addEventListener('keydown', k); return () => removeEventListener('keydown', k);
  }, []);

  const p = playerRef.current;
  if (error) return <main className="center-msg"><h1>{topic || material ? 'Could not create this lesson' : 'Could not open this lesson'}</h1><p>{error}</p>
    <p className="center-actions">{(topic || material) && <button className="primary" onClick={() => setAttempt(a => a + 1)}>Try again</button>}<Link href="/">Back to lessons</Link></p></main>;

  const steps = lesson?.steps ?? [];
  const outline: { id: string; title: string }[] = plan ?? steps;
  const ready = s?.ready ?? steps.length;
  const caption = s?.caption ?? '';
  const words = caption.split(/(\s+)/);
  let wi = -1;
  const start = (from = 0) => { if (!p) return; doubtSession.current++; setPointed(null); closeSheet(); p.unmark(); setDoubtOpen(false); p.setSpeed(PACE[level] ?? speed); setSpeed(PACE[level] ?? speed); setShowEnd(true); setQuiz({}); void p.play(from); };

  // ---- doubts ----
  const stepNow = Math.max(0, s?.step ?? 0);
  const openDoubt = () => {
    if (!p || !lesson) return;
    if (!doubtOpen) { resumeAfter.current = p.holdForDoubt(); doubtSession.current++; }
    setTranscript(false); setDoubtOpen(true);
  };
  openDoubtRef.current = openDoubt;
  const closeSheet = () => { if (sheetBoard.current) { sheetBoard.current.clock.run++; sheetBoard.current.destroy(); } sheetBoard.current = null; setSheetOn(false); };
  const drawSheet = async (actions: ActionT[]) => {
    if (!sheetSvg.current || !lesson) return;
    if (sheetBoard.current) { sheetBoard.current.clock.run++; sheetBoard.current.destroy(); }
    const b = new Board(sheetSvg.current, { id: 'doubt', title: 'Doubt', layout: 'classic', languages: ['english'], steps: [] } as LessonT);
    sheetBoard.current = b; setSheetOn(true);
    b.clock.paused = false; b.clock.speed = 1.3;
    const token = ++b.clock.run;
    for (const a of actions) { if (sheetBoard.current !== b) return; try { await b.run(a, token); } catch { /* a bad action never breaks the chat */ } }
  };
  const ask = async (q: string) => {
    if (!lesson || !p) return;
    const step = stepNow, at = p.state.step, sess = doubtSession.current, key = ++doubtSeq.current;
    const history = doubts.filter(d => d.a).slice(-4).map(d => ({ q: d.q, a: d.a! }));
    const about = pointed; setPointed(null);
    setDoubts(ds => [...ds, { key, q, step, about: about?.label, pending: true }]);
    const put = (d: Partial<Doubt>) => setDoubts(ds => ds.map(x => (x.key === key ? { ...x, ...d, pending: false } : x)));
    try {
      const r = await fetch(`${API_URL}/api/doubt`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ lesson: lesson.id, step, question: q, history, ...(about ? { focus: about.ref } : {}) }) });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) { put({ err: typeof j.detail === 'string' ? j.detail : 'Could not answer right now. Try again.' }); return; }
      const sheet = (j.sheet ?? []) as ActionT[];
      // only touch the board if this chat is still open, on the same player, at the step the doubt was asked
      const live = sess === doubtSession.current && playerRef.current === p && p.state.step === at;
      const marked = live ? p.mark(j.point_at ?? null) : false;
      put({ a: j.answer, point: j.point_at, marked, sheet, suggest: j.suggest ?? [] });
      if (live) { if (sheet.length) void drawSheet(sheet); else closeSheet(); }
    } catch {
      put({ err: `Doubts need the Brofessor API (${API_URL}). Start the backend and ask again.` });
    }
  };
  const showSheet = (i: number) => { const d = doubts[i]; if (d?.sheet?.length) void drawSheet(d.sheet); p?.mark(d?.point ?? null); };
  const resolveDoubt = (how: 'clear' | 'never') => {
    doubtSession.current++;
    setDoubtOpen(false); setPointed(null); closeSheet(); p?.unmark();
    if (how === 'never') setDoubts(ds => ds.filter(d => !d.pending));
    if (resumeAfter.current && p?.state.paused && !p.state.done) p.togglePause();
    resumeAfter.current = false;
  };
  const answered = doubts.filter(d => d.a);
  const pointAt = (e: React.MouseEvent<SVGSVGElement>) => {
    if (!p || !s?.started || sheetOn) return;
    const hit = p.pick(e.clientX, e.clientY);
    if (!hit) return;
    openDoubt(); setPointed(hit); setHover(null); p.mark(hit.ref);
  };
  const hoverAt = (e: React.PointerEvent<SVGSVGElement>) => {
    if (e.pointerType !== 'mouse' || !p || !s?.started || sheetOn) return;
    const { clientX, clientY } = e, host = e.currentTarget.parentElement!.getBoundingClientRect();
    cancelAnimationFrame(hoverRaf.current);
    hoverRaf.current = requestAnimationFrame(() => {
      const hit = p.pick(clientX, clientY);
      setHover(hit ? { x: clientX - host.left, y: clientY - host.top, label: hit.label } : null);
    });
  };
  const saveNotes = () => { if (p) setNotes(p.snapshots()); setTimeout(() => window.print(), 60); };

  return (
    <div className={'app' + (transcript || doubtOpen ? ' siding' : '') + (notes.length ? ' with-notes' : '')}>
      <header className="top">
        <Link href="/" className="logo" aria-label="All lessons"><I.Logo /></Link>
        <div className="crumb"><Link href="/"><b>Brofessor</b></Link><span className="sep">/</span><span>{lesson?.title ?? 'Loading…'}</span></div>
        <div className="top-right">
          {lesson && lesson.languages.length > 1 && <>
            <span className="lang-label hide-sm">Class in</span>
            <div className="lang" role="group" aria-label="Class narration language" data-active={lang}>
              <span className="pill" aria-hidden />
              {(['hinglish', 'english'] as const).map(l => <button key={l} aria-pressed={lang === l} onClick={() => { setLang(l); p?.setLang(l); }}>{l === 'hinglish' ? 'Hinglish' : 'English'}</button>)}
            </div>
          </>}
          <button className="icon-btn toggle" aria-pressed={cc} title="Captions" aria-label="Captions" onClick={() => setCc(!cc)}><I.CC /></button>
          <button className="icon-btn toggle hide-sm" aria-pressed={transcript} title="Transcript" aria-label="Transcript" onClick={() => setTranscript(!transcript)}><I.Lines /></button>
          {lesson && <VoicePicker lang={lang} onPick={v => { voiceId.current = v; playerRef.current?.setVoiceId(v); }} />}
          <button className="icon-btn" title="Voice" aria-label={voice ? 'Mute voice' : 'Unmute voice'} onClick={() => { setVoice(!voice); p?.setVoice(!voice); }}><I.Speaker muted={!voice} /></button>
        </div>
      </header>

      <div className="room"><div className="main">
        <div className="stage">
          <div className="card">
            <div className="surface">
              <svg ref={svgRef} className={'board' + (hover ? ' pickable' : '')} role="img" aria-label="Whiteboard. Click any part of a diagram to ask a doubt about it."
                onClick={pointAt} onPointerMove={hoverAt} onPointerLeave={() => setHover(null)} />
              {hover && <span className="pick-tag" style={{ left: hover.x + 14, top: hover.y + 14 }}>Ask about {hover.label}</span>}
              <svg ref={sheetSvg} className={'board doubt-sheet' + (sheetOn ? ' on' : '')} role="img" aria-label="Doubt sheet" aria-hidden={!sheetOn} />
              {sheetOn && <div className="sheet-tag"><span>Doubt sheet</span><button onClick={closeSheet}>Back to the lesson board</button></div>}
              {!lesson && genState === 'planning' && (
                <div className="start"><div className="start-inner torn-page">
                  <Handwritten text={topic || focus || (material ? 'Your material' : 'New lesson')} size={32} maxWidth={460} />
                  <p className="meta">{material ? 'Brofessor is reading your material and planning the lesson…' : 'Brofessor is planning your lesson…'}</p>
                  <div className="planning-bar" aria-hidden><span /></div>
                </div></div>
              )}
              {lesson && !s?.started && (
                <div className="start"><div className="start-inner torn-page">
                  <span className="tape" aria-hidden />
                  <Handwritten key={lesson.title} text={lesson.title} size={32} maxWidth={460} />
                  <p className="meta">{[lesson.subject, lesson.teaching_profile?.content_type, `${outline.length} steps`].filter(Boolean).join(', ')}{genState === 'writing' ? `. Writing step ${Math.min(ready + 1, outline.length)} of ${outline.length}…` : ''}</p>
                  {demo && (topic || material) && <p className="demo-tag">Demo replay: no AI key on this server, so this is a recorded lesson, not one written for your topic.</p>}
                  <ol className="outline">{outline.map((st, i) => <li key={st.id} className={plan && i >= ready ? 'pending' : ''}><span className="num">{i + 1}</span><span className="t">{st.title}</span></li>)}</ol>
                  <div className="start-row"><label id="lvl">Level</label>
                    <div className="lvl" role="group" aria-labelledby="lvl">{Object.keys(PACE).map(l => <button key={l} aria-pressed={level === l} onClick={() => setLevel(l)}>{l}</button>)}</div>
                  </div>
                  <button className="start-btn" disabled={ready < 1} onClick={() => start(0)}><I.Play width={18} height={18} />{ready < 1 ? 'Writing the first step…' : genState === 'writing' ? 'Start now (the rest is being written)' : 'Start lesson'}</button>
                </div></div>
              )}
              {genError && (
                <div className="gen-stopped" role="alert">
                  <span><b>Generation stopped after {ready} of {plan?.length ?? ready} steps.</b> {/[.!?]$/.test(genError) ? genError : genError + '.'} You can keep learning from the steps that arrived.</span>
                  <button onClick={() => setAttempt(a => a + 1)}>Try again</button>
                  <button className="x" aria-label="Dismiss" onClick={() => setGenError(null)}><I.Close width={16} height={16} /></button>
                </div>
              )}
              {s && s.pages.length > 1 && (
                <div className="pages">{s.pages.map((pg, i) => <button key={i} aria-current={pg.viewing} className={pg.live && !s.done ? 'live' : ''} onClick={() => p?.showPage(i)}>{pg.title}{pg.live && !s.done ? ' (live)' : ''}</button>)}</div>
              )}
              {s?.done && showEnd && lesson && (
                <div className="end"><div className="end-inner">
                  <div className="end-head">
                    <div><h2>{lesson.title}</h2><p className="meta">{steps.length} steps covered. Check yourself before you close the notebook.</p></div>
                    <span className="stamp" aria-label="Lesson complete">Lesson<br />complete</span>
                  </div>
                  {lesson.quiz && <section className="quiz"><h3>Quick check{Object.keys(quiz).length === lesson.quiz.length && <span className="score">{lesson.quiz.filter((q, qi) => quiz[qi] === q.answer).length}/{lesson.quiz.length} correct</span>}</h3>{lesson.quiz.map((q, qi) => (
                    <div className={'q quiz-card' + (quiz[qi] === undefined ? '' : quiz[qi] === q.answer ? ' got' : ' miss')} key={qi} style={{ ['--tilt' as string]: `${[-.6, .5, -.3][qi % 3]}deg` }}><span className="qn">Q{qi + 1}</span><p>{q.q}</p><div className="opts">{q.options.map((o, oi) => {
                      const picked = quiz[qi];
                      const cls = picked === undefined ? '' : oi === q.answer ? 'right' : oi === picked ? 'wrong' : '';
                      return <button key={oi} className={cls} disabled={picked !== undefined} onClick={() => setQuiz({ ...quiz, [qi]: oi })}>{o}</button>;
                    })}</div>{quiz[qi] !== undefined && q.why && <p className="why">{q.why}</p>}</div>
                  ))}</section>}
                  {answered.length > 0 && <section className="doubt-recap"><h3>Your doubts</h3>{answered.map((d, i) => (
                    <div key={i} className="recap-card"><span className="pin" aria-hidden /><p className="rq">{d.q}</p><p className="ra"><Rich text={d.a!} /></p><span className="rs">Asked at step {d.step + 1}{outline[d.step] ? `: ${outline[d.step].title}` : ''}</span></div>
                  ))}</section>}
                  <div className="end-actions">
                    <button className="primary" onClick={() => start(0)}>Replay lesson</button>
                    <button onClick={saveNotes}>Save notes as PDF</button>
                    <button onClick={() => setTranscript(true)}>Open transcript</button>
                    <button onClick={() => setShowEnd(false)}>View the board</button>
                  </div>
                </div></div>
              )}
            </div>
            <div className={'caption-bar' + (cc ? '' : ' off')} aria-live="polite" data-empty={!caption}>
              {caption && s?.waiting ? <span className="w future">{caption}</span>
                : caption ? <span>{words.map((w, i) => { if (!w.trim()) return w; wi++; const st = s!.captionWord; return <span key={i} className={'w ' + (wi < st ? '' : wi === st ? 'now' : 'future')}>{w}</span>; })}</span>
                : 'Captions appear here while Brofessor teaches.'}
            </div>
          </div>

          <div className="controls">
            <button className="ctl play" aria-label={s?.paused !== false ? 'Play' : 'Pause'} onClick={() => (s?.started ? p?.togglePause() : start(0))}>{s && !s.paused ? <I.Pause /> : <I.Play />}</button>
            <button className="ctl" aria-label="Next step" title="Next step" onClick={() => p?.skip()}><I.Next /></button>
            <span className="divider" aria-hidden />
            <div className="steps">
              <nav className="timeline" aria-label="Lesson steps">{outline.map((st, i) => {
                const cur = s?.step ?? -1, done = s?.done;
                const w = done || i < cur ? 100 : i === cur && s?.started ? (s.stepFrac * 100) : 0;
                const notYet = i >= ready;
                return <button key={st.id} disabled={notYet} className={'seg' + (i === cur && !done && s?.started ? ' now' : '') + (notYet ? ' pending' : '')} data-title={`${i + 1}. ${st.title}${notYet ? ' (being written)' : ''}`} aria-label={`Go to step ${i + 1}: ${st.title}`} onClick={() => start(i)}><span className="fill" style={{ width: w + '%' }} /></button>;
              })}</nav>
              <span className="step-name">{s?.done ? <><b>Done</b> Lesson complete</> : s?.waiting ? <><b>{s.step + 2}/{outline.length}</b> writing…</> : s?.started ? <><b>{s.step + 1}/{outline.length}</b> {outline[s.step]?.title}</> : null}</span>
            </div>
            <span className="divider" aria-hidden />
            <button className={'ctl ask-btn' + (doubtOpen ? ' on' : '')} disabled={!lesson || !s?.started} title="Ask a doubt (D)" aria-label={`Ask a doubt${answered.length ? `, ${answered.length} asked so far` : ''}`} onClick={() => (doubtOpen ? resolveDoubt('never') : openDoubt())}><I.Ask /><span className="hide-sm">Doubt</span>{answered.length > 0 && <span className="badge">{answered.length}</span>}</button>
            <button className="ctl" aria-pressed={follow} title="Follow the pen" aria-label="Follow the pen" onClick={() => { setFollow(!follow); p?.setFollow(!follow); }}><I.Target /></button>
            <button className="ctl speed" aria-label="Playback speed" onClick={() => { const n = SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length]; setSpeed(n); p?.setSpeed(n); }}>{speed}x</button>
          </div>
          <p className="foot">{lesson?.credit ? lesson.credit + ' ' : ''}{topic || gen || material ? 'Generated by AI: check important facts. ' : ''}Shortcuts: <kbd>Space</kbd> pause, <kbd>→</kbd> next step, <kbd>D</kbd> ask a doubt, or click any part of a diagram to ask about it.</p>
        </div>

        {doubtOpen && lesson && (
          <DoubtChat doubts={doubts} pausedAt={s?.started ? `step ${stepNow + 1}: ${outline[stepNow]?.title ?? ''}` : 'the start'} sheetShown={sheetOn}
            focus={pointed} onClearFocus={() => { setPointed(null); p?.unmark(); }}
            onAsk={q => void ask(q)} onShowSheet={showSheet} onResolve={resolveDoubt} />
        )}
        {transcript && !doubtOpen && (
          <aside className="transcript" aria-label="Transcript">
            <div className="side-head"><span className="side-title">Transcript</span><span className="side-note">Click a step to jump</span>
              <button className="icon-btn side-close" aria-label="Close transcript" onClick={() => setTranscript(false)}><I.Close /></button></div>
            <ol className="tr-list">{steps.map((st, i) => (
              <li key={st.id} className={s && (s.done || i < s.step) ? 'done' : s?.step === i && s.started ? 'now' : ''}>
                <button onClick={() => start(i)}><b>{i + 1}. {st.title}</b>{lang === 'hinglish' && st.narration.hi ? st.narration.hi : st.narration.en}</button>
              </li>))}</ol>
          </aside>
        )}
      </div></div>

      <div className="print-only">
        <h1>{lesson?.title}</h1>
        <p className="pn-meta">{[lesson?.subject, `${steps.length} steps`, 'Notes from Brofessor'].filter(Boolean).join(' · ')}</p>
        {notes.map((svg, i) => <div key={i} className="pn-board" dangerouslySetInnerHTML={{ __html: svg }} />)}
        <h2>What was explained</h2>
        {steps.map((st, i) => <p key={st.id}><b>{i + 1}. {st.title}.</b> {lang === 'hinglish' && st.narration.hi ? st.narration.hi : st.narration.en}</p>)}
        {answered.length > 0 && <><h2>Your doubts</h2>{answered.map((d, i) => <div key={i} className="pn-doubt"><p><b>Q.</b> {d.q}</p><p><b>A.</b> <Rich text={d.a!} /></p></div>)}</>}
        {lesson?.quiz && <><h2>Quick check</h2>{lesson.quiz.map((q, qi) => <div key={qi} className="pn-q"><p><b>Q{qi + 1}.</b> {q.q}</p><ol type="a">{q.options.map((o, oi) => <li key={oi}>{o}{oi === q.answer ? ' (answer)' : ''}</li>)}</ol>{q.why && <p className="why">{q.why}</p>}</div>)}</>}
      </div>
    </div>
  );
}
