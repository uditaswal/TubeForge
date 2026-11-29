import React, {createContext, useContext} from 'react';

export type Tod = 'dawn' | 'day' | 'dusk' | 'night';
/** per scene: the time of day the plan asks for and the one the template was drawn in. Sky and sun recolour when they differ. */
export const TodCtx = createContext<{tod?: Tod; native?: Tod}>({});
export function useSkyOverride(): Tod | undefined {
  const {tod, native} = useContext(TodCtx);
  return tod && native && tod !== native ? tod : undefined;
}
export const SKY_STOPS: Record<Tod, [number, string][]> = {
  dawn: [[0, '#2b3a6b'], [0.3, '#c97d8f'], [0.48, '#ffd7a0'], [1, '#3a2a22']],
  day: [[0, '#4a86c8'], [0.42, '#a8d4f0'], [0.55, '#e3f0fa'], [1, '#4f6a3a']],
  dusk: [[0, '#0a1f3d'], [0.22, '#2c4570'], [0.4, '#c9774a'], [0.5, '#ffd08a'], [1, '#2a1a12']],
  night: [[0, '#04081a'], [0.35, '#122550'], [0.5, '#1d3466'], [1, '#07090f']],
};
export const SUN_LOOK: Record<Tod, {core: string; glow: string}> = {
  dawn: {core: '#ffe2b8', glow: '255,170,130'}, day: {core: '#fffbe8', glow: '255,240,200'},
  dusk: {core: '#fff4d0', glow: '255,190,90'}, night: {core: '#e8f0ff', glow: '150,180,255'},
};
