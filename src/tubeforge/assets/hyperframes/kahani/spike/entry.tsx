// Spike: reel scene 4 (the annexation confrontation) as a seekable HyperFrames scene.
// Project time 0 = scene start. The same TSX the Remotion reel renders is drawn here per seek.
import React from 'react';
import {createRoot} from 'react-dom/client';
import {flushSync} from 'react-dom';
import {setFrame} from './remotion-shim';
import {TL, OVERLAP, SceneProvider} from '@reel/timeline';
import {Scene4} from '@reel/scenes/Scene4';

declare global { interface Window { kahaniDraw: (seconds: number) => void; kahaniReady: boolean } }

const INDEX = 3; // scene 4
const sc = TL.scenes[INDEX];
const lead = OVERLAP;
const host = document.getElementById('stage') as HTMLElement;
const root = createRoot(host);

window.kahaniDraw = (seconds: number) => {
  setFrame(Math.round(seconds * 30) + lead);
  flushSync(() => root.render(
    <SceneProvider from={sc.from} to={sc.to} lead={lead}><Scene4 /></SceneProvider>,
  ));
};
window.kahaniReady = true;
window.kahaniDraw(0);
