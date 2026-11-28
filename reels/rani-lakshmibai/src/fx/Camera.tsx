import React from 'react';
import {useCurrentFrame} from 'remotion';
import {clamp, easeInOut, W, H} from '../theme';

type V = [number, number, number]; // scale, x, y (px, relative to centre)
export const Camera: React.FC<{from: V; to: V; start?: number; end: number; shake?: number; roll?: number; children: React.ReactNode}> = ({from, to, start = 0, end, shake = 0, roll = 0, children}) => {
  const f = useCurrentFrame();
  const k = easeInOut(clamp((f - start) / Math.max(end - start, 1)));
  const s = from[0] + (to[0] - from[0]) * k;
  const x = from[1] + (to[1] - from[1]) * k + shake * (Math.sin(f * 0.37) * 3 + Math.sin(f * 0.91 + 1) * 1.6);
  const y = from[2] + (to[2] - from[2]) * k + shake * (Math.cos(f * 0.31) * 3 + Math.sin(f * 1.13) * 1.4);
  const r = roll * Math.sin(f * 0.05);
  return (
    <div style={{position: 'absolute', inset: 0, overflow: 'hidden'}}>
      <div style={{position: 'absolute', width: W, height: H, transformOrigin: '50% 50%', transform: `translate(${x}px, ${y}px) scale(${s}) rotate(${r}deg)`}}>{children}</div>
    </div>
  );
};
