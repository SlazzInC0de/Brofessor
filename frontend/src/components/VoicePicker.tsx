'use client';
import { useEffect, useState } from 'react';
import { API_URL } from '@/lib/api';

/** The narration voice menu. The server lists Edge voices always, and Gemini / ElevenLabs / Sarvam ones once their key is set. */
interface Voice { id: string; label: string; provider: string; note?: string; default?: boolean }
const NAMES: Record<string, string> = { edge: 'Free voices', gemini: 'Gemini', elevenlabs: 'ElevenLabs', sarvam: 'Sarvam' };
const storeKey = (lang: string) => `brofessor.voice.${lang}`;

export function savedVoice(lang: string): string {
  try { return localStorage.getItem(storeKey(lang)) ?? ''; } catch { return ''; }
}

export function VoicePicker({ lang, onPick }: { lang: 'english' | 'hinglish'; onPick: (id: string) => void }) {
  const [voices, setVoices] = useState<Voice[]>([]);
  const [value, setValue] = useState('');

  useEffect(() => {
    let off = false;
    fetch(`${API_URL}/api/voices?lang=${lang}`).then(r => (r.ok ? r.json() : { voices: [] })).then(j => {
      if (off) return;
      const list: Voice[] = j.voices ?? [];
      setVoices(list);
      const saved = savedVoice(lang);
      const v = list.some(x => x.id === saved) ? saved : '';
      setValue(v); onPick(v);
    }).catch(() => {});
    return () => { off = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lang]);

  if (voices.length < 2) return null;
  const groups = [...new Set(voices.map(v => v.provider))];
  const pick = (v: string) => {
    setValue(v); onPick(v);
    try { v ? localStorage.setItem(storeKey(lang), v) : localStorage.removeItem(storeKey(lang)); } catch { /* storage off */ }
  };
  return (
    <label className="voice-pick hide-sm" title="Narration voice">
      <span className="sr-only">Narration voice</span>
      <select value={value} onChange={e => pick(e.target.value)}>
        <option value="">Default voice</option>
        {groups.map(g => (
          <optgroup key={g} label={NAMES[g] ?? g}>
            {voices.filter(v => v.provider === g).map(v => <option key={v.id} value={v.id}>{v.label}{v.default ? ' (default)' : ''}</option>)}
          </optgroup>
        ))}
      </select>
    </label>
  );
}
