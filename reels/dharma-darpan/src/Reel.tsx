import React from 'react';
import {AbsoluteFill, Sequence, interpolate, useCurrentFrame} from 'remotion';
import {TL, OVERLAP, SceneProvider} from './timeline';
import {Grain} from './fx/Atmosphere';
import {clamp, ease} from './theme';
import {Cosmos, NebulaScene, EarthScene, HimalayaScene, GurukulScene, SageScene, TempleScene} from './scenes/Scenes';

const SCENES = [Cosmos, NebulaScene, EarthScene, HimalayaScene, GurukulScene, SageScene, TempleScene];

/** Dissolve in over the overlap frames: a slight settle (1.04 -> 1) so scenes arrive rather than just fade. */
const Dissolve: React.FC<{children: React.ReactNode}> = ({children}) => {
  const f = useCurrentFrame();
  const k = clamp(f / OVERLAP);
  return <AbsoluteFill style={{opacity: ease(k), transform: `scale(${1.04 - 0.04 * ease(k)})`}}>{children}</AbsoluteFill>;
};

/** Dharma Darpan, reel 01: no captions, only the drawn scenes. The audio is muxed from the mastered mix, not played by the page. */
export const Reel: React.FC = () => {
  const frame = useCurrentFrame();
  const fadeIn = interpolate(frame, [0, 10], [1, 0], {extrapolateRight: 'clamp'});
  const fadeOut = interpolate(frame, [TL.totalFrames - 18, TL.totalFrames - 1], [0, 1], {extrapolateLeft: 'clamp'});
  return (
    <AbsoluteFill style={{background: '#000'}}>
      {TL.scenes.map((sc, i) => {
        const Comp = SCENES[i % SCENES.length];
        const lead = i === 0 ? 0 : OVERLAP;
        const next = i < TL.scenes.length - 1 ? OVERLAP : 0;
        return (
          <Sequence key={sc.id} from={sc.from - lead} durationInFrames={sc.to - sc.from + lead + next} name={`scene ${sc.id}`}>
            <SceneProvider from={sc.from} to={sc.to} lead={lead}>{i === 0 ? <Comp /> : <Dissolve><Comp /></Dissolve>}</SceneProvider>
          </Sequence>
        );
      })}
      <Grain opacity={0.13} />
      <AbsoluteFill style={{background: '#000', opacity: Math.max(fadeIn, fadeOut), pointerEvents: 'none'}} />
    </AbsoluteFill>
  );
};
