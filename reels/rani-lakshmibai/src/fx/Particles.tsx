import React from 'react';
import {useCurrentFrame} from 'remotion';
import {rng, W, H} from '../theme';

type Kind = 'ember' | 'dust' | 'petal' | 'spark' | 'ash' | 'firefly';
export const Particles: React.FC<{kind?: Kind; count?: number; seed?: number; color?: string; speed?: number; size?: number | [number, number]; dir?: [number, number]; area?: [number, number, number, number]; opacity?: number; sway?: number}> = ({
  kind = 'dust', count = 40, seed = 1, color = '#ffd9a0', speed = 1, size = [2, 6], dir = [0, -1], area = [0, 0, W, H], opacity = 1, sway = 1,
}) => {
  const f = useCurrentFrame();
  const r = rng(seed * 977);
  const sz2: [number, number] = typeof size === 'number' ? [size * 0.6, size * 1.4] : size;
  const items = [];
  for (let i = 0; i < count; i++) {
    const x0 = r(), y0 = r(), sz = sz2[0] + r() * (sz2[1] - sz2[0]), sp = 0.5 + r() * 1.0, ph = r() * 6.28, tw = r();
    const t = f / 30;
    const px = ((x0 + (dir[0] * sp * speed * t) / 10 + 10) % 1);
    const py = ((y0 + (dir[1] * sp * speed * t) / 10 + 10) % 1);
    const x = area[0] + px * area[2] + Math.sin(t * (1 + tw) + ph) * 22 * sway;
    const y = area[1] + py * area[3];
    const edge = Math.min(px, 1 - px, py, 1 - py);
    const fade = Math.min(1, edge * 8);
    const flick = kind === 'firefly' || kind === 'spark' ? 0.5 + 0.5 * Math.sin(t * (4 + tw * 6) + ph) : 1;
    const o = opacity * fade * flick * (0.45 + 0.55 * tw);
    if (kind === 'petal') {
      items.push(
        <g key={i} transform={`translate(${x},${y}) rotate(${t * 60 * (tw + 0.3) + ph * 50}) scale(${1},${0.55 + 0.45 * Math.sin(t * 3 + ph)})`} opacity={o}>
          <path d={`M0,${-sz * 1.6} C${sz},${-sz * 0.6} ${sz},${sz} 0,${sz * 1.6} C${-sz},${sz} ${-sz},${-sz * 0.6} 0,${-sz * 1.6}Z`} fill={color} />
        </g>,
      );
    } else {
      items.push(
        <g key={i} opacity={o}>
          <circle cx={x} cy={y} r={sz * (kind === 'dust' ? 1 : 2.6)} fill={color} opacity={kind === 'dust' ? 0.5 : 0.18} />
          {kind !== 'dust' && <circle cx={x} cy={y} r={sz * (kind === 'ash' ? 0.8 : 0.55)} fill={kind === 'ember' || kind === 'spark' ? '#fff3c4' : color} />}
        </g>,
      );
    }
  }
  return <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} style={{position: 'absolute', inset: 0, pointerEvents: 'none'}}>{items}</svg>;
};
