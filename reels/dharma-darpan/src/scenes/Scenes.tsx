import React from 'react';
import {W, H, ease, easeOut, easeInOut, clamp, lerp, rng} from '../theme';
import {D} from '../palette';
import {useScene} from '../timeline';
import {Stars, Galaxy, Nebula} from '../art/Sky';
import {Ridge, Temple, Banyan, Manuscripts} from '../art/Land';
import {SageSeated, Student} from '../art/Figures';
import {Particles} from '../fx/Particles';
import {Rays, Vignette} from '../fx/Atmosphere';

const Fill: React.FC<{style?: React.CSSProperties; children?: React.ReactNode}> = ({style, children}) => <div style={{position: 'absolute', inset: 0, overflow: 'hidden', ...style}}>{children}</div>;
const Move: React.FC<{k?: number; fx?: number; fy?: number; r?: number; children: React.ReactNode}> = ({k = 1, fx = 0.5, fy = 0.5, r = 0, children}) => (
  <div style={{position: 'absolute', inset: 0, transform: `translate(${r}px,0) scale(${k})`, transformOrigin: `${fx * 100}% ${fy * 100}%`}}>{children}</div>
);

/** 1: black, stars switching on, a golden light travelling through space, a slow zoom in. */
export const Cosmos: React.FC = () => {
  const {t, p} = useScene();
  const on = ease(t / 2.2);
  const travel = easeInOut(p);
  return (
    <Fill style={{background: `linear-gradient(180deg, ${D.midnight}, #050a1c 60%, #0a1230)`}}>
      <Move k={lerp(1, 1.35, p)} fx={0.52} fy={0.45}>
        <div style={{position: 'absolute', inset: 0, opacity: on}}><Stars n={260} seed={5} drift={t * 6} /><Galaxy cx={W * 0.62} cy={H * 0.34} size={360} spin={t * 0.12} seed={2} opacity={on * 0.9} /><Galaxy cx={W * 0.25} cy={H * 0.66} size={230} spin={-t * 0.09} seed={9} opacity={on * 0.7} hue={D.saffron} /></div>
        <svg width={W} height={H} style={{position: 'absolute', inset: 0, mixBlendMode: 'screen'}}>
          <defs><linearGradient id="trail" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor={D.gold} stopOpacity="0" /><stop offset="1" stopColor={D.goldPale} stopOpacity="0.95" /></linearGradient><radialGradient id="head"><stop offset="0" stopColor="#fff6d6" /><stop offset="1" stopColor={D.gold} stopOpacity="0" /></radialGradient></defs>
          {(() => { const x = lerp(-60, W * 0.5, travel), y = lerp(H * 0.12, H * 0.62, travel); return <g opacity={clamp(t / 3) * (1 - clamp((p - 0.85) / 0.15))}><line x1={x - 520} y1={y - 380} x2={x} y2={y} stroke="url(#trail)" strokeWidth="10" strokeLinecap="round" /><circle cx={x} cy={y} r="70" fill="url(#head)" /></g>; })()}
        </svg>
      </Move>
      <Particles kind="dust" count={30} seed={3} color="#ffe2a8" speed={0.4} opacity={0.5} />
      <Vignette strength={0.55} />
    </Fill>
  );
};

/** 2: the golden nebula turning, a warm core pulsing, pulling back. */
export const NebulaScene: React.FC = () => {
  const {t, p} = useScene();
  return (
    <Fill style={{background: `radial-gradient(ellipse at 50% 46%, #3a2a3c 0%, ${D.deep} 55%, ${D.midnight} 100%)`}}>
      <Move k={lerp(1.35, 1, easeOut(p))}>
        <Nebula seed={11} spin={t * 0.1} />
        <Nebula seed={23} spin={-t * 0.07} warm={0.8} />
        <Stars n={160} seed={12} drift={t * 4} />
        <svg width={W} height={H} style={{position: 'absolute', inset: 0, mixBlendMode: 'screen'}}>
          <defs><radialGradient id="core"><stop offset="0" stopColor="#fff2c2" stopOpacity="0.95" /><stop offset="0.3" stopColor={D.gold} stopOpacity="0.5" /><stop offset="1" stopColor={D.saffron} stopOpacity="0" /></radialGradient></defs>
          <circle cx={W / 2} cy={H * 0.47} r={260 + Math.sin(t * 1.6) * 24} fill="url(#core)" />
        </svg>
      </Move>
      <Vignette strength={0.5} />
    </Fill>
  );
};

/** 3: Earth as a lit sphere under a golden sunrise; India green and brown below the white Himalaya; the camera drops towards it. */
export const EarthScene: React.FC = () => {
  const {t, p} = useScene();
  const k = lerp(1, 1.5, easeInOut(p));
  const r = rng(8);
  const CX = W / 2, CY = 1260, R = 700;
  const bands = [];
  for (let i = 0; i < 9; i++) { const y = CY - R + 120 + i * 120 + r() * 40; bands.push(<ellipse key={i} cx={((r() * 1400 + t * 14 * (1 + i * 0.2)) % 1500) - 200} cy={y} rx={200 + r() * 240} ry={14 + r() * 22} fill="#fff4de" opacity={0.16 + r() * 0.22} />); }
  return (
    <Fill style={{background: `linear-gradient(180deg, ${D.midnight}, #0b1540 60%, #1d2a63)`}}>
      <Stars n={200} seed={31} maxY={H * 0.62} />
      <Move k={k} fx={0.5} fy={0.62}>
        <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
          <defs>
            <radialGradient id="globe" cx="0.5" cy="0.08" r="1.0"><stop offset="0" stopColor="#8ad0e0" /><stop offset="0.4" stopColor="#2a73a0" /><stop offset="1" stopColor="#081838" /></radialGradient>
            <radialGradient id="rise" cx="0.5" cy="0.5" r="0.5"><stop offset="0" stopColor="#fff6d2" stopOpacity="1" /><stop offset="0.3" stopColor={D.gold} stopOpacity="0.55" /><stop offset="1" stopColor={D.saffron} stopOpacity="0" /></radialGradient>
            <clipPath id="gc"><circle cx={CX} cy={CY} r={R} /></clipPath>
            <filter id="softb"><feGaussianBlur stdDeviation="9" /></filter>
            <linearGradient id="term" x1="0" y1="0" x2="0.9" y2="1"><stop offset="0" stopColor="#000" stopOpacity="0" /><stop offset="1" stopColor="#020618" stopOpacity="0.62" /></linearGradient>
          </defs>
          <circle cx={CX} cy={CY - R + 10} r={420} fill="url(#rise)" />
          <circle cx={CX} cy={CY} r={R + 26} fill={D.gold} opacity="0.22" filter="url(#softb)" />
          <circle cx={CX} cy={CY} r={R} fill="url(#globe)" />
          <g clipPath="url(#gc)">
            <g transform={`translate(${CX - 330} ${CY - R + 150}) scale(0.72)`}>
              <path d="M110,60 C250,0 420,10 560,70 C620,150 590,230 540,310 C500,380 470,470 420,580 C390,480 340,390 290,320 C220,240 140,170 110,60Z" fill="#4d8c3f" />
              <path d="M150,70 C260,28 430,32 540,76 C500,118 370,136 190,112Z" fill="#9b7a3c" opacity="0.9" />
              <path d="M130,56 C250,10 430,20 560,64" stroke={D.snow} strokeWidth="16" fill="none" strokeLinecap="round" opacity="0.9" />
              <path d="M300,130 C340,170 360,230 350,290" stroke="#3a6fa0" strokeWidth="9" fill="none" strokeLinecap="round" opacity="0.8" />
            </g>
            {bands}
            <rect x="0" y="0" width={W} height={H} fill="url(#term)" />
          </g>
          <circle cx={CX} cy={CY} r={R} fill="none" stroke={D.goldPale} strokeWidth="5" opacity="0.7" />
        </svg>
      </Move>
      <Rays x={W / 2} y={CY - R + 30} count={9} spread={60} angle={90} length={520} opacity={0.2} seed={4} />
      <Vignette strength={0.5} />
    </Fill>
  );
};

/** 4: a dawn over the Himalaya; the camera descends through mist to a sacred river valley with distant temples. */
export const HimalayaScene: React.FC = () => {
  const {t, p} = useScene();
  const pan = easeInOut(p) * 900;
  return (
    <Fill style={{background: `linear-gradient(180deg, ${D.sky1} 0%, ${D.sky2} 38%, ${D.sky3} 62%, #f2d9a0 100%)`}}>
      <div style={{position: 'absolute', left: 0, top: 0, width: W, height: H + 1000, transform: `translateY(${-pan}px)`}}>
        <svg width={W} height={H + 1000} style={{position: 'absolute', inset: 0}}>
          <defs><radialGradient id="sunH"><stop offset="0" stopColor="#fff3c8" /><stop offset="0.4" stopColor={D.goldPale} stopOpacity="0.7" /><stop offset="1" stopColor={D.gold} stopOpacity="0" /></radialGradient>
            <linearGradient id="mist" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#ffe8c4" stopOpacity="0" /><stop offset="1" stopColor="#ffe8c4" stopOpacity="0.85" /></linearGradient></defs>
          <circle cx="780" cy="640" r="260" fill="url(#sunH)" />
          <Ridge y={780} amp={260} seed={5} fill="#6a5f93" bottom={1500} snow step={120} />
          <rect x="0" y="900" width={W} height="260" fill="url(#mist)" />
          <Ridge y={1000} amp={190} seed={9} fill="#7a5a76" bottom={1700} step={110} />
          <rect x="0" y="1080" width={W} height="220" fill="url(#mist)" opacity="0.8" />
          <Ridge y={1240} amp={160} seed={13} fill="#4c6a58" bottom={2100} step={100} />
          <path d={`M470,1260 C610,1380 360,1500 520,1640 C640,1760 440,1860 540,2000 L640,2000 C560,1860 760,1760 640,1630 C500,1480 760,1380 610,1250Z`} fill="#8fc2cf" opacity="0.95" />
          <path d="M520,1700 C600,1660 560,1620 600,1590" stroke="#fff" strokeWidth="5" fill="none" opacity="0.35" />
          <Ridge y={1620} amp={130} seed={21} fill="#2f5524" bottom={2200} step={90} />
          <g transform="translate(220 1610) scale(0.34)"><Temple x={0} y={0} glow={0.7} flag={t * 3} /></g>
          <g transform="translate(840 1450) scale(0.2)"><Temple x={0} y={0} glow={0.5} flag={t * 2.4} /></g>
        </svg>
      </div>
      <Rays x={780} y={640 - pan} count={11} spread={70} angle={105} length={2400} opacity={0.26} seed={6} />
      <Particles kind="dust" count={24} seed={8} color="#fff0d0" speed={0.3} opacity={0.5} />
      <Vignette strength={0.38} color="40,20,10" />
    </Fill>
  );
};

/** 5: palm-leaf manuscripts by an oil lamp, then the forest gurukul where a sage teaches under a banyan. */
export const GurukulScene: React.FC = () => {
  const {t, p} = useScene();
  const swap = ease((p - 0.38) / 0.16);
  return (
    <Fill style={{background: '#1a0f09'}}>
      <Fill style={{opacity: 1 - swap, background: `linear-gradient(180deg, #2a160b, #4a2a14 70%, #1a0f09)`}}>
        <Move k={lerp(1, 1.12, p / 0.5)} fx={0.7} fy={0.65}><svg width={W} height={H} style={{position: 'absolute', inset: 0}}><Manuscripts t={t} /></svg></Move>
        <svg width={W} height={H} style={{position: 'absolute', inset: 0, mixBlendMode: 'screen'}}><defs><radialGradient id="lamp"><stop offset="0" stopColor={D.saffron} stopOpacity="0.55" /><stop offset="1" stopColor={D.saffron} stopOpacity="0" /></radialGradient></defs><circle cx={775} cy={1140} r={620 + Math.sin(t * 9) * 20} fill="url(#lamp)" /></svg>
        <Vignette strength={0.7} color="20,8,2" />
      </Fill>
      <Fill style={{opacity: swap, background: `linear-gradient(180deg, #f6d48e 0%, #e9ad61 45%, #6b8a3c 100%)`}}>
        <Move k={lerp(1.0, 1.18, clamp((p - 0.4) / 0.6))} fx={0.45} fy={0.7}>
          <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
            <Ridge y={1180} amp={130} seed={4} fill="#9db061" bottom={H} step={100} />
            <rect x="0" y="1420" width={W} height="500" fill="#a37c46" /><rect x="0" y="1420" width={W} height="26" fill="#c4a064" opacity="0.8" />
            <Banyan x={W / 2} y={1500} s={1.02} sway={t} />
            <SageSeated x={W / 2 + 10} y={1590} s={1.5} gesture={0.5 + 0.5 * Math.sin(t * 1.4)} blink={Math.max(0, Math.sin(t * 2.2 + 4) > 0.985 ? 1 : 0)} />
            <Student x={150} y={1680} s={1.0} sit /><Student x={930} y={1690} s={1.05} sit flip /><Student x={330} y={1830} s={1.25} sit back /><Student x={760} y={1850} s={1.3} sit flip back />
          </svg>
          <Rays x={300} y={80} count={10} spread={50} angle={75} length={2200} opacity={0.3} seed={7} />
        </Move>
        <Particles kind="petal" count={14} seed={5} color="#f7e2a2" speed={0.5} opacity={0.6} />
        <Vignette strength={0.35} color="50,25,5" />
      </Fill>
    </Fill>
  );
};

/** 6: the sage in close-up: breathing, a blink, warm rays through leaves. */
export const SageScene: React.FC = () => {
  const {t, p} = useScene();
  const k = lerp(1.0, 1.12, p);
  const blink = (t % 3.4) > 3.25 ? 1 : 0;
  return (
    <Fill style={{background: `radial-gradient(ellipse at 50% 38%, #ffd88c 0%, #c9893a 45%, #4a2d16 100%)`}}>
      <Move k={k} fx={0.5} fy={0.6}>
        <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
          {[...Array(18)].map((_, i) => { const rr = rng(i * 13 + 5); return <circle key={i} cx={rr() * W} cy={rr() * 900} r={40 + rr() * 110} fill={i % 2 ? D.leafLight : D.leaf} opacity={0.14 + rr() * 0.12} />; })}
          <g transform={`translate(0 ${Math.sin(t * 1.4) * 6})`}><SageSeated x={W / 2} y={1500} s={2.9} gesture={0.15} blink={blink} /></g>
        </svg>
      </Move>
      <Rays x={140} y={-40} count={12} spread={46} angle={72} length={2400} opacity={0.34} seed={9} />
      <Particles kind="dust" count={36} seed={11} color="#fff0c8" speed={0.35} opacity={0.7} />
      <Vignette strength={0.55} color="30,12,2" />
    </Fill>
  );
};

/** 7: a student climbs the temple steps at sunrise; the sun rises behind the shikhara; the logo glows in. */
export const TempleScene: React.FC = () => {
  const {t, p} = useScene();
  const rise = easeOut(p);
  const sunY = lerp(1130, 760, rise);
  const walk = clamp(p / 0.78);
  const step = Math.sin(t * 6.2) * 9;
  const sy = lerp(1780, 1280, easeInOut(walk));
  const ss = lerp(1.0, 0.5, easeInOut(walk));
  const logo = ease((t - (p > 0 ? 0 : 0)) / 1) * ease((p - 0.8) / 0.15);
  return (
    <Fill style={{background: `linear-gradient(180deg, ${D.sky1} 0%, ${D.sky2} 40%, ${D.sky3} 66%, #f6d391 100%)`}}>
      <Move k={lerp(1, 1.1, p)} fx={0.5} fy={0.7}>
        <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
          <defs><radialGradient id="sunT"><stop offset="0" stopColor="#fff6d0" /><stop offset="0.45" stopColor={D.goldPale} stopOpacity="0.7" /><stop offset="1" stopColor={D.gold} stopOpacity="0" /></radialGradient></defs>
          <circle cx={W / 2} cy={sunY} r="360" fill="url(#sunT)" />
          <Ridge y={1000} amp={170} seed={31} fill="#6f6a98" bottom={1500} snow step={120} />
          <Ridge y={1180} amp={120} seed={33} fill="#5b4a6e" bottom={1700} step={100} />
          <rect x="0" y="1180" width={W} height="140" fill="rgba(255,225,190,0.55)" />
          <Temple x={W / 2} y={1330} s={0.98} glow={0.85} flag={t * 3} />
          <polygon points={`${W / 2 - 200},1330 ${W / 2 + 200},1330 ${W / 2 + 470},1920 ${W / 2 - 470},1920`} fill="#c8a770" />
          {[...Array(13)].map((_, i) => { const y = 1345 + i * 46, hw = 200 + (y - 1330) * 0.45; return <g key={i}><rect x={W / 2 - hw} y={y} width={hw * 2} height="9" fill="#e9d2a0" opacity="0.8" /><rect x={W / 2 - hw} y={y + 9} width={hw * 2} height="30" fill="#a98450" opacity="0.5" /></g>; })}
          <Student x={W / 2} y={sy} s={ss * 2.4} back bob={Math.abs(step)} />
        </svg>
      </Move>
      <Rays x={W / 2} y={sunY} count={14} spread={120} angle={90} length={2400} opacity={0.3} seed={12} />
      <Particles kind="petal" count={16} seed={14} color="#ffd78a" speed={0.5} opacity={0.5} />
      <div style={{position: 'absolute', left: 0, right: 0, top: 150, textAlign: 'center', opacity: logo, transform: `scale(${lerp(0.96, 1, logo)})`}}>
        <div style={{fontFamily: "NotoDev, sans-serif", fontSize: 190, fontWeight: 700, color: D.goldPale, textShadow: `0 0 40px ${D.gold}, 0 6px 0 ${D.goldDeep}`, letterSpacing: 6}}>धर्म दर्पण</div>
        <div style={{marginTop: 14, fontFamily: 'sans-serif', fontSize: 40, letterSpacing: 16, color: D.goldPale, opacity: 0.85}}>DHARMA DARPAN</div>
      </div>
      <Vignette strength={0.4} color="40,15,5" />
    </Fill>
  );
};
