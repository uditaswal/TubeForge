import React from 'react';
import {AbsoluteFill} from 'remotion';
import {W, H, C, clamp, lerp, ease, easeOut} from '../theme';
import {useScene, wordS, beatS} from '../timeline';
import {Camera} from '../fx/Camera';
import {Particles} from '../fx/Particles';
import {Vignette, Rays, Grade, Fog} from '../fx/Atmosphere';
import {Stars, Lamp, archPath, Drape, Clouds} from '../art/Env';
import {Rani} from '../art/Rani';
import {Person} from '../art/Person';

/** 3 - Death of Maharaja Gangadhar Rao; the succession crisis closes in. */
export const Scene3: React.FC = () => {
  const {f, no} = useScene();
  const s = f / 30;
  const death = beatS(no, 'dissolve', 'बसे');
  const crisis = beatS(no, 'unroll_scroll', 'संकट');
  const D = ease((s - death) / 0.9);
  const K = ease((s - crisis + 0.2) / 1.1);
  const lampLevel = 1 - D * 0.85;
  const arch = archPath(180, 420, 1200, 170);
  return (
    <AbsoluteFill style={{background: '#04060f'}}>
      <Camera from={[1.0, 0, 0]} to={[1.14, 40, 70]} end={240} shake={0.25}>
        <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
          <defs>
            <linearGradient id="wall3" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor="#0c1430" /><stop offset="0.6" stopColor="#1a1426" /><stop offset="1" stopColor="#2a1810" /></linearGradient>
            <linearGradient id="floor3" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#1c1410" /><stop offset="1" stopColor="#07060a" /></linearGradient>
            <clipPath id="win3"><path d={arch} /></clipPath>
            <linearGradient id="moonbeam3" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#9fc4ff" stopOpacity="0.5" /><stop offset="1" stopColor="#9fc4ff" stopOpacity="0" /></linearGradient>
          </defs>
          <rect width={W} height={H} fill="url(#wall3)" />
          <rect y="1330" width={W} height={H - 1330} fill="url(#floor3)" />
          <path d={arch} fill="#0a1233" />
          <g clipPath="url(#win3)">
            <rect width={W} height={H} fill="#0a1233" />
            <Stars count={50} seed={2} maxY={1100} t={s} />
            <circle cx="205" cy="640" r="52" fill="#eaf2ff" /><circle cx="224" cy="628" r="48" fill="#0a1233" />
          </g>
          <path d={arch} stroke="#c9a050" strokeWidth="10" fill="none" opacity="0.8" />
          <path d="M60,1330 L300,420 L760,700 L560,1500Z" fill="url(#moonbeam3)" opacity="0.5" style={{mixBlendMode: 'screen'}} />
          {/* bed: platform, posts, canopy */}
          <rect x="400" y="1380" width="650" height="46" rx="8" fill="#4a2a14" />
          <rect x="400" y="1424" width="650" height="190" fill="#2a160a" />
          <rect x="400" y="1380" width="650" height="8" fill="#e8c070" opacity="0.6" />
          {[420, 1030].map((x, i) => <rect key={i} x={x - 14} y="700" width="28" height="700" fill="#5a3418" />)}
          <path d="M400,700 L1060,700 L1060,760 L400,760Z" fill="#7a1523" opacity="0.9" />
          <rect x="400" y="760" width="650" height="10" fill={C.gold} opacity="0.8" />
          {/* mattress + pillow */}
          <rect x="430" y="1318" width="590" height="72" rx="28" fill="#e8dcc0" />
          <ellipse cx="520" cy="1318" rx="70" ry="30" fill="#f6f0e0" />
        </svg>
        <Lamp x={880} y={620} t={s} seed={4} hang={140} size={0.8 * (0.7 + 0.3 * lampLevel)} />
        {/* Gangadhar Rao lying (rotated king) */}
        <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
          <g transform="translate(990,1350) rotate(-88)">
            <Person kind="king" t={s} scale={0.66} closedEyes mood={D > 0.5 ? 'sad' : 'sad'} light="#ffb25a" dim={0.12 + D * 0.3} armR={14} elbowR={4} armL={6} seed={5} />
          </g>
          {/* blanket */}
          <path d="M600,1318 C700,1290 880,1296 1010,1318 L1010,1396 L600,1396Z" fill="#cdbf9e" />
          <path d="M600,1318 C700,1290 880,1296 1010,1318" stroke="#fff6" strokeWidth="3" fill="none" />
          <path d="M620,1340 C760,1326 880,1332 1000,1344" stroke={C.gold} strokeWidth="5" fill="none" opacity="0.7" />
          {/* soul-light rising at the moment of death */}
          {D > 0 && <g opacity={D * (1 - ease((s - death - 2.4) / 1.2))}><circle cx={560 + D * 40} cy={1250 - D * 330} r="46" fill="#ffd88a" opacity="0.28" /><circle cx={560 + D * 40} cy={1250 - D * 330} r="18" fill="#fff4cc" /></g>}
          {/* Rani + Damodar */}
          <Person kind="child" t={s} x={400} y={1790} scale={1.15} mood="sad" light="#9fc4ff" dim={0.1} armL={10} seed={7} />
          <Rani t={s} x={190} y={1800} scale={0.95} expression={D > 0.1 ? 'grief' : 'gentle'} look={0.9} tilt={lerp(2, 15, D)} lean={lerp(0, 5, D)} armR={lerp(18, 28, D)} elbowR={10} armL={lerp(30, 40, D)} elbowL={22}
            light={{dir: -1, color: '#8fb4ff', amount: 0.7}} wind={0.25} />
        </svg>
        <Particles kind="firefly" count={22} seed={3} color="#ffd88a" size={[1.5, 3]} speed={0.5} dir={[0.1, -0.5]} opacity={0.7} />
        <Fog y={1380} h={180} opacity={0.22} color="150,180,255" seed={2} speed={5} />
        {/* the British decree unrolls over the scene */}
        <div style={{position: 'absolute', left: 150, top: 220, width: 780, height: 560 * K, overflow: 'hidden', transform: 'rotate(-4deg)', opacity: K, boxShadow: '0 30px 80px #000'}}>
          <div style={{position: 'absolute', inset: 0, height: 560, background: 'linear-gradient(90deg,#d9c598,#f2e6c4 50%,#cdb888)', border: '6px solid #8a6a38'}}>
            {Array.from({length: 11}).map((_, i) => <div key={i} style={{position: 'absolute', left: 70, right: i % 4 === 3 ? 260 : 70, top: 80 + i * 36, height: 8, background: '#3a2a1a', opacity: 0.55, borderRadius: 4}} />)}
            <div style={{position: 'absolute', left: 330, top: 40, width: 120, height: 14, background: '#3a2a1a', opacity: 0.8, borderRadius: 4}} />
            <div style={{position: 'absolute', right: 80, bottom: 40, width: 120, height: 120, borderRadius: '50%', background: 'radial-gradient(circle at 35% 30%, #d93a3a, #7a1010)', boxShadow: '0 0 40px #a01010'}} />
          </div>
        </div>
        <div style={{position: 'absolute', inset: 0, background: `radial-gradient(circle at 70% 30%, rgba(200,20,20,${0.28 * K}), rgba(0,0,0,0) 60%)`, mixBlendMode: 'screen'}} />
      </Camera>
      <Grade warm="255,150,70" shadow="20,40,100" amount={0.3} />
      <Vignette strength={0.74} color="2,3,12" />
    </AbsoluteFill>
  );
};
