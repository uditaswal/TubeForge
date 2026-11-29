import React from 'react';
import {AbsoluteFill} from 'remotion';
import {W, H, C, clamp, lerp, ease, easeOut} from '../theme';
import {useScene, wordS, beatS} from '../timeline';
import {Camera} from '../fx/Camera';
import {Particles} from '../fx/Particles';
import {Vignette, Rays, Grade} from '../fx/Atmosphere';
import {archPath, Flash} from '../art/Env';
import {Rani} from '../art/Rani';
import {Person} from '../art/Person';

const UnionJack: React.FC<{x: number; y: number; w: number; t: number}> = ({x, y, w, t}) => {
  const h = w * 0.55;
  const wave = (k: number) => Math.sin(t * 3 + k) * 6;
  return (
    <g transform={`translate(${x},${y})`}>
      <rect x="-3" y="-20" width="8" height="760" fill="#3a2a18" /><circle cx="1" cy="-26" r="10" fill={C.gold} />
      <g transform={`skewY(${Math.sin(t * 2.4) * 2})`}>
        <rect x="5" y="0" width={w} height={h} fill="#1b2b7a" />
        <path d={`M5,0 L${5 + w},${h} M${5 + w},0 L5,${h}`} stroke="#fff" strokeWidth="26" />
        <path d={`M5,0 L${5 + w},${h} M${5 + w},0 L5,${h}`} stroke="#c8202f" strokeWidth="9" />
        <path d={`M${5 + w / 2},0 L${5 + w / 2},${h} M5,${h / 2} L${5 + w},${h / 2}`} stroke="#fff" strokeWidth="38" />
        <path d={`M${5 + w / 2},0 L${5 + w / 2},${h} M5,${h / 2} L${5 + w},${h / 2}`} stroke="#c8202f" strokeWidth="22" />
        <rect x="5" y="0" width={w} height={h} fill="none" stroke="#0006" strokeWidth="2" />
        <path d={`M5,${h} Q${5 + w * 0.3},${h + 14 + wave(1)} ${5 + w * 0.6},${h + wave(2)} T${5 + w},${h + 4}`} stroke="#0003" strokeWidth="8" fill="none" />
      </g>
    </g>
  );
};

/** 4 - British officials announce the annexation; Rani answers: "Main apni Jhansi nahi dungi". */
export const Scene4: React.FC = () => {
  const {f, no} = useScene();
  const s = f / 30;
  const roar = beatS(no, 'flash', 'गरजी');
  const vow = beatS(no, 'raise_sword', 'दूँगी');
  const R = ease((s - roar + 0.15) / 0.5);
  const sw = ease((s - vow + 0.9) / 0.7);
  const hit = clamp((s - roar) / 0.55);
  const recoil = ease((s - roar) / 0.6);
  return (
    <AbsoluteFill style={{background: '#10131c'}}>
      <Camera from={[1.0, 0, 0]} to={[1.18, 70, 130]} end={210} shake={0.2 + 4 * (hit > 0 && hit < 1 ? 1 - hit : 0)}>
        <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
          <defs>
            <linearGradient id="hall4" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#3a4258" /><stop offset="0.55" stopColor="#7d8294" /><stop offset="1" stopColor="#2a2a34" /></linearGradient>
            <linearGradient id="fl4" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#8a8a96" /><stop offset="1" stopColor="#25252e" /></linearGradient>
            <pattern id="chk4" width="120" height="60" patternUnits="userSpaceOnUse"><rect width="60" height="30" fill="#00000022" /><rect x="60" y="30" width="60" height="30" fill="#00000022" /></pattern>
            <linearGradient id="beam4" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#dfe9ff" stopOpacity="0.55" /><stop offset="1" stopColor="#dfe9ff" stopOpacity="0" /></linearGradient>
          </defs>
          <rect width={W} height={H} fill="url(#hall4)" />
          {[190, 540, 890].map((cx, i) => <g key={i}><path d={archPath(cx, 330, 1380, 150)} fill="#cfd8f2" opacity="0.55" /><path d={archPath(cx, 330, 1380, 150)} fill="none" stroke="#6a5a42" strokeWidth="16" /></g>)}
          {[365, 715].map((x, i) => <g key={i}><rect x={x - 28} y="330" width="56" height="1060" fill="#9a8f78" /><rect x={x - 28} y="330" width="56" height="1060" fill="#000" opacity="0.15" /></g>)}
          {[190, 540, 890].map((cx, i) => <path key={i} d={`M${cx - 120},330 L${cx + 120},330 L${cx + 360},1380 L${cx - 360},1380Z`} fill="url(#beam4)" opacity="0.25" />)}
          <rect y="1380" width={W} height={H - 1380} fill="url(#fl4)" />
          <rect y="1380" width={W} height={H - 1380} fill="url(#chk4)" />
          {/* table + map */}
          <path d="M470,1560 L1010,1560 L1050,1640 L430,1640Z" fill="#3a2414" /><rect x="470" y="1640" width="560" height="150" fill="#2a190c" />
          <path d="M500,1575 L980,1575 L1000,1620 L480,1620Z" fill="#e8d9ae" />
          <path d="M600,1590 C660,1580 700,1610 760,1600 C820,1590 880,1612 920,1604" stroke="#8a6a38" strokeWidth="3" fill="none" />
          <circle cx="760" cy="1600" r="7" fill="#b3202b" />
          <UnionJack x={960} y={430} w={290} t={s} />
        </svg>
        <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
          <Person kind="british" t={s} x={640} y={1470} scale={0.7} dim={0.28} haze="#5a6282" mood="stern" seed={1} armR={14} elbowR={8} armL={10} />
          <Person kind="british" t={s} x={900} y={1460} scale={0.74} dim={0.22} haze="#5a6282" mood="stern" seed={2} armR={10} elbowR={8} armL={14} flip />
          <Person kind="british" t={s} x={755} y={1760} scale={1.0} mood={R > 0.5 ? 'stern' : 'smug'} talk={s > 0.6 && s < 3.4 ? 0.5 : 0} lean={-recoil * 5} seed={3}
            hold="scroll" armR={lerp(62, 40, recoil)} elbowR={lerp(58, 20, recoil)} armL={12} elbowL={8} light="#ffffff" />
          <Rani t={s} x={260} y={1790} scale={1.12} expression={R > 0.4 ? 'fierce' : 'determined'} look={0.85} tilt={lerp(4, -3, R)} lean={lerp(2, -3, R)}
            armR={lerp(16, 168, sw)} elbowR={lerp(12, 6, sw)} armL={lerp(24, 42, R)} elbowL={lerp(18, 60, R)} sword={sw > 0.02 ? 'right' : 'none'} swordAngle={4}
            light={{dir: -1, color: '#ff8a4a', amount: 0.3 + R * 0.7}} glow={R * 0.5} wind={0.6 + R * 1.8} talk={s > roar && s < roar + 2.2 ? 0.9 : 0} />
        </svg>
        <Rays x={260} y={900} angle={30} spread={70} color="255,120,60" opacity={0.24 * R} seed={4} />
        <Particles kind="ember" count={44} seed={6} color="#ff8a3a" size={[1.5, 4]} speed={1.8 + R * 2} dir={[0.4, -1]} opacity={R} area={[0, 400, W, 1500]} />
        <Particles kind="dust" count={26} seed={9} color="#dfe9ff" size={4} speed={0.5} dir={[0.2, -0.3]} opacity={0.35} />
        <Flash x={300} y={1000} k={hit} size={520} color="255,140,60" />
        <div style={{position: 'absolute', inset: 0, background: `radial-gradient(circle at 25% 55%, rgba(255,90,30,${0.34 * R}), rgba(0,0,0,0) 62%)`, mixBlendMode: 'screen'}} />
      </Camera>
      <Grade warm="255,140,70" shadow="30,60,120" amount={0.26} />
      <Vignette strength={0.62} color="6,8,18" />
    </AbsoluteFill>
  );
};
