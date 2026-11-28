import React from 'react';
import {AbsoluteFill, Audio, Sequence, interpolate, staticFile, useCurrentFrame} from 'remotion';
import {TL, OVERLAP, SceneProvider} from './timeline';
import {Captions, FontGate} from './Captions';
import {Grain} from './fx/Atmosphere';
import {clamp, ease, W, H} from './theme';
import {Scene1} from './scenes/Scene1';
import {Scene2} from './scenes/Scene2';
import {Scene3} from './scenes/Scene3';
import {Scene4} from './scenes/Scene4';
import {Scene5} from './scenes/Scene5';
import {Scene6} from './scenes/Scene6';
import {Scene7} from './scenes/Scene7';

const SCENES = [Scene1, Scene2, Scene3, Scene4, Scene5, Scene6, Scene7];
type Kind = 'none' | 'dissolve' | 'dip' | 'slash' | 'flash' | 'fire' | 'gold';
const KIND: Kind[] = ['none', 'dissolve', 'dip', 'slash', 'flash', 'fire', 'gold'];

const Transition: React.FC<{kind: Kind; children: React.ReactNode}> = ({kind, children}) => {
  const f = useCurrentFrame();
  const k = clamp(f / OVERLAP);
  const peak = 1 - Math.abs(2 * k - 1);
  let style: React.CSSProperties = {};
  let overlay: React.ReactNode = null;
  if (kind === 'dissolve') style = {opacity: ease(k), transform: `scale(${1.05 - 0.05 * k})`};
  if (kind === 'dip') { style = {opacity: ease(k)}; overlay = <AbsoluteFill style={{background: '#000', opacity: peak * 0.8}} />; }
  if (kind === 'flash') { style = {opacity: k > 0.35 ? 1 : 0}; overlay = <AbsoluteFill style={{background: '#fff', opacity: peak * 0.95}} />; }
  if (kind === 'fire') { style = {opacity: ease(k * 1.4), transform: `scale(${1.12 - 0.12 * k})`, filter: `blur(${(1 - k) * 8}px)`}; overlay = <AbsoluteFill style={{background: 'radial-gradient(circle at 50% 70%, #ffb040, #d83a10 60%, #300)', opacity: peak * 0.8, mixBlendMode: 'screen'}} />; }
  if (kind === 'gold') { style = {opacity: k > 0.4 ? 1 : 0}; overlay = <AbsoluteFill style={{background: 'radial-gradient(circle at 50% 45%, #fff9e0, #ffd270 70%)', opacity: peak}} />; }
  if (kind === 'slash') {
    const sk = H * 0.4;
    const X = -sk - 60 + ease(k) * (W + 2 * sk + 120);
    style = {clipPath: `polygon(0 0, ${X + sk}px 0, ${X - sk}px ${H}px, 0 ${H}px)`};
    overlay = (
      <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
        <defs><filter id="slashglow"><feGaussianBlur stdDeviation="8" /></filter></defs>
        <line x1={X + sk} y1="0" x2={X - sk} y2={H} stroke="#fff6d8" strokeWidth="26" filter="url(#slashglow)" opacity={peak * 1.5} />
        <line x1={X + sk} y1="0" x2={X - sk} y2={H} stroke="#fff" strokeWidth="6" opacity={peak} />
      </svg>
    );
  }
  return (<AbsoluteFill><AbsoluteFill style={style}>{children}</AbsoluteFill>{overlay}</AbsoluteFill>);
};

export const Reel: React.FC = () => {
  const frame = useCurrentFrame();
  const fadeIn = interpolate(frame, [0, 8], [1, 0], {extrapolateRight: 'clamp'});
  const fadeOut = interpolate(frame, [TL.totalFrames - 14, TL.totalFrames - 1], [0, 1], {extrapolateLeft: 'clamp'});
  return (
    <FontGate>
      <AbsoluteFill style={{background: '#000'}}>
        <Audio src={staticFile('audio/mix.wav')} />
        {TL.scenes.map((sc, i) => {
          const Comp = SCENES[i];
          const lead = i === 0 ? 0 : OVERLAP;
          const next = i < TL.scenes.length - 1 ? OVERLAP : 0;
          return (
            <Sequence key={sc.id} from={sc.from - lead} durationInFrames={sc.to - sc.from + lead + next} name={`${sc.id} ${sc.name}`}>
              <SceneProvider from={sc.from} to={sc.to} lead={lead}>
                <Transition kind={KIND[i]}><Comp /></Transition>
              </SceneProvider>
            </Sequence>
          );
        })}
        <Grain opacity={0.14} />
        <Captions />
        <AbsoluteFill style={{background: '#000', opacity: Math.max(fadeIn, fadeOut), pointerEvents: 'none'}} />
      </AbsoluteFill>
    </FontGate>
  );
};
