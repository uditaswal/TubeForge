import React from 'react';
import {AbsoluteFill, Sequence} from 'remotion';
import {FontGate} from './Captions';
import {SceneProvider} from './timeline';
import {Scene1} from './scenes/Scene1';
import {Grain} from './fx/Atmosphere';
import {C} from './theme';

/** Cover still: the rearing-horse hero frame with the title in the grid-safe centre. */
export const Cover: React.FC = () => (
  <FontGate>
    <AbsoluteFill style={{background: '#000'}}>
      <Sequence from={-158} layout="none">
        <SceneProvider from={0} to={184} lead={0}><Scene1 /></SceneProvider>
      </Sequence>
      <AbsoluteFill style={{background: 'linear-gradient(180deg, rgba(8,4,16,0.78) 0%, rgba(8,4,16,0) 34%, rgba(8,4,16,0) 66%, rgba(8,4,16,0.8) 100%)'}} />
      <Grain opacity={0.12} />
      <div style={{position: 'absolute', top: 330, left: 0, right: 0, textAlign: 'center', fontFamily: 'NotoDev'}}>
        <div style={{fontSize: 38, color: '#fff', opacity: 0.9, textShadow: '0 3px 8px #000'}}>झाँसी की वो रानी</div>
        <div style={{fontSize: 150, fontWeight: 700, lineHeight: 1.35, color: C.goldPale, textShadow: '0 0 44px #ff9a3a, 0 8px 0 #5a2a00, 0 12px 24px #000'}}>लक्ष्मीबाई</div>
        <div style={{fontSize: 40, color: C.gold, textShadow: '0 3px 8px #000', marginTop: 4}}>१८२८ – १८५८</div>
      </div>
      <div style={{position: 'absolute', top: 1420, left: 60, right: 60, textAlign: 'center', fontFamily: 'NotoDev', fontWeight: 700, fontSize: 70, lineHeight: 1.5, color: '#fff', textShadow: '0 5px 0 #000, 0 10px 24px #000'}}>
        “मैं अपनी <span style={{color: C.gold}}>झाँसी</span> नहीं <span style={{color: C.gold}}>दूँगी!</span>”
      </div>
    </AbsoluteFill>
  </FontGate>
);
