import React from 'react';
import {AbsoluteFill} from 'remotion';
import {W, H, C, clamp, lerp, ease, easeOut} from '../theme';
import {useScene, planLabel} from '../timeline';
import {Camera} from '../fx/Camera';
import {Particles} from '../fx/Particles';
import {Vignette, Rays, Fog, Grade} from '../fx/Atmosphere';
import {Sky, Sun, Clouds, Ridge, Fort, Smoke} from '../art/Env';
import {Horse} from '../art/Horse';
import {Rani} from '../art/Rani';

/** 1 - Heroic entry: Rani charges out of the Jhansi fort gate at sunset and rears up, sword raised. */
export const Scene1: React.FC = () => {
  const {f, no} = useScene();
  const s = f / 30;
  const p = clamp((s - 0.15) / 4.1);
  const pe = p * p * (1.6 - 0.6 * p);
  const rear = ease((s - 4.25) / 0.9);
  const hs = lerp(0.3, 1.02, pe);
  const hy = lerp(1292, 1846, pe);
  const hx = 540 + Math.sin(s * 3) * 8 * (1 - p);
  const speed = 11 + 7 * p;
  const phase = (1 - rear) * s * speed + rear * 0;
  const armR = lerp(35, 168, ease((s - 4.35) / 0.8));
  const title = ease((s - 0.5) / 0.8) * (1 - ease((s - 4.2) / 0.6));
  return (
    <AbsoluteFill style={{background: '#000'}}>
      <Camera from={[1.02, 0, 0]} to={[1.16, 0, -70]} end={190} shake={0.5 + 1.4 * p}>
        <Sky stops={[[0, '#0a1f3d'], [0.22, '#2c4570'], [0.4, '#c9774a'], [0.5, '#ffd08a'], [1, '#2a1a12']]} />
        <Sun x={640} y={900} r={96} t={s} />
        <Clouds y={560} h={260} color="255,160,110" opacity={0.55} t={s} speed={9} seed={4} />
        <Clouds y={760} h={140} color="255,214,150" opacity={0.5} t={s} speed={14} seed={9} />
        <Ridge base={1010} amp={70} color="#55405a" seed={2} shift={s * 6} />
        <Rays x={640} y={900} angle={100} spread={110} opacity={0.2} seed={4} />
        <Fort x={-70} y={930} w={1220} h={360} tint="#b49468" flagT={s} lit="#ffd19a" />
        {/* road + earth */}
        <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
          <defs>
            <linearGradient id="earth1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#8b6a45" /><stop offset="0.4" stopColor="#5f4630" /><stop offset="1" stopColor="#241810" /></linearGradient>
            <linearGradient id="road1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#d9b07a" /><stop offset="1" stopColor="#7a5a3a" /></linearGradient>
          </defs>
          <rect x="0" y="1285" width={W} height={H - 1285} fill="url(#earth1)" />
          <path d="M470,1288 L610,1288 L1160,1920 L-80,1920Z" fill="url(#road1)" opacity="0.9" />
          {[0.2, 0.32, 0.46, 0.62, 0.8].map((k, i) => <path key={i} d={`M${540 - 70 - k * 600},${1288 + k * 640} L${540 + 70 + k * 600},${1288 + k * 640}`} stroke="#00000030" strokeWidth={2 + k * 4} />)}
        </svg>
        <Fog y={1330} h={200} opacity={0.5} color="255,200,150" seed={3} speed={14} />
        {/* dust behind charging horse */}
        <Smoke x={hx - 90} y={hy + 10} t={s * 1.4} color="200,160,110" count={9} spread={300 * hs} rise={260 * hs} size={60 * hs + 20} opacity={0.5 * p} seed={4} />
        <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
          <g transform={`translate(${hx},${hy}) scale(${hs})`}>
            <Horse layer="back" phase={phase} rear={rear} light="#ffd9a0" t={s} />
            <Rani t={s} y={-78} lower="none" expression={rear > 0.3 ? 'fierce' : 'determined'} look={0} lean={lerp(7, -3, rear)} armR={armR} elbowR={lerp(30, 8, rear)} armL={52} elbowL={64} sword="right" swordAngle={rear > 0.3 ? 6 : 20}
              light={{dir: 1, color: '#ffc27a', amount: 0.9}} wind={1.6} parts={{back: true, torso: true, head: true, armL: false, armR: false}} />
            <Horse layer="front" phase={phase} rear={rear} light="#ffd9a0" t={s} />
            <Rani t={s} y={-78} lower="none" expression={rear > 0.3 ? 'fierce' : 'determined'} lean={lerp(7, -3, rear)} armR={armR} elbowR={lerp(30, 8, rear)} armL={52} elbowL={64} sword="right" swordAngle={rear > 0.3 ? 6 : 20}
              light={{dir: 1, color: '#ffc27a', amount: 0.9}} wind={1.6} parts={{back: false, torso: false, head: false, armL: true, armR: true}} />
          </g>
        </svg>
        <Particles kind="dust" count={36} seed={3} color="#e8c48e" size={6} speed={2.2} dir={[-0.8, -0.15]} area={[0, 1180, W, 700]} opacity={0.5} />
        <Particles kind="ember" count={34} seed={8} color="#ffb04a" size={[1.5, 4]} speed={1.2} dir={[0.3, -1]} area={[0, 300, W, 1500]} opacity={0.9} />
        <Particles kind="spark" count={20} seed={12} color="#ffe08a" size={[1.5, 3.5]} speed={2.4} dir={[-0.5, -0.5]} area={[200, 1400, 700, 480]} opacity={clamp(p * 1.4)} />
      </Camera>
      <Grade warm="255,150,60" shadow="10,30,80" amount={0.3} />
      <Vignette strength={0.62} color="12,6,20" />
      <div style={{position: 'absolute', top: 250, left: 0, right: 0, textAlign: 'center', opacity: title, color: C.goldPale, fontFamily: 'NotoDev', fontSize: 46, textShadow: '0 0 24px #ff9a3a, 0 3px 6px #000'}}>{planLabel(no, 'झाँसी का किला · १८५७')}</div>
    </AbsoluteFill>
  );
};
