'use client';
import { Fragment, useEffect, useRef, useState } from 'react';
import type { ActionT } from '@/dsl/schema';
import * as I from './Icons';

/** One doubt in the class's doubt chat (D-012, D-025). The chat is always English, whatever the narration language. */
export interface Doubt {
  key?: number;                // stable id, so a late answer lands on the right question
  q: string;
  step: number;                // step index the class was paused at
  about?: string;              // point-and-ask: what the student tapped ("node 35")
  a?: string;
  point?: string | null;       // reference circled on the lesson board
  marked?: boolean;            // the pointer was actually drawn (the part is on the live page)
  sheet?: ActionT[];
  suggest?: string[];
  err?: string;
  pending?: boolean;
}

const STARTERS = ['Explain this step again, more simply', 'Give me a small example', 'Why does this work?'];
const ABOUT = ['Why is this here?', 'What does this mean?', 'What happens to this next?'];

/** *keyword* -> bold blue, !warning! -> red, the same markup the board uses. */
export function Rich({ text }: { text: string }) {
  const parts = text.split(/(\*[^*\n]+\*|![^!\n]+!)/g);
  return <>{parts.map((t, i) => t.startsWith('*') && t.endsWith('*') && t.length > 2 ? <b key={i} className="kw">{t.slice(1, -1)}</b>
    : t.startsWith('!') && t.endsWith('!') && t.length > 2 ? <b key={i} className="warn">{t.slice(1, -1)}</b>
    : <Fragment key={i}>{t}</Fragment>)}</>;
}

interface Props {
  doubts: Doubt[];
  pausedAt: string;                         // "Step 2: Insert 35"
  sheetShown: boolean;
  focus: { ref: string; label: string } | null;   // the part of the board the next doubt is about
  onClearFocus: () => void;
  onAsk: (q: string) => void;
  onShowSheet: (i: number) => void;
  onResolve: (how: 'clear' | 'never') => void;
}

export function DoubtChat({ doubts, pausedAt, sheetShown, focus, onClearFocus, onAsk, onShowSheet, onResolve }: Props) {
  const [text, setText] = useState('');
  const input = useRef<HTMLTextAreaElement>(null);
  const list = useRef<HTMLOListElement>(null);
  const last = doubts[doubts.length - 1];
  const busy = !!last?.pending;
  const answered = !!last?.a && !busy;

  useEffect(() => { input.current?.focus(); }, [focus]);
  useEffect(() => { list.current?.scrollTo({ top: list.current.scrollHeight, behavior: 'smooth' }); }, [doubts]);

  const send = (q = text) => {
    const clean = q.trim();
    if (clean.length < 2 || busy) return;
    onAsk(clean); setText('');
  };

  return (
    <aside className="side-panel doubt" aria-label="Doubt chat">
      <div className="side-head">
        <div className="doubt-head"><span className="side-title">Ask a doubt</span><span className="side-note">Class paused at {pausedAt}</span></div>
        <button className="icon-btn side-close" aria-label="Close and resume the class" title="Close and resume" onClick={() => onResolve('never')}><I.Close /></button>
      </div>

      <ol className="chat" ref={list} aria-live="polite">
        {doubts.length === 0 && (
          <li className="chat-empty">
            <p>{focus ? <>Ask anything about <b>{focus.label}</b>, circled on the board.</> : <>Stuck on something? Type it here, or click any part of a diagram. The class waits until your doubt is clear.</>}</p>
            <div className="chips">{(focus ? ABOUT : STARTERS).map(t => <button key={t} type="button" onClick={() => send(t)}>{t}</button>)}</div>
          </li>
        )}
        {doubts.map((d, i) => (
          <Fragment key={d.key ?? i}>
            <li className="msg me">{d.about && <span className="about">About {d.about}</span>}<p>{d.q}</p></li>
            <li className="msg prof">
              {d.pending ? <p className="thinking" aria-label="Brofessor is thinking">Thinking<span>.</span><span>.</span><span>.</span></p>
                : d.err ? <p className="err">{d.err}</p>
                : <>
                    <p><Rich text={d.a ?? ''} /></p>
                    {(d.marked || (d.sheet && d.sheet.length > 0)) && <div className="msg-extras">
                      {d.marked && <span className="extra">Circled on the board</span>}
                      {d.sheet && d.sheet.length > 0 && <button type="button" className="extra link" onClick={() => onShowSheet(i)}>{sheetShown && i === doubts.length - 1 ? 'Sketch on the doubt sheet' : 'Show the sketch'}</button>}
                    </div>}
                  </>}
            </li>
          </Fragment>
        ))}
        {answered && last.suggest && last.suggest.length > 0 && (
          <li className="chips follow">{last.suggest.map(t => <button key={t} type="button" onClick={() => send(t)}>{t}</button>)}</li>
        )}
      </ol>

      {answered && (
        <div className="resolve">
          <span>Is it clear now?</span>
          <button className="primary" onClick={() => onResolve('clear')}>Yes, resume class</button>
          <button onClick={() => { input.current?.focus(); input.current?.setAttribute('placeholder', 'What is still unclear?'); }}>Still unclear</button>
        </div>
      )}

      {focus && doubts.length > 0 && !busy && (
        <div className="focus-row"><span>About <b>{focus.label}</b></span>
          <div className="chips">{ABOUT.map(t => <button key={t} type="button" onClick={() => send(t)}>{t}</button>)}</div>
          <button type="button" className="focus-x" aria-label="Clear the selected part" onClick={onClearFocus}><I.Close width={14} height={14} /></button>
        </div>
      )}
      <form className="ask" onSubmit={e => { e.preventDefault(); send(); }}>
        <textarea ref={input} value={text} rows={2} maxLength={500}  placeholder={focus ? `Ask about ${focus.label}…` : 'Type your doubt…'} aria-label="Your doubt"
          onChange={e => setText(e.target.value)}
          onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } if (e.key === 'Escape') onResolve('never'); }} />
        <button type="submit" className="send" disabled={busy || text.trim().length < 2} aria-label="Send doubt"><I.Send /></button>
      </form>
    </aside>
  );
}
