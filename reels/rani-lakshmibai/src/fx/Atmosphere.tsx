import React from 'react';
import {useCurrentFrame} from 'remotion';
import {W, H, rng} from '../theme';

export const Vignette: React.FC<{strength?: number; color?: string}> = ({strength = 0.7, color = '0,0,0'}) => (
  <div style={{position: 'absolute', inset: 0, background: `radial-gradient(ellipse 75% 62% at 50% 48%, rgba(${color},0) 40%, rgba(${color},${strength}) 100%)`, pointerEvents: 'none'}} />
);

export const Grain: React.FC<{opacity?: number}> = ({opacity = 0.16}) => {
  const f = useCurrentFrame();
  const seed = Math.floor(f / 2) % 24;
  return (
    <svg width={W} height={H} style={{position: 'absolute', inset: 0, mixBlendMode: 'overlay', opacity, pointerEvents: 'none'}}>
      <filter id="grainf" x="0" y="0" width="100%" height="100%">
        <feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves={2} seed={seed} stitchTiles="stitch" />
        <feColorMatrix type="saturate" values="0" />
      </filter>
      <rect width={W} height={H} filter="url(#grainf)" />
    </svg>
  );
};

/** Volumetric light shafts from a point */
export const Rays: React.FC<{x: number; y: number; color?: string; count?: number; spread?: number; angle?: number; length?: number; opacity?: number; seed?: number}> = ({
  x, y, color = '255,214,140', count = 9, spread = 70, angle = 90, length = 2400, opacity = 0.22, seed = 3,
}) => {
  const f = useCurrentFrame() / 30;
  const r = rng(seed);
  const rays = [];
  for (let i = 0; i < count; i++) {
    const a = angle - spread / 2 + (spread * (i + r() * 0.6)) / count;
    const w = 1.2 + r() * 3.2;
    const o = opacity * (0.45 + 0.55 * Math.abs(Math.sin(f * (0.25 + r() * 0.4) + i)));
    const a1 = ((a - w) * Math.PI) / 180, a2 = ((a + w) * Math.PI) / 180;
    rays.push(
      <polygon key={i} points={`${x},${y} ${x + Math.cos(a1) * length},${y + Math.sin(a1) * length} ${x + Math.cos(a2) * length},${y + Math.sin(a2) * length}`} fill={`url(#rayg${seed})`} opacity={o} />,
    );
  }
  return (
    <svg width={W} height={H} style={{position: 'absolute', inset: 0, mixBlendMode: 'screen', pointerEvents: 'none'}}>
      <defs>
        <radialGradient id={`rayg${seed}`} cx={x} cy={y} r={length} gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor={`rgb(${color})`} stopOpacity="0.9" />
          <stop offset="0.6" stopColor={`rgb(${color})`} stopOpacity="0.18" />
          <stop offset="1" stopColor={`rgb(${color})`} stopOpacity="0" />
        </radialGradient>
      </defs>
      {rays}
    </svg>
  );
};

/** drifting fog bands for depth */
export const Fog: React.FC<{y: number; h?: number; color?: string; opacity?: number; speed?: number; seed?: number}> = ({y, h = 420, color = '255,230,200', opacity = 0.3, speed = 12, seed = 1}) => {
  const f = useCurrentFrame() / 30;
  const r = rng(seed);
  const blobs = [];
  for (let i = 0; i < 7; i++) {
    const bx = ((r() * 1600 + f * speed * (0.6 + r())) % 1700) - 300;
    blobs.push(<ellipse key={i} cx={bx} cy={y + (r() - 0.5) * h * 0.5} rx={260 + r() * 260} ry={h * (0.28 + r() * 0.2)} fill={`url(#fog${seed})`} />);
  }
  return (
    <svg width={W} height={H} style={{position: 'absolute', inset: 0, opacity, pointerEvents: 'none'}}>
      <defs><radialGradient id={`fog${seed}`}><stop offset="0" stopColor={`rgb(${color})`} stopOpacity="0.9" /><stop offset="1" stopColor={`rgb(${color})`} stopOpacity="0" /></radialGradient></defs>
      {blobs}
    </svg>
  );
};

export const Grade: React.FC<{warm?: string; shadow?: string; amount?: number}> = ({warm = '255,160,60', shadow = '10,40,70', amount = 0.22}) => (
  <>
    <div style={{position: 'absolute', inset: 0, background: `linear-gradient(180deg, rgba(${shadow},${amount}) 0%, rgba(${warm},${amount * 0.9}) 100%)`, mixBlendMode: 'soft-light', pointerEvents: 'none'}} />
  </>
);
