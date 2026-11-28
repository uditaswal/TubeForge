// Minimal stand-in for the two Remotion APIs the reel's scenes use, so unmodified TSX can run inside a HyperFrames page.
// HyperFrames seeks a paused GSAP timeline; each seek sets the frame here and re-renders React synchronously (a pure function of time).
import React from 'react';

let current = 0;
export const setFrame = (frame: number) => { current = frame; };
export const useCurrentFrame = () => current;

export const AbsoluteFill: React.FC<{style?: React.CSSProperties; children?: React.ReactNode}> = ({style, children}) =>
  React.createElement('div', {style: {position: 'absolute', left: 0, top: 0, right: 0, bottom: 0, display: 'flex', flexDirection: 'column', ...style}}, children);
