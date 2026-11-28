// Minimal stand-in for the Remotion APIs the reel uses, so unmodified TSX runs inside a HyperFrames page.
// HyperFrames seeks a paused GSAP timeline; each seek re-renders React synchronously, so a frame is a pure function of time.
import React, {createContext, useContext} from 'react';

let current = 0;
/** Single-scene mode (spike entry): no provider, the module frame is used. */
export const setFrame = (frame: number) => { current = frame; };
const FrameCtx = createContext(-1);
export const FrameProvider = FrameCtx.Provider;
export const useCurrentFrame = () => { const f = useContext(FrameCtx); return f === -1 ? current : f; };

type Style = React.CSSProperties;
export const AbsoluteFill: React.FC<{style?: Style; children?: React.ReactNode}> = ({style, children}) =>
  React.createElement('div', {style: {position: 'absolute', left: 0, top: 0, right: 0, bottom: 0, display: 'flex', flexDirection: 'column', ...style}}, children);

/** Like Remotion's Sequence: children see a local frame (global - from) and are not rendered outside [from, from + durationInFrames). */
export const Sequence: React.FC<{from?: number; durationInFrames?: number; name?: string; children?: React.ReactNode}> = ({from = 0, durationInFrames = Infinity, children}) => {
  const local = useCurrentFrame() - from;
  return local >= 0 && local < durationInFrames ? React.createElement(FrameCtx.Provider, {value: local}, children) : null;
};

export const Audio: React.FC<{src?: string}> = () => null; // audio is muxed from the mastered mix, not played by the page
export const staticFile = (path: string) => `assets/${path}`;
export const delayRender = (_label?: string) => 0;
export const continueRender = (_handle?: number) => {};

export function interpolate(input: number, inputRange: number[], outputRange: number[], options: {extrapolateLeft?: 'clamp' | 'extend'; extrapolateRight?: 'clamp' | 'extend'} = {}): number {
  const last = inputRange.length - 1;
  if (input <= inputRange[0]) return options.extrapolateLeft === 'clamp' ? outputRange[0] : outputRange[0] + (input - inputRange[0]) * (outputRange[1] - outputRange[0]) / (inputRange[1] - inputRange[0]);
  if (input >= inputRange[last]) return options.extrapolateRight === 'clamp' ? outputRange[last] : outputRange[last] + (input - inputRange[last]) * (outputRange[last] - outputRange[last - 1]) / (inputRange[last] - inputRange[last - 1]);
  let i = 0;
  while (input > inputRange[i + 1]) i++;
  const k = (input - inputRange[i]) / (inputRange[i + 1] - inputRange[i]);
  return outputRange[i] + k * (outputRange[i + 1] - outputRange[i]);
}
