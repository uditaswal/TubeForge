import React from 'react';
import {AbsoluteFill} from 'remotion';
import {W, H, C, clamp, lerp, ease} from '../theme';
import {useScene} from '../timeline';
import {Camera} from '../fx/Camera';
import {Particles} from '../fx/Particles';
import {Vignette, Rays, Grade} from '../fx/Atmosphere';
import {Sky, Sun, Clouds, Lamp, archPath, Drape} from '../art/Env';
import {Rani} from '../art/Rani';
import {Person} from '../art/Person';
import {Horse} from '../art/Horse';

/** 2 - Rani in her royal palace: calm sovereign, then sword practice and the people's love. */
export const Scene2: React.FC = () => {
  const {f, no} = useScene();
  const s = f / 30;
  const B = ease((s - 3.9) / 0.8); // second beat
  const armR = lerp(10, 148 + Math.sin(s * 6) * 5, B);
  const arch = archPath(540, 330, 1330, 270);
  return (
    <AbsoluteFill style={{background: '#120a08'}}>
      <Camera from={[1.0, 0, 20]} to={[1.2, 0, 110]} end={225} shake={0.3}>
        {/* warm hall walls */}
        <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
          <defs>
            <linearGradient id="wall2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#2b1410" /><stop offset="0.6" stopColor="#5a2c1a" /><stop offset="1" stopColor="#1a0c08" /></linearGradient>
            <linearGradient id="col2" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor="#d9b36a" /><stop offset="0.4" stopColor="#8a6030" /><stop offset="1" stopColor="#2e1c0e" /></linearGradient>
            <linearGradient id="floor2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#3a2418" /><stop offset="1" stopColor="#120a06" /></linearGradient>
            <pattern id="jali2" width="46" height="46" patternUnits="userSpaceOnUse"><path d="M23,2 L44,23 L23,44 L2,23Z" fill="none" stroke="#e8c070" strokeWidth="2.2" opacity="0.5" /><circle cx="23" cy="23" r="4" fill="#e8c070" opacity="0.4" /></pattern>
            <clipPath id="archclip2"><path d={arch} /></clipPath>
          </defs>
          <rect width={W} height={H} fill="url(#wall2)" />
          <rect x="0" y="1330" width={W} height={H - 1330} fill="url(#floor2)" />
          {/* side arches with jali */}
          {[130, 950].map((cx, i) => (
            <g key={i}><path d={archPath(cx, 560, 1300, 108)} fill="#150a08" /><path d={archPath(cx, 560, 1300, 108)} fill="url(#jali2)" /><path d={archPath(cx, 560, 1300, 108)} stroke="#c9a050" strokeWidth="8" fill="none" /><path d={archPath(cx, 560, 1300, 108)} fill="#ffb25a" opacity={0.13} /></g>
          ))}
        </svg>
        {/* big window onto the city at sunset */}
        <div style={{position: 'absolute', inset: 0, clipPath: `path('${arch}')`, overflow: 'hidden'}}>
          <Sky stops={[[0, '#40305a'], [0.14, '#c46a50'], [0.24, '#ffc27a'], [0.4, '#ffe3a8'], [1, '#6a4a30']]} />
          <Sun x={640} y={790} r={70} t={s} />
          <Clouds y={560} h={160} color="255,150,120" opacity={0.6} t={s} speed={8} seed={11} />
          <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
            {/* Jhansi skyline: domes, minarets, fort */}
            <g fill="#3a2430">
              <rect x="250" y="1030" width="620" height="300" />
              {[[300, 90], [440, 120], [600, 100], [760, 130]].map(([x, r], i) => <g key={i}><rect x={x - 36} y={1030 - r * 0.9} width="72" height={r * 0.9} /><path d={`M${x - 46},${1030 - r * 0.9} C${x - 46},${1030 - r * 1.9} ${x + 46},${1030 - r * 1.9} ${x + 46},${1030 - r * 0.9}Z`} /><rect x={x - 2} y={1030 - r * 1.9 - 28} width="4" height="30" /></g>)}
              <rect x="560" y="900" width="14" height="140" /><rect x="520" y="980" width="90" height="60" />
            </g>
          </svg>
          {/* galloping horse in the courtyard, visible in beat two */}
          <svg width={W} height={H} style={{position: 'absolute', inset: 0, opacity: B}}>
            <g transform={`translate(${380 + ((s * 90) % 330)},1330) scale(${0.2 + (((s * 90) % 330) / 330) * 0.14})`}><Horse layer="back" phase={s * 14} dark light="#ffd9a0" /><Horse layer="front" phase={s * 14} dark light="#ffd9a0" /></g>
          </svg>
          <Rays x={540} y={330} angle={90} spread={80} opacity={0.18} color="255,214,150" seed={6} />
        </div>
        <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
          <path d={arch} fill="none" stroke="url(#col2)" strokeWidth="22" />
          <path d={arch} fill="none" stroke="#ffd98a" strokeWidth="3" opacity="0.7" />
          {/* pillars */}
          {[40, 1040].map((x, i) => <g key={i}><rect x={x - 38} y="260" width="76" height="1100" fill="url(#col2)" /><rect x={x - 54} y="260" width="108" height="34" fill="#c9a050" /><rect x={x - 54} y="1340" width="108" height="34" fill="#c9a050" />{[0, 1, 2, 3].map((k) => <rect key={k} x={x - 38} y={420 + k * 230} width="76" height="10" fill="#e8c070" opacity="0.5" />)}</g>)}
          {/* carpet */}
          <path d="M440,1330 L640,1330 L1010,1920 L70,1920Z" fill="#7a1523" />
          <path d="M440,1330 L640,1330 L1010,1920 L70,1920Z" fill="none" stroke="#ffc93c" strokeWidth="9" />
          <path d="M470,1340 L610,1340 L930,1900 L150,1900Z" fill="none" stroke="#ffc93c" strokeWidth="3" opacity="0.6" strokeDasharray="16 14" />
          <ellipse cx="540" cy="1700" rx="260" ry="34" fill="#000" opacity="0.4" />
        </svg>
        <Drape x={290} y={286} w={500} h={86} color="#8a1423" t={s} />
        <Lamp x={170} y={0} t={s} seed={1} hang={470} size={1.1} />
        <Lamp x={910} y={0} t={s} seed={2} hang={470} size={1.1} />
        <Lamp x={540} y={0} t={s} seed={3} hang={250} size={1.0} />
        {/* attendants with fans (depth, darker) */}
        <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
          <Person kind="attendant" t={s} x={205} y={1560} scale={0.68} dim={0.35} haze="#2a1208" hold="fan" armL={40 + Math.sin(s * 3) * 8} elbowL={50} seed={1} light="#ffb25a" />
          <Person kind="attendant" t={s} x={875} y={1560} scale={0.68} dim={0.35} haze="#2a1208" hold="fan" flip armL={40 + Math.sin(s * 3 + 2) * 8} elbowL={50} seed={2} light="#ffb25a" />
          <Rani t={s} x={540} y={1740} scale={0.98} expression={B > 0.4 ? 'proud' : 'gentle'} look={Math.sin(s * 0.5) * 0.3} tilt={B * 2 - 1} armR={armR} elbowR={lerp(12, 6, B)} armL={12 + Math.sin(s * 1.4) * 2} elbowL={16} sword={B > 0.02 ? 'right' : 'none'} swordAngle={lerp(-4, 4, B)}
            light={{dir: 1, color: '#ffd9a0', amount: 0.85}} glow={0.38} wind={0.7} talk={s > 0.7 && s < 3.6 ? 0.5 : s > 4.2 && s < 7 ? 0.35 : 0} />
        </svg>
        <Particles kind="dust" count={34} seed={5} color="#ffe2a8" size={5} speed={0.6} dir={[0.2, -0.6]} opacity={0.55} />
        <div style={{position: 'absolute', inset: 0, opacity: B}}><Particles kind="petal" count={36} seed={9} color="#ff8fa3" size={[4, 9]} speed={1.6} dir={[0.5, 1]} opacity={0.95} /><Particles kind="petal" count={20} seed={21} color="#ffc93c" size={[3, 7]} speed={1.3} dir={[0.4, 1]} opacity={0.9} /></div>
      </Camera>
      <Grade warm="255,170,70" shadow="40,20,60" amount={0.26} />
      <Vignette strength={0.6} color="14,6,6" />
    </AbsoluteFill>
  );
};
