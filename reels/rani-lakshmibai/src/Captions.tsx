import React, {useEffect, useState} from 'react';
import {continueRender, delayRender, staticFile, useCurrentFrame} from 'remotion';
import {TL, Word} from './timeline';
import {C} from './theme';

export const FontGate: React.FC<{children: React.ReactNode}> = ({children}) => {
  const [h] = useState(() => delayRender('fonts'));
  useEffect(() => {
    Promise.all([
      new FontFace('NotoDev', `url(${staticFile('fonts/NotoSansDevanagari-Regular.ttf')})`, {weight: '400'}).load(),
      new FontFace('NotoDev', `url(${staticFile('fonts/NotoSansDevanagari-Bold.ttf')})`, {weight: '700'}).load(),
    ]).then((fs) => { fs.forEach((f) => (document.fonts as unknown as {add: (f: FontFace) => void}).add(f)); continueRender(h); }).catch(() => continueRender(h));
  }, [h]);
  return <>{children}</>;
};

type Chunk = {words: Word[]; start: number; end: number};
function buildChunks(): Chunk[] {
  const out: Chunk[] = [];
  let cur: Word[] = [];
  const flush = () => { if (cur.length) { out.push({words: cur, start: cur[0].start, end: cur[cur.length - 1].end}); cur = []; } };
  TL.words.forEach((w, i) => {
    const prev = cur[cur.length - 1];
    if (prev && (w.scene !== prev.scene || w.start - prev.end > 0.45)) flush();
    cur.push(w);
    const chars = cur.map((x) => x.word).join(' ').length;
    const endsPunct = /[,।!?—-]$/.test(w.word);
    if (cur.length >= 4 || (endsPunct && cur.length >= 2) || chars >= 22) flush();
  });
  flush();
  return out;
}
const CHUNKS = buildChunks();

/** 3-4 words at a time, Devanagari, key words in golden yellow, safe-zone placement. */
export const Captions: React.FC = () => {
  const frame = useCurrentFrame();
  const t = frame / TL.fps;
  const idx = CHUNKS.findIndex((c, i) => t >= c.start - 0.04 && t < (CHUNKS[i + 1] && CHUNKS[i + 1].start - c.end < 0.3 ? CHUNKS[i + 1].start - 0.04 : c.end + 0.28));
  if (idx < 0) return null;
  const c = CHUNKS[idx];
  const age = Math.max(0, (t - c.start + 0.04) * 30);
  const pop = age < 7 ? 0.84 + 0.16 * (1 - Math.pow(1 - age / 7, 3)) + Math.sin((age / 7) * Math.PI) * 0.06 : 1;
  const out = Math.min(1, Math.max(0, (c.end + 0.28 - t) / 0.12));
  return (
    <div style={{position: 'absolute', left: 70, right: 70, top: 1230, height: 300, display: 'flex', alignItems: 'center', justifyContent: 'center', pointerEvents: 'none'}}>
      <div style={{transform: `scale(${pop})`, opacity: out, display: 'flex', flexWrap: 'wrap', justifyContent: 'center', alignItems: 'center', gap: '0 26px', maxWidth: 940, padding: '14px 34px', borderRadius: 40, background: 'radial-gradient(ellipse at center, rgba(0,0,0,0.42), rgba(0,0,0,0) 78%)'}}>
        {c.words.map((w, i) => {
          const active = t >= w.start && t < w.end + 0.05;
          return (
            <span key={i} style={{
              fontFamily: 'NotoDev, sans-serif', fontWeight: 700, fontSize: 96, lineHeight: 1.42,
              color: w.hl ? C.gold : '#fff', display: 'inline-block', transform: `scale(${active ? 1.07 : 1})`, transition: 'none',
              textShadow: w.hl ? '0 0 26px rgba(255,170,30,0.65), 0 5px 0 rgba(60,30,0,0.9), 0 8px 18px rgba(0,0,0,0.9)' : '0 5px 0 rgba(0,0,0,0.85), 0 8px 18px rgba(0,0,0,0.9)',
            }}>{w.word.replace(/[,।—-]+$/, '')}</span>
          );
        })}
      </div>
    </div>
  );
};
