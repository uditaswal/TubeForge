import React from 'react';
import {AbsoluteFill} from 'remotion';
import {W, H, C, clamp, lerp, ease, easeOut} from '../theme';
import {useScene, wordS, beatS, planLabel} from '../timeline';
import {Camera} from '../fx/Camera';
import {Particles} from '../fx/Particles';
import {Vignette, Rays, Grade, Fog} from '../fx/Atmosphere';
import {Sky, Sun, Ridge, Fort, Clouds} from '../art/Env';
import {Horse} from '../art/Horse';
import {Rani} from '../art/Rani';
import {Person} from '../art/Person';

const Diya: React.FC<{x: number; y: number; t: number; seed: number; s?: number}> = ({x, y, t, seed, s = 1}) => (
  <g transform={`translate(${x},${y}) scale(${s})`}>
    <circle cx="0" cy="-14" r={52 + Math.sin(t * 8 + seed) * 6} fill="#ffb03a" opacity="0.22" style={{mixBlendMode: 'screen'}} />
    <path d="M-26,0 C-22,16 22,16 26,0Z" fill="#b8641c" /><path d="M-26,0 L26,0" stroke="#ffc93c" strokeWidth="3" />
    <ellipse cx="0" cy={-14 + Math.sin(t * 10 + seed) * 1.5} rx="7" ry={17 + Math.sin(t * 12 + seed) * 3} fill="#ffcf5a" /><ellipse cx="0" cy="-8" rx="3.4" ry="9" fill="#fff6d0" />
  </g>
);

/** 7 - Legacy: a quiet farewell at dusk, then the immortal figure against the sunrise and the people who remember her. */
export const Scene7: React.FC = () => {
  const {f, no} = useScene();
  const s = f / 30;
  const bravo = beatS(no, 'dissolve', 'वीरगति');
  const alive = beatS(no, 'petals', 'ज़िंदा');
  const flip = Math.max(bravo + 1.4, 4.6);
  const A = 1 - ease((s - flip) / 0.7);
  const B = ease((s - flip + 0.35) / 0.9);
  const dissolve = ease((s - bravo) / 1.6);
  const rear = ease((s - flip) / 1.4);
  return (
    <AbsoluteFill style={{background: '#08040a'}}>
      {/* ---- beat A: dusk on the hill ---- */}
      {A > 0 && (
        <AbsoluteFill style={{opacity: A}}>
          <Camera from={[1.18, 0, 130]} to={[1.0, 0, 20]} end={flip * 30} shake={0.2}>
            <Sky stops={[[0, '#190d2c'], [0.2, '#5a2a52'], [0.38, '#e0663e'], [0.5, '#ffc07a'], [1, '#2a1410']]} />
            <Sun x={540} y={880} r={120} t={s} glow="255,150,80" />
            <Clouds y={540} h={260} color="255,140,110" opacity={0.55} t={s} speed={6} seed={20} />
            <Ridge base={1050} amp={46} color="#4a2a42" seed={22} shift={s * 4} />
            <Fort x={620} y={960} w={640} h={110} tint="#5a3a44" lit="#ff9a5a" gate={false} windows={false} flagT={s} />
            <Ridge base={1250} amp={70} color="#2a1520" seed={23} shift={s * 8} />
            <Rays x={540} y={880} angle={90} spread={150} opacity={0.22} color="255,170,100" seed={11} />
            <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
              <defs><linearGradient id="gr7" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#3a1c24" /><stop offset="1" stopColor="#0c0608" /></linearGradient></defs>
              <rect y="1380" width={W} height={H - 1380} fill="url(#gr7)" />
              {[150, 280, 800, 930, 420, 660].map((x, i) => <Diya key={i} x={x} y={1560 + (i % 3) * 90} t={s} seed={i} s={0.9 + (i % 3) * 0.2} />)}
              <g opacity={1 - dissolve * 0.92}>
                <Rani t={s} x={540} y={1700} scale={1.05} expression={s < bravo ? 'gentle' : 'calm'} tilt={s < bravo ? 11 : 3} look={0.2} armR={9} elbowR={5} armL={14} elbowL={20} sword="right" swordAngle={2}
                  light={{dir: -1, color: '#ffb26a', amount: 1}} glow={0.25 + dissolve * 0.9} wind={1.5} />
              </g>
            </svg>
            <Particles kind="spark" count={Math.round(30 + dissolve * 60)} seed={5} color="#ffd88a" size={[1.5, 4]} speed={1.0 + dissolve * 2} dir={[0.1, -1]} area={[240, 700, 600, 1000]} opacity={0.4 + dissolve * 0.6} />
            <Particles kind="petal" count={30} seed={8} color="#ff8fa3" size={[4, 8]} speed={0.9} dir={[0.4, -0.6]} opacity={0.8} />
            <Particles kind="firefly" count={28} seed={13} color="#ffd88a" size={[1.5, 3]} speed={0.5} dir={[0.1, -0.4]} opacity={0.8} />
            <Fog y={1450} h={180} opacity={0.3} color="255,170,130" seed={4} speed={6} />
          </Camera>
        </AbsoluteFill>
      )}
      {/* ---- beat B: the statue-like figure against sunrise ---- */}
      {B > 0 && (
        <AbsoluteFill style={{opacity: B}}>
          <Camera from={[1.12, 0, 90]} to={[1.0, 0, 0]} end={Math.round((9.9 - flip) * 30)} shake={0.1}>
            <Sky stops={[[0, '#16102e'], [0.18, '#5a3a78'], [0.34, '#f08a4a'], [0.45, '#ffd890'], [0.6, '#fff3d0'], [1, '#1a1010']]} />
            <Sun x={540} y={780} r={150} core="#fffbe8" glow="255,200,110" t={s} />
            <svg width={W} height={H} style={{position: 'absolute', inset: 0, opacity: 0.55}}>
              <rect y="1120" width={W} height="26" fill="#ff9933" opacity="0.0" />
            </svg>
            <Rays x={540} y={780} angle={90} spread={170} opacity={0.34} color="255,220,150" count={14} seed={15} />
            <Clouds y={430} h={140} color="255,200,150" opacity={0.55} t={s} speed={5} seed={31} />
            <Ridge base={1280} amp={40} color="#2a1620" seed={32} shift={s * 3} />
            <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
              {/* rock plinth */}
              <path d="M160,1920 L260,1500 L420,1400 L700,1410 L860,1500 L940,1920Z" fill="#1c1016" />
              <path d="M260,1500 L420,1400 L700,1410" stroke="#ffb26a" strokeWidth="4" fill="none" opacity="0.6" />
              <g transform={`translate(540,1520) scale(0.78)`}>
                <Horse layer="back" phase={0} rear={rear} dark light="#ffd9a0" t={s} />
                <Rani t={s} y={-78} lower="none" expression="proud" lean={lerp(4, -4, rear)} armR={lerp(40, 172, rear)} elbowR={lerp(20, 6, rear)} armL={52} elbowL={66} sword="right" swordAngle={6}
                  light={{dir: 1, color: '#ffe0a0', amount: 1}} glow={0.3} wind={1.4} parts={{back: true, torso: true, head: true, armL: false, armR: false}} />
                <Horse layer="front" phase={0} rear={rear} dark light="#ffd9a0" t={s} />
                <Rani t={s} y={-78} lower="none" lean={lerp(4, -4, rear)} armR={lerp(40, 172, rear)} elbowR={lerp(20, 6, rear)} armL={52} elbowL={66} sword="right" swordAngle={6}
                  light={{dir: 1, color: '#ffe0a0', amount: 1}} wind={1.4} parts={{back: false, torso: false, head: false, armL: true, armR: true}} />
              </g>
              {/* people raising torches and hands, silhouetted */}
              {[90, 230, 380, 700, 850, 990].map((x, i) => <Person key={i} kind={i % 2 ? 'woman' : 'sepoy'} t={s} x={x} y={1960 + (i % 3) * 30} scale={0.95 - (i % 3) * 0.08} dim={0.88} haze="#1a0c14" seed={i} hold={i % 3 === 0 ? 'torch' : 'none'} armR={150 + (i % 3) * 10} elbowR={10} armL={i % 2 ? 150 : 8} elbowL={10} light="#ffb26a" />)}
            </svg>
            <Particles kind="spark" count={60} seed={4} color="#ffd88a" size={[1.5, 4]} speed={1.2} dir={[0.1, -1]} opacity={0.9} />
            <Particles kind="petal" count={32} seed={10} color="#ffc93c" size={[4, 8]} speed={1.0} dir={[0.3, -0.5]} opacity={0.8} />
            <Particles kind="petal" count={20} seed={14} color="#ff9933" size={[4, 8]} speed={0.9} dir={[0.3, -0.5]} opacity={0.8} />
          </Camera>
          <div style={{position: 'absolute', top: 190, left: 0, right: 0, textAlign: 'center', opacity: ease((s - flip - 0.7) / 0.9), fontFamily: 'NotoDev'}}>
            <div style={{fontSize: 96, fontWeight: 700, color: C.goldPale, textShadow: '0 0 34px #ff9a3a, 0 4px 8px #000'}}>{planLabel(no, 'रानी लक्ष्मीबाई · १८२८ – १८५८').split(' · ')[0]}</div>
            <div style={{fontSize: 44, color: '#fff', opacity: 0.92, textShadow: '0 3px 8px #000', marginTop: 8}}>{planLabel(no, 'रानी लक्ष्मीबाई · १८२८ – १८५८').split(' · ')[1] || ''}</div>
          </div>
        </AbsoluteFill>
      )}
      <Grade warm="255,150,70" shadow="40,20,80" amount={0.28} />
      <Vignette strength={0.62} color="8,3,8" />
    </AbsoluteFill>
  );
};
