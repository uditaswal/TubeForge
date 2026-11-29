import React from 'react';
import {W, rng} from '../theme';
import {D} from '../palette';

/** A ridge: a polygon along a jagged skyline, filled down to `bottom`. */
export const Ridge: React.FC<{y: number; amp: number; seed: number; fill: string; bottom: number; snow?: boolean; step?: number; x0?: number; x1?: number}> = ({y, amp, seed, fill, bottom, snow, step = 90, x0 = -80, x1 = W + 80}) => {
  const r = rng(seed);
  const pts: [number, number][] = [];
  for (let x = x0; x <= x1; x += step) pts.push([x, y - r() * amp - (Math.sin(x * 0.006 + seed) * amp) * 0.35]);
  const line = pts.map(([a, b]) => `${a},${b}`).join(' ');
  const caps = snow ? pts.map(([a, b], i) => (i % 2 === 0 && b < y - amp * 0.62 ? <polygon key={i} points={`${a - 52},${b + 62} ${a},${b} ${a + 52},${b + 62} ${a + 14},${b + 44} ${a - 18},${b + 66}`} fill={D.snow} opacity="0.92" /> : null)) : null;
  return <g><polygon points={`${x0},${bottom} ${line} ${x1},${bottom}`} fill={fill} />{caps}</g>;
};

/** Layered nagara temple: stepped shikhara, mandapa, pillars, kalasha and flag. `glow` warms the doorway. */
export const Temple: React.FC<{x: number; y: number; s?: number; glow?: number; flag?: number}> = ({x, y, s = 1, glow = 0.6, flag = 0}) => (
  <g transform={`translate(${x} ${y}) scale(${s})`}>
    <rect x="-250" y="-20" width="500" height="32" fill={D.stoneDark} /><rect x="-225" y="-46" width="450" height="30" fill={D.stone} />
    <rect x="-190" y="-230" width="380" height="190" fill={D.stone} />
    {[-150, -75, 0, 75, 150].map((px) => <g key={px}><rect x={px - 11} y="-224" width="22" height="180" fill={D.stoneDark} opacity="0.55" /><rect x={px - 15} y="-232" width="30" height="12" fill={D.stoneDark} /></g>)}
    <path d="M-52,-44 L-52,-150 C-52,-196 52,-196 52,-150 L52,-44Z" fill={D.brown} /><path d="M-40,-44 L-40,-148 C-40,-182 40,-182 40,-148 L40,-44Z" fill={D.ember} opacity={glow} />
    <polygon points="-200,-230 200,-230 150,-300 -150,-300" fill={D.stone} />
    {[0, 1, 2, 3, 4].map((i) => <polygon key={i} points={`${-130 + i * 16},${-300 - i * 58} ${130 - i * 16},${-300 - i * 58} ${112 - i * 16},${-358 - i * 58} ${-112 + i * 16},${-358 - i * 58}`} fill={i % 2 ? D.stone : D.stoneDark} />)}
    <polygon points="-52,-590 52,-590 20,-690 -20,-690" fill={D.stone} />
    <ellipse cx="0" cy="-704" rx="26" ry="18" fill={D.goldDeep} /><circle cx="0" cy="-735" r="12" fill={D.gold} />
    <g transform={`rotate(${Math.sin(flag) * 4} 0 -760)`}><line x1="0" y1="-720" x2="0" y2="-800" stroke={D.goldDeep} strokeWidth="5" /><polygon points="0,-798 62,-784 0,-768" fill={D.saffron} /></g>
  </g>
);

/** A banyan: wide canopy of leaf blobs, hanging aerial roots, a thick trunk. */
export const Banyan: React.FC<{x: number; y: number; s?: number; sway?: number}> = ({x, y, s = 1, sway = 0}) => {
  const r = rng(41);
  const blobs = [];
  for (let i = 0; i < 38; i++) blobs.push(<ellipse key={i} cx={(r() - 0.5) * 760} cy={-520 - r() * 300} rx={130 + r() * 130} ry={80 + r() * 80} fill={r() > 0.5 ? D.leaf : D.leafDeep} opacity={0.92} />);
  const light = [];
  for (let i = 0; i < 16; i++) light.push(<ellipse key={i} cx={(r() - 0.5) * 700} cy={-560 - r() * 260} rx={60 + r() * 70} ry={34 + r() * 40} fill={D.leafLight} opacity={0.55} />);
  const roots = [];
  for (let i = 0; i < 14; i++) { const rx = (r() - 0.5) * 700; roots.push(<path key={i} d={`M${rx},-470 C${rx + Math.sin(sway + i) * 12},-300 ${rx - 8},-160 ${rx + (r() - 0.5) * 20},0`} stroke={D.brown} strokeWidth={3 + r() * 5} fill="none" opacity="0.8" />); }
  return (
    <g transform={`translate(${x} ${y}) scale(${s})`}>
      <path d="M-70,0 C-60,-170 -50,-330 -30,-520 L40,-520 C60,-330 70,-170 90,0Z" fill={D.brown} />
      {roots}{blobs}{light}
    </g>
  );
};

/** Palm-leaf manuscripts stacked on a desk, with an oil lamp (flame flickers with `t`). */
export const Manuscripts: React.FC<{t: number}> = ({t}) => (
  <g>
    <rect x="60" y="1280" width="960" height="40" fill={D.brown} /><rect x="60" y="1320" width="960" height="560" fill={D.earth} />
    <rect x="60" y="1296" width="960" height="12" fill={D.sand} opacity="0.6" />
    {[0, 1, 2, 3, 4].map((i) => <g key={i} transform={`rotate(${(i - 2) * 1.2} 420 1240)`}><rect x={120 + i * 8} y={1180 - i * 26} width="520" height="52" rx="12" fill={i % 2 ? D.sand : '#e7c98a'} stroke={D.brown} strokeWidth="3" />{[0, 1, 2, 3, 4, 5].map((k) => <rect key={k} x={170 + i * 8 + k * 70} y={1196 - i * 26} width="36" height="6" rx="3" fill={D.brown} opacity="0.5" />)}</g>)}
    <line x1="150" y1="1088" x2="610" y2="1088" stroke={D.ochre} strokeWidth="8" />
    <path d="M740,1280 L720,1190 C720,1160 830,1160 830,1190 L810,1280Z" fill={D.goldDeep} /><ellipse cx="775" cy="1180" rx="64" ry="14" fill={D.gold} />
    <path d="M775,1168 C752,1128 770,1100 775,1068 C792,1104 800,1134 775,1168Z" fill={D.saffron} transform={`scale(${1 + Math.sin(t * 17) * 0.05} ${1 + Math.sin(t * 11) * 0.08})`} style={{transformOrigin: '775px 1168px'}} />
    <path d="M775,1156 C766,1136 775,1120 775,1104 C784,1124 786,1140 775,1156Z" fill={D.goldPale} />
    {[0, 1, 2].map((i) => <path key={i} d={`M${900 + i * 20},1280 C${880 + Math.sin(t * 2 + i) * 30},1180 ${930 + Math.cos(t * 1.7 + i) * 30},1090 ${900 + Math.sin(t + i) * 40},980`} stroke="rgba(255,235,200,0.35)" strokeWidth="14" fill="none" strokeLinecap="round" />)}
  </g>
);
