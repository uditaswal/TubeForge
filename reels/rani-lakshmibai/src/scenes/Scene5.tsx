import React from 'react';
import {AbsoluteFill} from 'remotion';
import {W, H, C, clamp, lerp, ease} from '../theme';
import {useScene, wordS, beatS} from '../timeline';
import {Camera} from '../fx/Camera';
import {Particles} from '../fx/Particles';
import {Vignette, Rays, Grade, Fog} from '../fx/Atmosphere';
import {Sky, Sun, Clouds, Fort, Cannon, Smoke, Flash} from '../art/Env';
import {Rani} from '../art/Rani';
import {Person} from '../art/Person';

const Torch: React.FC<{x: number; y: number; t: number; seed: number}> = ({x, y, t, seed}) => (
  <g>
    <rect x={x - 5} y={y} width="10" height="240" fill="#3a2414" />
    <circle cx={x} cy={y - 20} r={110 + Math.sin(t * 9 + seed) * 12} fill="#ff9a3a" opacity="0.16" style={{mixBlendMode: 'screen'}} />
    <ellipse cx={x} cy={y - 18 + Math.sin(t * 11 + seed) * 2} rx="22" ry={44 + Math.sin(t * 13 + seed) * 5} fill="#ff8a1f" />
    <ellipse cx={x} cy={y - 10} rx="11" ry="26" fill="#fff0b0" />
  </g>
);

/** 5 - 1857: Rani musters her soldiers, women included; cannons are set on the walls. */
export const Scene5: React.FC = () => {
  const {f, no} = useScene();
  const s = f / 30;
  const women = beatS(no, 'raise_sword', 'औरतों');
  const guns = beatS(no, 'cannon_fire', 'तोपें');
  const W_ = ease((s - women) / 0.8);
  const fire = clamp((s - guns - 0.25) / 0.6);
  const sold = (kind: 'sepoy' | 'woman', x: number, y: number, sc: number, i: number, dim: number) => {
    const isW = kind === 'woman';
    const raise = isW ? W_ : ease((s - 0.6 - i * 0.05) / 0.6);
    return (
      <Person key={`${kind}${x}${y}`} kind={kind} t={s} x={x} y={y} scale={sc} dim={dim} haze="#3a1a2a" seed={i}
        hold={i % 5 === 3 ? 'flag' : isW ? 'sword' : 'spear'} armR={lerp(8, 100 + (i % 3) * 25, raise)} elbowR={lerp(8, 20, raise)} armL={8} mood={isW ? 'stern' : 'neutral'} light="#ffb25a" />
    );
  };
  return (
    <AbsoluteFill style={{background: '#150a18'}}>
      <Camera from={[1.0, 0, 0]} to={[1.26, 0, 150]} end={238} shake={0.25 + 3 * (fire > 0 && fire < 0.6 ? 1 : 0)}>
        <Sky stops={[[0, '#1b1038'], [0.22, '#6a2f5a'], [0.4, '#e0773e'], [0.52, '#ffc37a'], [1, '#2a1620']]} />
        <Sun x={540} y={820} r={90} t={s} glow="255,140,70" />
        <Clouds y={500} h={200} color="255,130,110" opacity={0.5} t={s} speed={7} seed={5} />
        <Fort x={-80} y={880} w={1240} h={300} tint="#8a6e58" flagT={s} lit="#ff9a5a" windows />
        {/* cannons on the rampart */}
        <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
          <defs>
            <linearGradient id="yard5" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#5a3e44" /><stop offset="0.3" stopColor="#4a2f33" /><stop offset="1" stopColor="#1a0f12" /></linearGradient>
            <linearGradient id="step5" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#a08a78" /><stop offset="1" stopColor="#4a3a34" /></linearGradient>
          </defs>
          <rect y="1180" width={W} height={H - 1180} fill="url(#yard5)" />
          {Array.from({length: 7}).map((_, i) => <path key={i} d={`M0,${1230 + i * 90} L${W},${1230 + i * 90}`} stroke="#00000033" strokeWidth={2 + i} />)}
          {Array.from({length: 9}).map((_, i) => <path key={i} d={`M${540 + (i - 4) * 36},1180 L${540 + (i - 4) * 190},1920`} stroke="#00000024" strokeWidth="2" />)}
          {/* platform */}
          <path d="M360,1180 L720,1180 L780,1260 L300,1260Z" fill="url(#step5)" /><path d="M300,1260 L780,1260 L840,1330 L240,1330Z" fill="#7a6658" />
          <Cannon x={160} y={1000} scale={0.72} tint="#2a2420" recoil={fire * (1 - fire) * 2} />
          <Cannon x={920} y={1000} scale={0.72} flip tint="#2a2420" />
          <Torch x={90} y={1230} t={s} seed={1} /><Torch x={990} y={1230} t={s} seed={2} />
        </svg>
        <Smoke x={230} y={930} t={s} color="90,80,80" count={9} spread={50} rise={420} size={40} opacity={0.6 * fire} seed={2} />
        <Flash x={300} y={950} k={fire} size={300} />
        <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
          {/* back row */}
          {[160, 270, 380, 700, 810, 920].map((x, i) => sold(i % 3 === 1 ? 'woman' : 'sepoy', x, 1290, 0.48, i, 0.42))}
          <Rani t={s} x={540} y={1262} scale={0.62} expression={s > 0.8 ? 'determined' : 'calm'} look={0} armR={lerp(10, 168, ease((s - 0.4) / 0.7))} elbowR={8} armL={20} elbowL={30} sword="right" swordAngle={4}
            light={{dir: 1, color: '#ffb25a', amount: 0.85}} glow={0.3} wind={1.1} talk={s > 0.8 && s < 3.3 ? 0.7 : 0} />
          {/* mid row */}
          {[120, 290, 460, 620, 790, 960].map((x, i) => sold(i % 2 === 0 ? 'woman' : 'sepoy', x, 1460, 0.7, i + 6, 0.2))}
          {/* front row */}
          {[210, 470, 720, 920].map((x, i) => sold(i % 2 ? 'sepoy' : 'woman', x, 1690, 0.95, i + 12, 0.04))}
        </svg>
        <Rays x={540} y={820} angle={90} spread={120} opacity={0.18} color="255,170,90" seed={8} />
        <Fog y={1230} h={200} opacity={0.35} color="255,150,130" seed={5} speed={8} />
        <Particles kind="ember" count={46} seed={4} color="#ff9a3a" size={[1.5, 4]} speed={1.0} dir={[0.2, -1]} opacity={0.9} />
        <Particles kind="dust" count={26} seed={2} color="#ffc9a0" size={5} speed={0.5} dir={[0.3, -0.2]} opacity={0.4} />
      </Camera>
      <Grade warm="255,140,70" shadow="50,20,90" amount={0.3} />
      <Vignette strength={0.66} color="10,4,16" />
    </AbsoluteFill>
  );
};
