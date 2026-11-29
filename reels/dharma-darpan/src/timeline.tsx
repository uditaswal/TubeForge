import React, {createContext, useContext} from 'react';
import {useCurrentFrame} from 'remotion';
import data from './data/timeline.json';

export const TL = data as unknown as {fps: number; totalFrames: number; overlap: number; scenes: {id: number; from: number; to: number}[]};
export const OVERLAP = TL.overlap || 12; // frames a scene starts before its nominal start (cross-dissolve)

const Ctx = createContext({from: 0, to: 0, lead: 0});
export const SceneProvider: React.FC<{from: number; to: number; lead: number; children: React.ReactNode}> = ({from, to, lead, children}) => (
  <Ctx.Provider value={{from, to, lead}}>{children}</Ctx.Provider>
);
/** t: seconds since the scene's nominal start; p: 0..1 progress through the scene (overlap included at both ends, clamped). */
export function useScene() {
  const frame = useCurrentFrame();
  const {from, to, lead} = useContext(Ctx);
  const dur = (to - from) / TL.fps;
  const t = (frame - lead) / TL.fps;
  return {f: frame, t, dur, p: Math.max(0, Math.min(1, t / dur))};
}
