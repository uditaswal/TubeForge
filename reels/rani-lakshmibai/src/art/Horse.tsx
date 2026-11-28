import React, {useId} from 'react';

/**
 * Front-facing war horse (charging toward camera). Local origin: ground, centred. Height to ears ~ 640.
 * `phase` drives the gallop; `rear` (0..1) lifts the forelegs and head for the heroic rear-up.
 * Layers: <Horse layer="back"/> (body + hind) then rider, then <Horse layer="front"/> (neck, head, forelegs).
 */
export const Horse: React.FC<{phase: number; rear?: number; layer: 'back' | 'front'; x?: number; y?: number; scale?: number; light?: string; dark?: boolean; t?: number}> = ({
  phase, rear = 0, layer, x = 0, y = 0, scale = 1, light = '#ffd9a0', dark = false, t = 0,
}) => {
  const id = useId().replace(/:/g, '');
  const cyc = (o: number) => Math.sin(phase + o);
  const lift = (o: number) => Math.max(0, cyc(o)) * (1 - rear) + rear * 0.9;
  const bob = Math.abs(Math.sin(phase)) * 10 * (1 - rear);
  const tilt = rear * -9;
  const body = dark ? ['#3a2a28', '#1a100f', '#0a0605'] : ['#6b3a22', '#3b1d10', '#1c0c06'];

  const foreleg = (s: number, o: number) => {
    const l = lift(o);
    const kneeY = -150 - l * 105;
    const hoofY = -l * 150 - (rear > 0 ? rear * 60 : 0);
    const kneeX = s * (62 + l * 10 + rear * 14);
    const hoofX = s * (66 + l * 18 - rear * 8);
    return (
      <g key={s}>
        <path d={`M${s * 52},-290 C${s * 74},-250 ${kneeX + s * 12},-200 ${kneeX + s * 12},${kneeY} L${kneeX - s * 12},${kneeY} C${s * 40},-210 ${s * 28},-250 ${s * 20},-290Z`} fill={`url(#horseg${id})`} />
        <path d={`M${kneeX + s * 11},${kneeY} C${kneeX + s * 14},${(kneeY + hoofY) / 2} ${hoofX + s * 11},${hoofY - 40} ${hoofX + s * 9},${hoofY - 22} L${hoofX - s * 9},${hoofY - 22} C${hoofX - s * 10},${hoofY - 40} ${kneeX - s * 11},${(kneeY + hoofY) / 2} ${kneeX - s * 11},${kneeY}Z`} fill={`url(#horseg${id})`} />
        <path d={`M${hoofX - s * 11},${hoofY - 24} L${hoofX + s * 11},${hoofY - 24} L${hoofX + s * 14},${hoofY} L${hoofX - s * 14},${hoofY}Z`} fill="#16100c" />
        <rect x={hoofX - 12} y={hoofY - 34} width="24" height="9" rx="3" fill="#e8dcc0" opacity="0.8" />
      </g>
    );
  };

  return (
    <g transform={`translate(${x},${y}) scale(${scale})`}>
      <defs>
        <radialGradient id={`horseb${id}`} cx="0.35" cy="0.3" r="0.9"><stop offset="0" stopColor={body[0]} /><stop offset="0.55" stopColor={body[1]} /><stop offset="1" stopColor={body[2]} /></radialGradient>
        <linearGradient id={`horseg${id}`} x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor={body[0]} /><stop offset="0.5" stopColor={body[1]} /><stop offset="1" stopColor={body[2]} /></linearGradient>
        <linearGradient id={`horsen${id}`} x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor={body[1]} /><stop offset="0.35" stopColor={body[0]} /><stop offset="1" stopColor={body[2]} /></linearGradient>
        <filter id={`hs${id}`}><feGaussianBlur stdDeviation="4" /></filter>
        <linearGradient id={`cloth${id}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#b3202b" /><stop offset="1" stopColor="#5e0f1b" /></linearGradient>
      </defs>

      {layer === 'back' && (
        <g transform={`translate(0,${-bob}) rotate(${tilt} 0 -250)`}>
          <ellipse cx="0" cy="4" rx="190" ry="26" fill="#000" opacity="0.4" filter={`url(#hs${id})`} />
          {/* hind legs (behind, darker) */}
          {[-1, 1].map((s) => {
            const l = lift(1.8 + (s > 0 ? 0.9 : 0)) * (1 - rear);
            return (
              <g key={s} opacity="0.95">
                <path d={`M${s * 120},-330 C${s * 160},-250 ${s * 150},-160 ${s * 132},${-60 - l * 70} L${s * 100},${-60 - l * 70} C${s * 104},-170 ${s * 90},-250 ${s * 70},-330Z`} fill={`url(#horseg${id})`} />
                <path d={`M${s * 132},${-62 - l * 70} L${s * 100},${-62 - l * 70} L${s * 102},${-l * 70} L${s * 136},${-l * 70}Z`} fill="#16100c" />
              </g>
            );
          })}
          {/* barrel */}
          <ellipse cx="0" cy="-330" rx="150" ry="190" fill={`url(#horseb${id})`} />
          {/* rump / hip highlights */}
          <ellipse cx="-70" cy="-420" rx="40" ry="70" fill={light} opacity="0.1" filter={`url(#hs${id})`} />
          {/* saddle cloth + saddle */}
          <path d="M-125,-440 C-60,-486 60,-486 125,-440 L140,-340 C60,-310 -60,-310 -140,-340Z" fill={`url(#cloth${id})`} />
          <path d="M-125,-440 C-60,-486 60,-486 125,-440" stroke="#ffc93c" strokeWidth="7" fill="none" />
          <path d="M-136,-352 C-60,-324 60,-324 136,-352" stroke="#ffc93c" strokeWidth="4" fill="none" strokeDasharray="14 8" />
          <path d="M-70,-470 C-20,-492 20,-492 70,-470 L60,-430 C20,-446 -20,-446 -60,-430Z" fill="#3a2414" />
        </g>
      )}

      {layer === 'front' && (
        <g transform={`translate(0,${-bob}) rotate(${tilt} 0 -250)`}>
          {/* chest */}
          <path d="M-130,-300 C-150,-230 -118,-170 -52,-150 L52,-150 C118,-170 150,-230 130,-300 C100,-370 -100,-370 -130,-300Z" fill={`url(#horseb${id})`} />
          <path d="M-100,-250 C-60,-200 60,-200 100,-250" stroke="#000" strokeWidth="3" opacity="0.3" fill="none" />
          {/* forelegs */}
          {foreleg(-1, 0)}
          {foreleg(1, Math.PI)}
          {/* neck */}
          <g transform={`rotate(${rear * 6} 0 -330)`}>
            <path d={`M-96,-330 C-100,-420 -80,-500 -${50 - rear * 4},-${560 + rear * 40} L${50 - rear * 4},-${560 + rear * 40} C80,-500 100,-420 96,-330Z`} fill={`url(#horsen${id})`} />
            {/* mane */}
            {Array.from({length: 9}).map((_, i) => {
              const yy = -350 - i * 26 - rear * i * 4;
              const sw = Math.sin(phase * 1.3 + i * 0.7) * 10 + Math.sin(t * 2 + i) * 4;
              return <path key={i} d={`M${-44 + i * 2},${yy} C${-84 + sw},${yy + 8} ${-104 + sw * 1.4},${yy + 40} ${-96 + sw * 1.6},${yy + 66} C${-80 + sw},${yy + 40} ${-60},${yy + 20} ${-34},${yy - 6}Z`} fill="#0d0706" />;
            })}
            {Array.from({length: 9}).map((_, i) => {
              const yy = -350 - i * 26 - rear * i * 4;
              const sw = Math.sin(phase * 1.3 + i * 0.7 + 1) * 10;
              return <path key={'b' + i} d={`M${44 - i * 2},${yy} C${84 + sw},${yy + 8} ${104 + sw * 1.4},${yy + 40} ${96 + sw * 1.6},${yy + 66} C${80 + sw},${yy + 40} ${60},${yy + 20} ${34},${yy - 6}Z`} fill="#0d0706" />;
            })}
            {/* head */}
            <g transform={`translate(0,${-rear * 18})`}>
              <path d="M-14,-668 L-52,-714 L-34,-640Z" fill={`url(#horseg${id})`} />
              <path d="M14,-668 L52,-714 L34,-640Z" fill={`url(#horseg${id})`} />
              <path d="M-52,-700 C-52,-640 -62,-560 -40,-500 C-34,-470 -24,-452 0,-452 C24,-452 34,-470 40,-500 C62,-560 52,-640 52,-700 C26,-720 -26,-720 -52,-700Z" fill={`url(#horsen${id})`} />
              {/* blaze */}
              <path d="M-9,-700 C-12,-620 -14,-560 -16,-500 L16,-500 C14,-560 12,-620 9,-700Z" fill="#f1e6d2" opacity="0.9" />
              {/* eyes */}
              <ellipse cx="-47" cy="-650" rx="9" ry="12" fill="#0a0504" /><ellipse cx="47" cy="-650" rx="9" ry="12" fill="#0a0504" />
              <circle cx="-49" cy="-654" r="3" fill="#fff" opacity="0.8" /><circle cx="45" cy="-654" r="3" fill="#fff" opacity="0.8" />
              {/* nostrils */}
              <ellipse cx="-17" cy="-468" rx="9" ry="12" fill="#0a0504" /><ellipse cx="17" cy="-468" rx="9" ry="12" fill="#0a0504" />
              {/* bridle */}
              <path d="M-50,-650 C-48,-600 -46,-560 -42,-530 M50,-650 C48,-600 46,-560 42,-530" stroke="#ffc93c" strokeWidth="4" fill="none" />
              <path d="M-42,-520 L42,-520" stroke="#b3202b" strokeWidth="10" />
              <path d="M-42,-520 L42,-520" stroke="#ffc93c" strokeWidth="3" strokeDasharray="4 6" />
              
              <circle cx="0" cy="-690" r="9" fill="#b3202b" stroke="#ffc93c" strokeWidth="3" />
              {/* highlight */}
              <path d="M-40,-690 C-44,-620 -46,-560 -36,-510" stroke={light} strokeWidth="5" opacity="0.4" fill="none" filter={`url(#hs${id})`} />
            </g>
          </g>
        </g>
      )}
    </g>
  );
};
