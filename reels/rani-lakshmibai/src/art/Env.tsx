import React, {useId} from 'react';
import {useSkyOverride, SKY_STOPS, SUN_LOOK} from '../tod';
import {W, H, rng, C} from '../theme';

export const Sky: React.FC<{stops: [number, string][]; y2?: number}> = ({stops: given, y2 = H}) => {
  const id = useId().replace(/:/g, '');
  const over = useSkyOverride();
  const stops = over ? SKY_STOPS[over] : given;
  return (
    <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
      <defs><linearGradient id={`sky${id}`} x1="0" y1="0" x2="0" y2={y2} gradientUnits="userSpaceOnUse">{stops.map(([o, c], i) => <stop key={i} offset={o} stopColor={c} />)}</linearGradient></defs>
      <rect width={W} height={H} fill={`url(#sky${id})`} />
      {over === 'night' && Array.from({length: 90}).map((_, i) => <circle key={i} cx={((i * 7919) % 1000) + 40} cy={((i * 104729) % 760) + 30} r={1 + (i % 3) * 0.7} fill="#dbe6ff" opacity={0.45 + (i % 5) * 0.1} />)}
    </svg>
  );
};

export const Sun: React.FC<{x: number; y: number; r: number; core?: string; glow?: string; t?: number}> = ({x, y, r, core: coreGiven = '#fff4d0', glow: glowGiven = '255,190,90', t = 0}) => {
  const id = useId().replace(/:/g, '');
  const over = useSkyOverride();
  const core = over ? SUN_LOOK[over].core : coreGiven;
  const glow = over ? SUN_LOOK[over].glow : glowGiven;
  const pulse = 1 + Math.sin(t * 1.3) * 0.02;
  return (
    <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
      <defs>
        <radialGradient id={`sunG${id}`}><stop offset="0" stopColor={`rgba(${glow},0.95)`} /><stop offset="0.35" stopColor={`rgba(${glow},0.45)`} /><stop offset="1" stopColor={`rgba(${glow},0)`} /></radialGradient>
      </defs>
      <circle cx={x} cy={y} r={r * 7 * pulse} fill={`url(#sunG${id})`} />
      <circle cx={x} cy={y} r={r} fill={core} />
    </svg>
  );
};

export const Stars: React.FC<{count?: number; seed?: number; maxY?: number; t?: number}> = ({count = 90, seed = 5, maxY = 900, t = 0}) => {
  const r = rng(seed);
  return (
    <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
      {Array.from({length: count}).map((_, i) => {
        const x = r() * W, y = r() * maxY, s = 0.8 + r() * 2.2, ph = r() * 6;
        return <circle key={i} cx={x} cy={y} r={s} fill="#fff" opacity={0.35 + 0.5 * Math.abs(Math.sin(t * (0.8 + r()) + ph))} />;
      })}
    </svg>
  );
};

export const Clouds: React.FC<{y: number; h?: number; color?: string; opacity?: number; t: number; speed?: number; seed?: number; blur?: number}> = ({y, h = 200, color = '255,200,150', opacity = 0.5, t, speed = 10, seed = 2, blur = 22}) => {
  const id = useId().replace(/:/g, '');
  const r = rng(seed);
  return (
    <svg width={W} height={H} style={{position: 'absolute', inset: 0, opacity}}>
      <defs><filter id={`cb${id}`}><feGaussianBlur stdDeviation={blur} /></filter></defs>
      <g filter={`url(#cb${id})`}>
        {Array.from({length: 9}).map((_, i) => {
          const bx = ((r() * 1900 + t * speed * (0.6 + r() * 0.8)) % 1900) - 400;
          return <ellipse key={i} cx={bx} cy={y + (r() - 0.5) * h} rx={170 + r() * 260} ry={30 + r() * 46} fill={`rgb(${color})`} />;
        })}
      </g>
    </svg>
  );
};

/** layered silhouette ridge */
export const Ridge: React.FC<{base: number; amp?: number; color: string; seed?: number; shift?: number; detail?: number; bottom?: number; stroke?: string}> = ({base, amp = 80, color, seed = 1, shift = 0, detail = 7, bottom = H, stroke}) => {
  const r = rng(seed * 31);
  const ph = Array.from({length: detail}, () => r() * 6.28);
  const fr = Array.from({length: detail}, (_, i) => 0.0016 + i * 0.0021 + r() * 0.001);
  const am = Array.from({length: detail}, (_, i) => amp / (1 + i * 1.3));
  let d = `M-40,${bottom} `;
  for (let x = -40; x <= W + 40; x += 20) {
    let y = base;
    for (let k = 0; k < detail; k++) y += Math.sin((x + shift) * fr[k] + ph[k]) * am[k];
    d += `L${x},${y.toFixed(1)} `;
  }
  d += `L${W + 40},${bottom}Z`;
  return <svg width={W} height={H} style={{position: 'absolute', inset: 0}}><path d={d} fill={color} stroke={stroke} strokeWidth={stroke ? 3 : 0} /></svg>;
};

/** Jhansi-style fort: sandstone rampart with merlons, round bastions with chhatris and a gate. Origin top-left of wall. */
export const Fort: React.FC<{x: number; y: number; w: number; h: number; tint?: string; shade?: number; gate?: boolean; flagT?: number; lit?: string; windows?: boolean; fire?: number}> = ({
  x, y, w, h, tint = '#a98d68', shade = 0.0, gate = true, flagT = 0, lit = '#ffd9a0', windows = true, fire = 0,
}) => {
  const id = useId().replace(/:/g, '');
  const mer = Math.floor(w / 44);
  const bastion = (bx: number, bw: number, bh: number, k: number) => (
    <g key={k}>
      <rect x={bx} y={y - bh + h} width={bw} height={bh} fill={`url(#fb${id})`} />
      <rect x={bx - 10} y={y - bh + h - 14} width={bw + 20} height={18} fill={`url(#fw${id})`} />
      {Array.from({length: Math.floor((bw + 20) / 34)}).map((_, i) => <rect key={i} x={bx - 10 + i * 34 + 4} y={y - bh + h - 40} width="22" height="28" fill={`url(#fw${id})`} />)}
      {/* chhatri */}
      <g transform={`translate(${bx + bw / 2},${y - bh + h - 42})`}>
        {[-24, 0, 24].map((px) => <rect key={px} x={px - 3} y="-46" width="6" height="46" fill={tint} />)}
        <path d="M-40,-46 L40,-46 L30,-58 L-30,-58Z" fill={`url(#fw${id})`} />
        <path d="M-32,-58 C-32,-112 32,-112 32,-58Z" fill={`url(#fw${id})`} />
        <path d="M0,-102 L0,-124" stroke={C.gold} strokeWidth="4" />
        <circle cx="0" cy="-126" r="5" fill={C.gold} />
        <path d="M-32,-58 C-32,-112 32,-112 32,-58" stroke={lit} strokeWidth="3" fill="none" opacity="0.5" />
      </g>
      {windows && <path d={`M${bx + bw / 2 - 12},${y - bh + h + 120} l0,-50 c0,-22 24,-22 24,0 l0,50z`} fill="#10080a" />}
      {windows && <path d={`M${bx + bw / 2 - 12},${y - bh + h + 120} l0,-50 c0,-22 24,-22 24,0 l0,50z`} fill={lit} opacity={0.15 + fire * 0.4} />}
    </g>
  );
  return (
    <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
      <defs>
        <linearGradient id={`fw${id}`} x1="0" y1="0" x2="1" y2="0.2">
          <stop offset="0" stopColor={tint} /><stop offset="0.55" stopColor={tint} stopOpacity="0.92" /><stop offset="1" stopColor="#2a1f18" />
        </linearGradient>
        <linearGradient id={`fb${id}`} x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor={lit} stopOpacity="0.5" /><stop offset="0.25" stopColor={tint} /><stop offset="1" stopColor="#1e150f" />
        </linearGradient>
        <pattern id={`stone${id}`} width="64" height="34" patternUnits="userSpaceOnUse">
          <path d="M0,0 L64,0 M0,17 L64,17 M16,0 L16,17 M48,17 L48,34 M0,34 L64,34" stroke="#000" strokeWidth="1.6" opacity="0.2" fill="none" />
        </pattern>
        <linearGradient id={`fvig${id}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#000" stopOpacity="0" /><stop offset="1" stopColor="#000" stopOpacity="0.5" /></linearGradient>
        <radialGradient id={`gateg${id}`} cx="0.5" cy="0.8" r="0.8"><stop offset="0" stopColor="#ffb25a" stopOpacity="0.95" /><stop offset="1" stopColor="#1a0c06" stopOpacity="1" /></radialGradient>
      </defs>
      <g opacity={1 - shade * 0.0}>
        {bastion(x - 30, 170, h + 230, 0)}
        {bastion(x + w - 140, 170, h + 230, 1)}
        {/* main wall */}
        <rect x={x} y={y} width={w} height={h} fill={`url(#fw${id})`} />
        <rect x={x} y={y} width={w} height={h} fill={`url(#stone${id})`} />
        <rect x={x} y={y} width={w} height={h} fill={`url(#fvig${id})`} />
        {Array.from({length: mer}).map((_, i) => <path key={i} d={`M${x + i * 44 + 6},${y} l0,-34 q16,-14 32,0 l0,34Z`} fill={`url(#fw${id})`} />)}
        <rect x={x} y={y - 6} width={w} height={10} fill="#00000040" />
        {gate && (
          <g>
            <path d={`M${x + w / 2 - 110},${y + h} L${x + w / 2 - 110},${y + h * 0.42} C${x + w / 2 - 110},${y + h * 0.05} ${x + w / 2 + 110},${y + h * 0.05} ${x + w / 2 + 110},${y + h * 0.42} L${x + w / 2 + 110},${y + h}Z`} fill={`url(#gateg${id})`} />
            <path d={`M${x + w / 2 - 128},${y + h} L${x + w / 2 - 128},${y + h * 0.4} C${x + w / 2 - 128},${y - h * 0.05} ${x + w / 2 + 128},${y - h * 0.05} ${x + w / 2 + 128},${y + h * 0.4} L${x + w / 2 + 128},${y + h}`} stroke="#2a1f18" strokeWidth="18" fill="none" />
            <path d={`M${x + w / 2 - 128},${y + h} L${x + w / 2 - 128},${y + h * 0.4} C${x + w / 2 - 128},${y - h * 0.05} ${x + w / 2 + 128},${y - h * 0.05} ${x + w / 2 + 128},${y + h * 0.4}`} stroke={lit} strokeWidth="4" fill="none" opacity="0.5" />
          </g>
        )}
        {/* flag on bastion */}
        <g transform={`translate(${x + 55},${y - h - 190})`}>
          <rect x="-2" y="-10" width="5" height="120" fill="#2a1a10" />
          <path d={`M3,-4 C${40 + Math.sin(flagT * 4) * 8},${-12 + Math.sin(flagT * 5) * 5} ${72 + Math.sin(flagT * 4 + 1) * 10},${10} ${110 + Math.sin(flagT * 4.5) * 12},${0} L${110 + Math.sin(flagT * 4.5) * 12},${56} C${72 + Math.sin(flagT * 4 + 1) * 10},${66} ${40},${44 + Math.sin(flagT * 5) * 5} 3,52Z`} fill={C.saffron} stroke={C.gold} strokeWidth="3" />
        </g>
      </g>
    </svg>
  );
};

/** cusped arch opening (Mughal/Rajput) */
export const archPath = (cx: number, top: number, bottom: number, half: number) => {
  const sh = top + (bottom - top) * 0.28;
  return `M${cx - half},${bottom} L${cx - half},${sh + 60} C${cx - half},${sh + 20} ${cx - half * 0.55},${sh - 6} ${cx - half * 0.3},${sh - 40} C${cx - half * 0.15},${sh - 66} ${cx - 8},${top + 10} ${cx},${top} C${cx + 8},${top + 10} ${cx + half * 0.15},${sh - 66} ${cx + half * 0.3},${sh - 40} C${cx + half * 0.55},${sh - 6} ${cx + half},${sh + 20} ${cx + half},${sh + 60} L${cx + half},${bottom}Z`;
};

export const Lamp: React.FC<{x: number; y: number; t: number; seed?: number; size?: number; hang?: number}> = ({x, y, t, seed = 0, size = 1, hang = 120}) => {
  const fl = 0.85 + 0.15 * Math.sin(t * 9 + seed) * Math.sin(t * 3.7 + seed * 2);
  const id = useId().replace(/:/g, '');
  return (
    <svg width={W} height={H} style={{position: 'absolute', inset: 0, overflow: 'visible'}}>
      <defs><radialGradient id={`lg${id}`}><stop offset="0" stopColor="#ffcf7a" stopOpacity="0.85" /><stop offset="0.4" stopColor="#ff9a3a" stopOpacity="0.28" /><stop offset="1" stopColor="#ff7a1a" stopOpacity="0" /></radialGradient></defs>
      <g transform={`translate(${x},${y}) scale(${size})`}>
        <circle cx="0" cy={hang} r={260 * fl} fill={`url(#lg${id})`} style={{mixBlendMode: 'screen'}} />
        {hang > 0 && <line x1="0" y1="0" x2="0" y2={hang - 30} stroke={C.goldDeep} strokeWidth="3" />}
        <path d={`M-26,${hang - 26} L26,${hang - 26} L20,${hang + 14} C10,${hang + 24} -10,${hang + 24} -20,${hang + 14}Z`} fill={C.gold} stroke={C.goldDeep} strokeWidth="2" />
        <ellipse cx="0" cy={hang - 8 + (1 - fl) * 3} rx="6" ry={14 * fl} fill="#fff6c8" />
      </g>
    </svg>
  );
};

export const Smoke: React.FC<{x: number; y: number; t: number; color?: string; count?: number; spread?: number; rise?: number; seed?: number; size?: number; opacity?: number}> = ({x, y, t, color = '70,60,60', count = 8, spread = 80, rise = 380, seed = 1, size = 60, opacity = 0.55}) => {
  const id = useId().replace(/:/g, '');
  const r = rng(seed * 17);
  return (
    <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
      <defs><radialGradient id={`sm${id}`}><stop offset="0" stopColor={`rgb(${color})`} stopOpacity="0.8" /><stop offset="1" stopColor={`rgb(${color})`} stopOpacity="0" /></radialGradient></defs>
      {Array.from({length: count}).map((_, i) => {
        const life = ((t * 0.5 + r()) % 1);
        const px = x + (r() - 0.5) * spread + Math.sin(life * 4 + i) * 40 * life + life * 60;
        const py = y - life * rise;
        const s = size * (0.6 + life * 2.2);
        return <circle key={i} cx={px} cy={py} r={s} fill={`url(#sm${id})`} opacity={opacity * Math.sin(Math.PI * life)} />;
      })}
    </svg>
  );
};

export const Cannon: React.FC<{x: number; y: number; scale?: number; flip?: boolean; recoil?: number; tint?: string}> = ({x, y, scale = 1, flip = false, recoil = 0, tint = '#3a3430'}) => (
  <g transform={`translate(${x},${y}) scale(${flip ? -scale : scale},${scale})`}>
    <g transform={`translate(${-recoil * 26},0)`}>
      <path d="M-170,-70 L90,-96 L100,-52 L-170,-30Z" fill={tint} />
      <path d="M-170,-70 L90,-96" stroke="#9a8e80" strokeWidth="4" opacity="0.6" />
      <rect x="86" y="-104" width="30" height="58" rx="8" fill="#4a423c" />
      <circle cx="-176" cy="-50" r="18" fill={tint} />
    </g>
    <path d="M-120,-40 L60,-60 L70,-20 L-110,0Z" fill="#4a2f1a" />
    <g><circle cx="-30" cy="-6" r="62" fill="#3a2414" stroke="#1a0f08" strokeWidth="8" />
      <circle cx="-30" cy="-6" r="14" fill="#1a0f08" />
      {[0, 45, 90, 135].map((a) => <line key={a} x1="-30" y1="-6" x2={-30 + Math.cos((a * Math.PI) / 180) * 56} y2={-6 + Math.sin((a * Math.PI) / 180) * 56} stroke="#1a0f08" strokeWidth="5" />)}</g>
  </g>
);

export const Flash: React.FC<{x: number; y: number; k: number; color?: string; size?: number}> = ({x, y, k, color = '255,190,90', size = 260}) => {
  if (k <= 0 || k >= 1) return null;
  const s = size * (0.4 + k);
  return (
    <svg width={W} height={H} style={{position: 'absolute', inset: 0, mixBlendMode: 'screen'}}>
      <defs><radialGradient id="flashg"><stop offset="0" stopColor="#fff" stopOpacity="1" /><stop offset="0.3" stopColor={`rgb(${color})`} stopOpacity="0.8" /><stop offset="1" stopColor={`rgb(${color})`} stopOpacity="0" /></radialGradient></defs>
      <circle cx={x} cy={y} r={s} fill="url(#flashg)" opacity={1 - k} />
    </svg>
  );
};

/** hanging silk drape / banner with a gentle wave */
export const Drape: React.FC<{x: number; y: number; w: number; h: number; color: string; t: number; seed?: number}> = ({x, y, w, h, color, t, seed = 0}) => {
  const pts = Array.from({length: 7}).map((_, i) => {
    const k = i / 6;
    return `${x + k * w},${y + h + Math.sin(t * 1.6 + seed + i) * 14 + (i % 2 ? 24 : 0)}`;
  });
  return (
    <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
      <path d={`M${x},${y} L${x + w},${y} L${pts.slice().reverse().join(' L')} Z`} fill={color} />
      <path d={`M${x},${y} L${x + w},${y}`} stroke={C.gold} strokeWidth="8" />
    </svg>
  );
};
