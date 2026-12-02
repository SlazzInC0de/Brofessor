'use client';
import { useRef, useState } from 'react';
import { API_URL } from '@/lib/api';

/** Phase 5 (D-021): upload slides / notes, see what Brofessor understood, pick what to be taught. */

export interface Analysis {
  id: string; name: string; kind: string; pages: number;
  title: string; subject?: string; summary?: string;
  teaching_profile?: { subject_type?: string; content_type?: string; level?: string; pace?: string };
  topics: { title: string; pages: number[] }[];
  figures: { id: string; page: number; title: string; parts: string[]; labels: Record<string, string> }[];
  diagrams?: { id: string; page: number; title: string; structure: string }[];
  figures_found: number; notes?: string[];
}

const ACCEPT = '.pdf,.pptx,.txt,.md';
const MAX_MB = 25;

const LEVELS = ['Basics', 'Standard', 'Quick revision'];
type Lang = 'english' | 'hinglish';

export function MaterialUpload({ onTeach, level, setLevel, lang, setLang }: {
  onTeach: (a: Analysis, focus: string) => void; level: string; setLevel: (l: string) => void; lang: Lang; setLang: (l: Lang) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [state, setState] = useState<'idle' | 'reading' | 'ready' | 'error'>('idle');
  const [file, setFile] = useState<string>('');
  const [error, setError] = useState('');
  const [a, setA] = useState<Analysis | null>(null);
  const [focus, setFocus] = useState('');
  const [over, setOver] = useState(false);

  const upload = async (f: File) => {
    const ext = f.name.slice(f.name.lastIndexOf('.')).toLowerCase();
    if (!ACCEPT.split(',').includes(ext)) { setState('error'); setError('Upload a PDF, PPTX, TXT or MD file.'); return; }
    if (f.size > MAX_MB * 1024 * 1024) { setState('error'); setError(`Files up to ${MAX_MB} MB are supported.`); return; }
    setFile(f.name); setState('reading'); setError(''); setA(null); setFocus('');
    const body = new FormData(); body.append('file', f);
    try {
      const r = await fetch(`${API_URL}/api/materials`, { method: 'POST', body });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j?.detail || `Upload failed (${r.status})`);
      setA(j as Analysis); setState('ready');
    } catch (e) {
      const msg = (e as Error).message;
      setError(msg === 'Failed to fetch' ? `Could not reach the Brofessor API at ${API_URL}. Is the backend running?` : msg);
      setState('error');
    }
  };

  const pick = () => input.current?.click();
  const tp = a?.teaching_profile ?? {};
  const unit = a?.kind === 'pptx' ? 'slide' : 'page';

  return (
    <section className="material" aria-label="Teach from your material">
      <input ref={input} type="file" accept={ACCEPT} hidden onChange={e => { const f = e.target.files?.[0]; if (f) void upload(f); e.target.value = ''; }} />

      {state !== 'ready' && (
        <div className={'dropzone' + (over ? ' over' : '') + (state === 'reading' ? ' busy' : '')}
          role="button" tabIndex={0} aria-busy={state === 'reading'}
          onClick={() => state !== 'reading' && pick()}
          onKeyDown={e => { if ((e.key === 'Enter' || e.key === ' ') && state !== 'reading') { e.preventDefault(); pick(); } }}
          onDragOver={e => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
          onDrop={e => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files?.[0]; if (f && state !== 'reading') void upload(f); }}>
          <span className="clip" aria-hidden />
          {state === 'reading' ? <>
            <b>Reading {file}…</b>
            <span>Scanning every {file.toLowerCase().endsWith('.pptx') ? 'slide' : 'page'}, building a teaching profile and tracing the figures. This takes up to a minute the first time.</span>
            <span className="dots" aria-hidden><i /><i /><i /></span>
          </> : <>
            <b>Or teach me from my notes</b>
            <span>Drop a PDF, PPTX, TXT or MD file here (up to {MAX_MB} MB), or click to choose one. Figures in it are redrawn on the board.</span>
            {state === 'error' && <span className="err" role="alert">{error}</span>}
          </>}
        </div>
      )}

      {state === 'ready' && a && (
        <div className="profile-card">
          <span className="tape" aria-hidden />
          <div className="pc-head">
            <div>
              <span className="subject">{a.subject || 'Your material'} · {a.pages} {unit}{a.pages === 1 ? '' : 's'}</span>
              <b>{a.title}</b>
              {a.summary && <p>{a.summary}</p>}
            </div>
            <button type="button" className="link-btn" onClick={() => { setState('idle'); setA(null); }}>Change file</button>
          </div>

          <div className="pc-profile" aria-label="Teaching profile">
            <span className="pc-label">Teaching profile</span>
            {[tp.subject_type, tp.content_type, tp.level && `written at ${tp.level}`, tp.pace && `${tp.pace} pace`].filter(Boolean).map(t => <span key={t} className="chip">{t}</span>)}
          </div>

          {a.topics.length > 0 && <div className="pc-topics">
            <span className="pc-label">What should I teach?</span>
            <div className="topic-row" role="radiogroup" aria-label="Topic">
              {[{ title: '', pages: [] as number[] }, ...a.topics].map(t => (
                <button key={t.title || 'all'} type="button" role="radio" aria-checked={focus === t.title} onClick={() => setFocus(t.title)}>
                  {t.title || 'The whole thing'}
                  {t.pages.length > 0 && <small>{unit}s {t.pages.length > 2 ? `${t.pages[0]}-${t.pages[t.pages.length - 1]}` : t.pages.join(', ')}</small>}
                </button>
              ))}
            </div>
          </div>}

          <div className="pc-figs">
            <span className="pc-label">Figures I can redraw</span>
            {a.figures.length ? <ul>{a.figures.map(f => (
              <li key={f.id}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={`${API_URL}/api/materials/${a.id}/figures/${f.id}.png`} alt={f.title} loading="lazy" />
                <span><b>{f.title}</b>{unit} {f.page} · {f.parts.length} parts</span>
              </li>))}</ul>
              : <p className="muted">{a.diagrams?.length ? 'No drawings to trace here.' : a.figures_found ? 'None of the images are worth redrawing, so the board uses its own templates.' : 'No figures in this file, so the board uses its own templates (trees, tables, flowcharts…).'}</p>}
          </div>

          {!!a.diagrams?.length && <div className="pc-figs">
            <span className="pc-label">Diagrams I&apos;ll rebuild cleanly</span>
            <ul>{a.diagrams.map(d => (
              <li key={d.id}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={`${API_URL}/api/materials/${a.id}/figures/${d.id}.png`} alt={d.title} loading="lazy" />
                <span><b>{d.title}</b>{unit} {d.page} · as a flowchart / table</span>
              </li>))}</ul>
          </div>}

          <div className="nb-opts">
            <div className="nb-opt"><span>Level</span>
              <div className="lvl" role="group" aria-label="Level">{LEVELS.map(l => <button key={l} type="button" aria-pressed={level === l} onClick={() => setLevel(l)}>{l}</button>)}</div>
            </div>
            <div className="nb-opt"><span>Class in</span>
              <div className="lvl" role="group" aria-label="Class language">{(['english', 'hinglish'] as const).map(l => <button key={l} type="button" aria-pressed={lang === l} onClick={() => setLang(l)}>{l === 'english' ? 'English' : 'Hinglish'}</button>)}</div>
            </div>
          </div>

          <div className="nb-row pc-go"><button type="button" onClick={() => onTeach(a, focus)}>Teach {focus ? `“${focus}”` : 'this'}</button></div>
        </div>
      )}
    </section>
  );
}
