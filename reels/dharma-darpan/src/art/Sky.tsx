import React from 'react';
import {W, H, rng} from '../theme';
import {D} from '../palette';
import {useScene} from '../timeline';

/** Twinkling stars; `drift` moves the whole field slowly (the camera travelling). */
export const Stars: React.FC<{n?: number; seed?: number; drift?: number; maxY?: number; size?: number}> = ({n = 220, seed = 7, drift = 0, maxY = H, size = 1}) => {
  const {t} = useScene();
  const r = rng(seed);
  const out = [];
  for (let i = 0; i < n; i++) {
    const x = r() * W, y = r() * maxY, s = (0.6 + r() * 1.9) * size, ph = r() * 6.28, sp = 0.6 + r() * 2;
    const o = 0.35 + 0.65 * Math.abs(Math.sin(t * sp + ph));
    const gold = r() > 0.78;
    out.push(<circle key={i} cx={(x + drift * (0.3 + s * 0.2)) % W} cy={y + drift * 0.15} r={s} fill={gold ? D.goldPale : '#cfd8ff'} opacity={o} />);
  }
  return <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>{out}</svg>;
};

/** A drifting spiral of golden dust: a flat, layered galaxy. */
export const Galaxy: React.FC<{cx: number; cy: number; size: number; spin?: number; seed?: number; opacity?: number; hue?: string}> = ({cx, cy, size, spin = 0, seed = 3, opacity = 1, hue = D.gold}) => {
  const r = rng(seed);
  const dots = [];
  for (let i = 0; i < 420; i++) {
    const a = r() * 6.2832 * 2.2, rad = Math.pow(r(), 0.7) * size;
    const arm = Math.floor(r() * 2) * Math.PI;
    const ang = a + arm + rad * 0.011 + spin;
    const x = cx + Math.cos(ang) * rad, y = cy + Math.sin(ang) * rad * 0.52;
    dots.push(<circle key={i} cx={x} cy={y} r={1 + r() * 3.2 * (1 - rad / size * 0.6)} fill={r() > 0.5 ? hue : D.goldPale} opacity={(0.25 + r() * 0.6) * (1 - rad / size * 0.5)} />);
  }
  return (
    <svg width={W} height={H} style={{position: 'absolute', inset: 0, opacity}}>
      <defs><radialGradient id={`gal${seed}`}><stop offset="0" stopColor={D.goldPale} stopOpacity="0.95" /><stop offset="0.25" stopColor={D.gold} stopOpacity="0.5" /><stop offset="1" stopColor={D.gold} stopOpacity="0" /></radialGradient></defs>
      <ellipse cx={cx} cy={cy} rx={size * 0.9} ry={size * 0.5} fill={`url(#gal${seed})`} />
      {dots}
    </svg>
  );
};

/** Layered golden nebula clouds (blurred blobs), slowly turning. */
export const Nebula: React.FC<{seed?: number; spin?: number; warm?: number}> = ({seed = 11, spin = 0, warm = 1}) => {
  const r = rng(seed);
  const blobs = [];
  for (let i = 0; i < 26; i++) {
    const a = r() * 6.28 + spin * (0.4 + r()), d = 80 + r() * 520;
    const x = W / 2 + Math.cos(a) * d * 0.95, y = H * 0.48 + Math.sin(a) * d * 1.45;
    const rx = 140 + r() * 260, ry = 90 + r() * 190;
    const col = r() > 0.5 ? D.gold : r() > 0.5 ? D.saffron : D.indigo;
    blobs.push(<ellipse key={i} cx={x} cy={y} rx={rx} ry={ry} transform={`rotate(${r() * 180} ${x} ${y})`} fill={col} opacity={(0.12 + r() * 0.22) * warm} />);
  }
  return (
    <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
      <defs><filter id={`nb${seed}`}><feGaussianBlur stdDeviation="46" /></filter></defs>
      <g filter={`url(#nb${seed})`}>{blobs}</g>
    </svg>
  );
};
