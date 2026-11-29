import React from 'react';
import {AbsoluteFill} from 'remotion';
import {W, H, C, clamp, lerp, ease, rng} from '../theme';
import {useScene, wordS, beatS} from '../timeline';
import {Camera} from '../fx/Camera';
import {Particles} from '../fx/Particles';
import {Vignette, Rays, Grade, Fog} from '../fx/Atmosphere';
import {Sky, Sun, Ridge, Fort, Smoke, Flash, Clouds, Stars} from '../art/Env';
import {Horse} from '../art/Horse';
import {Rani} from '../art/Rani';
import {Person} from '../art/Person';

const Beat: React.FC<{from: number; to: number; s: number; fade?: number; children: React.ReactNode}> = ({from, to, s, fade = 0.3, children}) => {
  const o = clamp((s - from) / fade) * clamp((to - s) / fade);
  if (o <= 0) return null;
  return <AbsoluteFill style={{opacity: o}}>{children}</AbsoluteFill>;
};

const Place: React.FC<{text: string; at: number; s: number}> = ({text, at, s}) => {
  const k = ease((s - at) / 0.5) * (1 - ease((s - at - 2.2) / 0.5));
  return <div style={{position: 'absolute', top: 270, left: 0, right: 0, textAlign: 'center', opacity: k, transform: `translateY(${(1 - k) * 16}px)`, color: C.goldPale, fontFamily: 'NotoDev', fontSize: 54, textShadow: '0 0 28px #ff9a3a, 0 3px 6px #000'}}>{text}</div>;
};

/** 6 - Siege of Jhansi, escape to Kalpi, last stand near Gwalior. Three beats, one scene. */
export const Scene6: React.FC = () => {
  const {f, no} = useScene();
  const s = f / 30;
  const kalpi = beatS(no, 'place_label', 'कालपी', 0);
  const gwl = beatS(no, 'place_label', 'ग्वालियर', 1);
  const b2 = Math.max(wordS(no, 'बेटे') - 0.15, 2.0);
  const b3 = gwl - 0.5;
  const t2 = s - b2, t3 = s - b3;
  const r = rng(77);
  return (
    <AbsoluteFill style={{background: '#050308'}}>
      {/* ---------- beat A: the siege ---------- */}
      <Beat from={-1} to={b2 + 0.3} s={s}>
        <Camera from={[1.04, 0, 0]} to={[1.2, -40, -60]} end={Math.round(b2 * 30)} shake={2.2}>
          <Sky stops={[[0, '#140714'], [0.3, '#4a1226'], [0.5, '#c8461e'], [0.64, '#ff9a3a'], [1, '#1a0a0a']]} />
          <Clouds y={560} h={300} color="40,20,30" opacity={0.8} t={s} speed={16} seed={6} blur={30} />
          <Fort x={-60} y={800} w={1200} h={460} tint="#6a4a3a" flagT={s} lit="#ff7a2a" fire={0.9} />
          <Smoke x={300} y={820} t={s} color="40,30,30" count={9} spread={60} rise={620} size={70} opacity={0.7} seed={1} />
          <Smoke x={820} y={860} t={s * 1.2} color="60,40,30" count={9} spread={60} rise={560} size={60} opacity={0.65} seed={3} />
          {[0.7, 1.4, 2.0].map((tt, i) => <Flash key={i} x={260 + i * 280} y={1000 - (i % 2) * 60} k={clamp((s - tt) / 0.7)} size={360} color="255,130,40" />)}
          <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
            <rect y="1300" width={W} height={H - 1300} fill="#0c0508" />
            {/* cannonballs streaking to the wall */}
            {[0.4, 1.1, 1.7].map((tt, i) => {
              const k = clamp((s - tt) / 0.35);
              return k > 0 && k < 1 ? <g key={i}><line x1={140 + i * 300} y1={1500} x2={260 + i * 280} y2={1000} stroke="#ffd08a" strokeWidth="6" opacity="0.7" strokeDasharray="30 20" /><circle cx={lerp(140 + i * 300, 260 + i * 280, k)} cy={lerp(1500, 1000, k)} r="14" fill="#222" /></g> : null;
            })}
            {[120, 330, 540, 750, 960].map((x, i) => (
              <Person key={i} kind="british" t={s} x={x} y={1700 + (i % 2) * 90} scale={1.0 - (i % 2) * 0.1} dim={0.82} haze="#2a0c10" hold="musket" armR={50} elbowR={50} armL={44} elbowL={64} seed={i} light="#ff7a2a" lean={Math.sin(s * 7 + i) * 2} />
            ))}
          </svg>
          {[0.5, 1.0, 1.5, 2.0].map((tt, i) => <Flash key={i} x={120 + ((i * 2) % 5) * 210} y={1480} k={clamp((s - tt) / 0.3)} size={150} color="255,220,150" />)}
          <Particles kind="ember" count={60} seed={5} color="#ff7a2a" size={[1.5, 4.5]} speed={2.2} dir={[0.5, -1]} opacity={1} />
          <Rays x={540} y={900} angle={90} spread={140} color="255,110,40" opacity={0.2} seed={3} />
        </Camera>
      </Beat>

      {/* ---------- beat B: night escape toward Kalpi ---------- */}
      <Beat from={b2} to={b3 + 0.3} s={s}>
        <Camera from={[1.0, 0, 0]} to={[1.14, 0, -40]} end={Math.round((b3 - b2) * 30)} start={0} shake={2.8}>
          <Sky stops={[[0, '#03050f'], [0.35, '#0b1536'], [0.5, '#24325a'], [0.6, '#3a3a5a'], [1, '#07050a']]} />
          <Stars count={70} seed={9} maxY={800} t={s} />
          <circle cx="800" cy="420" r="70" fill="#f4f1e6" /><circle cx="800" cy="420" r="140" fill="#cfe0ff" opacity="0.1" />
          <Ridge base={1060} amp={60} color="#121a33" seed={3} shift={t2 * 40} />
          {/* burning Jhansi behind */}
          <Fort x={-380} y={1000} w={760} h={160} tint="#2a1a24" lit="#ff7a2a" fire={1} gate={false} windows={false} flagT={s} />
          <Smoke x={80} y={940} t={s} color="30,24,30" count={8} spread={60} rise={500} size={60} opacity={0.6} seed={5} />
          <Rays x={60} y={1000} angle={20} spread={30} color="255,120,40" opacity={0.14} seed={6} />
          <Ridge base={1180} amp={60} color="#0a0e22" seed={7} shift={t2 * 160} />
          <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
            <defs><linearGradient id="gr6" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#10142a" /><stop offset="1" stopColor="#030308" /></linearGradient></defs>
            <rect y="1290" width={W} height={H - 1290} fill="url(#gr6)" />
          </svg>
          <Smoke x={500 + Math.sin(t2 * 2) * 20} y={1850} t={s * 1.6} color="120,110,130" count={9} spread={460} rise={300} size={90} opacity={0.4} seed={4} />
          <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
            {(() => {
              const p = ease(clamp(t2 / 3.0));
              const hs = lerp(0.42, 1.0, p), hy = lerp(1380, 1860, p);
              const ph = s * 15;
              return (
                <g transform={`translate(540,${hy}) scale(${hs})`}>
                  <Horse layer="back" phase={ph} dark t={s} light="#9fb4ff" />
                  <Person kind="child" t={s} x={64} y={-452} scale={1.2} mood="sad" dim={0.1} light="#9fb4ff" seed={3} />
                  <Rani t={s} y={-78} lower="none" expression="determined" lean={9} armR={30} elbowR={20} armL={50} elbowL={66} sword="right" swordAngle={20} look={0}
                    light={{dir: -1, color: '#ff9a4a', amount: 0.8}} wind={2.2} parts={{back: true, torso: true, head: true, armL: false, armR: false}} />
                  <Horse layer="front" phase={ph} dark t={s} light="#9fb4ff" />
                  <Rani t={s} y={-78} lower="none" lean={9} armR={30} elbowR={20} armL={50} elbowL={66} sword="right" swordAngle={20}
                    light={{dir: -1, color: '#ff9a4a', amount: 0.8}} wind={2.2} parts={{back: false, torso: false, head: false, armL: true, armR: true}} />
                </g>
              );
            })()}
          </svg>
          <Particles kind="ember" count={50} seed={2} color="#ff8a3a" size={[1.5, 4]} speed={3} dir={[-0.6, -0.5]} opacity={0.9} />
          <Particles kind="dust" count={26} seed={4} color="#b8c4ff" size={5} speed={3} dir={[-1, 0]} area={[0, 1300, W, 600]} opacity={0.35} />
          <Place text="कालपी" at={kalpi - b2} s={t2} />
        </Camera>
      </Beat>

      {/* ---------- beat C: Gwalior, the last stand ---------- */}
      <Beat from={b3} to={99} s={s} fade={0.35}>
        <Camera from={[1.0, 0, 20]} to={[1.22, 0, -60]} end={Math.round((9.5 - b3) * 30)} shake={2.4}>
          <Sky stops={[[0, '#1a0f2c'], [0.25, '#6a2a4e'], [0.42, '#e4683a'], [0.55, '#ffc070'], [1, '#2a1410']]} />
          <Sun x={820} y={880} r={80} t={s} glow="255,130,60" />
          <Clouds y={520} h={240} color="255,120,90" opacity={0.55} t={s} speed={10} seed={12} />
          <Ridge base={1000} amp={50} color="#4a2a3a" seed={14} shift={t3 * 14} />
          {/* Gwalior fort on its rock */}
          <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
            <path d="M-60,1180 L120,900 L360,860 L420,820 L880,800 L960,860 L1140,1000 L1140,1260 L-60,1260Z" fill="#3a2230" />
            <path d="M-60,1180 L120,900 L360,860" stroke="#ff9a5a" strokeWidth="4" opacity="0.5" fill="none" />
          </svg>
          <Fort x={210} y={700} w={680} h={150} tint="#5a3a46" lit="#ff9a5a" gate={false} windows={false} flagT={s} />
          <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
            <defs><linearGradient id="gr6c" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#5a3030" /><stop offset="1" stopColor="#140a0c" /></linearGradient></defs>
            <rect y="1240" width={W} height={H - 1240} fill="url(#gr6c)" />
          </svg>
          <Smoke x={300} y={1300} t={s * 1.3} color="70,50,50" count={10} spread={700} rise={420} size={90} opacity={0.5} seed={8} />
          <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
            {[200, 420, 700, 900].map((x, i) => <Person key={i} kind="british" t={s} x={x} y={1470 + (i % 2) * 60} scale={0.72} dim={0.7} haze="#2a0c10" hold="musket" armR={30} elbowR={30} seed={i} mood="shout" lean={Math.sin(t3 * 6 + i) * 4} light="#ff9a5a" />)}
            {(() => {
              const rear = ease((t3 - 0.7) / 0.7);
              const ph = (1 - rear) * s * 16;
              const hs = 0.98 + Math.sin(t3 * 2) * 0.01;
              return (
                <g transform={`translate(540,1790) scale(${hs})`}>
                  <Horse layer="back" phase={ph} rear={rear} t={s} light="#ffb26a" />
                  <Rani t={s} y={-78} lower="none" expression="fierce" lean={lerp(8, -4, rear)} armR={lerp(60, 170, rear)} elbowR={lerp(30, 6, rear)} armL={52} elbowL={66} sword="right" swordAngle={lerp(40, 6, rear)} talk={0.4}
                    light={{dir: 1, color: '#ffa860', amount: 1}} wind={2.4} parts={{back: true, torso: true, head: true, armL: false, armR: false}} glow={0.2 * rear} />
                  <Horse layer="front" phase={ph} rear={rear} t={s} light="#ffb26a" />
                  <Rani t={s} y={-78} lower="none" lean={lerp(8, -4, rear)} armR={lerp(60, 170, rear)} elbowR={lerp(30, 6, rear)} armL={52} elbowL={66} sword="right" swordAngle={lerp(40, 6, rear)}
                    light={{dir: 1, color: '#ffa860', amount: 1}} wind={2.4} parts={{back: false, torso: false, head: false, armL: true, armR: true}} />
                </g>
              );
            })()}
          </svg>
          {[0.5, 1.2, 2.0, 2.6].map((tt, i) => <Flash key={i} x={250 + i * 170} y={1220 - (i % 2) * 90} k={clamp((t3 - tt) / 0.35)} size={170} color="255,250,220" />)}
          <Particles kind="spark" count={50} seed={7} color="#ffe08a" size={[1.5, 3.5]} speed={3} dir={[0.4, -0.8]} opacity={1} area={[0, 900, W, 900]} />
          <Particles kind="ember" count={50} seed={3} color="#ff7a2a" size={[1.5, 4]} speed={1.8} dir={[0.3, -1]} opacity={0.9} />
          <Rays x={820} y={880} angle={110} spread={130} opacity={0.2} color="255,170,90" seed={9} />
          <Place text="ग्वालियर" at={gwl - b3 - 0.4} s={t3} />
        </Camera>
      </Beat>
      <Grade warm="255,130,60" shadow="30,20,70" amount={0.3} />
      <Vignette strength={0.7} color="8,2,6" />
    </AbsoluteFill>
  );
};
