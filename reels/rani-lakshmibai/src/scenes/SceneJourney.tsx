import React from 'react';
import {AbsoluteFill} from 'remotion';
import {W, H, C, clamp, lerp, ease} from '../theme';
import {useScene, planLabel, sceneTod, Tod} from '../timeline';
import {Camera} from '../fx/Camera';
import {Particles} from '../fx/Particles';
import {Vignette, Rays, Fog, Grade} from '../fx/Atmosphere';
import {Sky, Sun, Clouds, Ridge, Stars, Smoke} from '../art/Env';
import {Horse} from '../art/Horse';
import {Rani} from '../art/Rani';

const SKY: Record<Tod, [number, string][]> = {
  dawn: [[0, '#2b3a6b'], [0.3, '#c97d8f'], [0.48, '#ffd7a0'], [1, '#3a2a22']],
  day: [[0, '#4a86c8'], [0.42, '#a8d4f0'], [0.55, '#e3f0fa'], [1, '#4f6a3a']],
  dusk: [[0, '#0a1f3d'], [0.22, '#2c4570'], [0.4, '#c9774a'], [0.5, '#ffd08a'], [1, '#2a1a12']],
  night: [[0, '#04081a'], [0.35, '#122550'], [0.5, '#1d3466'], [1, '#07090f']],
};
const GROUND: Record<Tod, [string, string, string]> = {
  dawn: ['#9a7a58', '#6a5238', '#2a1c12'], day: ['#a58c58', '#7b6a3e', '#3a3220'], dusk: ['#8b6a45', '#5f4630', '#241810'], night: ['#2a3040', '#1a2030', '#080a10'],
};

/** journey - a rider approaches along a long road under the plan's time of day; an optional place label fades in. */
export const SceneJourney: React.FC = () => {
  const {f, no} = useScene();
  const s = f / 30;
  const tod: Tod = sceneTod(no) || 'day';
  const p = clamp((s - 0.1) / 5.5);
  const hs = lerp(0.3, 0.78, p * p);
  const hy = lerp(1292, 1700, p * p);
  const hx = 540 + Math.sin(s * 1.7) * 14 * (1 - p);
  const phase = s * (9 + 4 * p);
  const title = ease((s - 0.6) / 0.8);
  const sunPos: Record<Tod, [number, number]> = {dawn: [330, 960], day: [760, 520], dusk: [640, 900], night: [770, 500]};
  const [g0, g1, g2] = GROUND[tod];
  const label = planLabel(no, '');
  return (
    <AbsoluteFill style={{background: '#000'}}>
      <Camera from={[1.02, 0, 0]} to={[1.14, 0, -60]} end={200} shake={0.3 + 0.8 * p}>
        <Sky stops={SKY[tod]} />
        {tod === 'night' && <Stars count={110} seed={7} maxY={900} t={s} />}
        <Sun x={sunPos[tod][0]} y={sunPos[tod][1]} r={tod === 'night' ? 70 : 100} t={s} core={tod === 'night' ? '#e8f0ff' : '#fff4d0'} glow={tod === 'night' ? '150,180,255' : tod === 'day' ? '255,240,200' : '255,190,90'} />
        <Clouds y={560} h={240} color={tod === 'night' ? '90,110,170' : tod === 'day' ? '255,255,255' : '255,170,120'} opacity={0.5} t={s} speed={8} seed={3} />
        <Ridge base={1040} amp={90} color={tod === 'night' ? '#161d38' : tod === 'day' ? '#6f8aa8' : '#55405a'} seed={5} shift={s * 7} />
        <Ridge base={1130} amp={60} color={tod === 'night' ? '#0e1328' : tod === 'day' ? '#52705a' : '#3a2c3e'} seed={9} shift={s * 12} />
        <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
          <defs>
            <linearGradient id="earthJ" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={g0} /><stop offset="0.4" stopColor={g1} /><stop offset="1" stopColor={g2} /></linearGradient>
            <linearGradient id="roadJ" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={tod === 'night' ? '#46506a' : '#d9b07a'} /><stop offset="1" stopColor={tod === 'night' ? '#1c2234' : '#7a5a3a'} /></linearGradient>
          </defs>
          <rect x="0" y="1190" width={W} height={H - 1190} fill="url(#earthJ)" />
          <path d="M500,1192 L580,1192 C640,1400 1000,1600 1160,1920 L-80,1920 C140,1650 440,1450 500,1192Z" fill="url(#roadJ)" opacity="0.92" />
          {[0.2, 0.34, 0.5, 0.68, 0.86].map((k, i) => <path key={i} d={`M${540 - 60 - k * 520},${1196 + k * 700} L${540 + 60 + k * 520},${1196 + k * 700}`} stroke="#00000028" strokeWidth={2 + k * 4} />)}
        </svg>
        <Fog y={1240} h={200} opacity={tod === 'dawn' ? 0.7 : 0.35} color={tod === 'night' ? '120,150,220' : '255,220,190'} seed={5} speed={12} />
        <Smoke x={hx - 80} y={hy + 10} t={s * 1.3} color={tod === 'night' ? '90,100,140' : '200,160,110'} count={8} spread={260 * hs} rise={220 * hs} size={50 * hs + 16} opacity={0.5 * p} seed={6} />
        <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
          <g transform={`translate(${hx},${hy}) scale(${hs})`}>
            <Horse layer="back" phase={phase} rear={0} light={tod === 'night' ? '#9fb8ff' : '#ffd9a0'} dark={tod === 'night'} t={s} />
            <Rani t={s} y={-78} lower="none" expression="determined" look={0} lean={5} armR={30} elbowR={30} armL={52} elbowL={64} sword="none" wind={1.4}
              light={{dir: 1, color: tod === 'night' ? '#9fb8ff' : '#ffc27a', amount: 0.8}} parts={{back: true, torso: true, head: true, armL: false, armR: false}} />
            <Horse layer="front" phase={phase} rear={0} light={tod === 'night' ? '#9fb8ff' : '#ffd9a0'} dark={tod === 'night'} t={s} />
            <Rani t={s} y={-78} lower="none" expression="determined" lean={5} armR={30} elbowR={30} armL={52} elbowL={64} sword="none" wind={1.4}
              light={{dir: 1, color: tod === 'night' ? '#9fb8ff' : '#ffc27a', amount: 0.8}} parts={{back: false, torso: false, head: false, armL: true, armR: true}} />
          </g>
        </svg>
        <Particles kind="dust" count={30} seed={4} color={tod === 'night' ? '#8aa0d0' : '#e8c48e'} size={5} speed={1.8} dir={[-0.8, -0.1]} area={[0, 1150, W, 700]} opacity={0.45} />
        {tod === 'dawn' && <Rays x={330} y={960} angle={100} spread={120} opacity={0.22} seed={6} />}
      </Camera>
      <Grade warm={tod === 'night' ? '90,120,220' : '255,150,60'} shadow="10,30,80" amount={tod === 'day' ? 0.1 : 0.26} />
      <Vignette strength={0.55} color="8,6,16" />
      {label && <div style={{position: 'absolute', top: 250, left: 0, right: 0, textAlign: 'center', opacity: title, color: C.goldPale, fontFamily: 'NotoDev', fontSize: 52, textShadow: '0 0 24px #ff9a3a, 0 3px 6px #000'}}>{label}</div>}
    </AbsoluteFill>
  );
};
