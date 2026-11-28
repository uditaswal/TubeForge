// Whole-video entry: the reel's own composition (scenes, transitions, grain, captions, fades) inside a HyperFrames page.
// Project time t (seconds) -> frame round(t * 30); the plan's timeline and beats are bundled in by build.mjs.
import React from 'react';
import {createRoot} from 'react-dom/client';
import {flushSync} from 'react-dom';
import {FrameProvider} from './remotion-shim';
import {Reel} from '@reel/Reel';

declare global { interface Window { kahaniDraw: (seconds: number) => void; kahaniReady: boolean } }

const root = createRoot(document.getElementById('stage') as HTMLElement);
let last = 0;
window.kahaniDraw = (seconds: number) => {
  last = seconds;
  flushSync(() => root.render(<FrameProvider value={Math.round(seconds * 30)}><Reel /></FrameProvider>));
};
window.kahaniReady = true;
window.kahaniDraw(0);
if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => window.kahaniDraw(last)); // fonts arriving late must not rewind the page to t=0
