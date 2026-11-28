import React from 'react';
import {AbsoluteFill} from 'remotion';
import {W, H, C, clamp, lerp, ease} from '../theme';
import {useScene, planLabel, sceneTod, beatTimes, sceneData, planBeatLabels} from '../timeline';
import {Tod, SKY_STOPS, SUN_LOOK} from '../tod';
import {useSheets} from '../cast';
import {Camera} from '../fx/Camera';
import {Particles} from '../fx/Particles';
import {Vignette, Rays, Fog, Grade} from '../fx/Atmosphere';
import {Sky, Sun, Clouds, Ridge, Stars, Fort, Lamp, Flash, archPath} from '../art/Env';
import {Person} from '../art/Person';

/**
 * A generic, cast-driven scene: environment from the plan's place and time of day, figures from its cast (each drawn from its own
 * character sheet), props, and beats landing on words. Used when the plan has no queen rig, so the bespoke Rani templates would
 * show the wrong people. Poses are staged simply (stand, point, raise, kneel, lie, fly); this is a stage, not a re-animation.
 */
const KIND: Record<string, 'british' | 'sepoy' | 'woman' | 'king' | 'child' | 'attendant'> = {man: 'attendant', king: 'king', woman: 'woman', child: 'child', official: 'british', soldier: 'sepoy', queen: 'woman'};
const MOOD: Record<string, 'neutral' | 'stern' | 'smug' | 'sad' | 'shout'> = {calm: 'neutral', gentle: 'neutral', proud: 'smug', determined: 'stern', fierce: 'shout', grief: 'sad'};
const SLOT: Record<string, {x: number; y: number; s: number}> = {left: {x: 280, y: 1700, s: 1.0}, centre: {x: 540, y: 1720, s: 1.12}, right: {x: 800, y: 1700, s: 1.0}, background: {x: 540, y: 1480, s: 0.62}};
const GROUND: Record<Tod, [string, string, string]> = {dawn: ['#9a7a58', '#6a5238', '#2a1c12'], day: ['#a58c58', '#7b6a3e', '#3a3220'], dusk: ['#8b6a45', '#5f4630', '#241810'], night: ['#2a3040', '#1a2030', '#080a10']};
const WALL: Record<Tod, [string, string]> = {dawn: ['#5a4a58', '#2b2230'], day: ['#8a7f70', '#4a4238'], dusk: ['#5a4030', '#2a1a14'], night: ['#1c2038', '#080a16']};

const Flame: React.FC<{x: number; y: number; t: number}> = ({x, y, t}) => (
  <g transform={`translate(${x},${y})`}>
    <rect x="-5" y="-10" width="10" height="150" fill="#3a2414" />
    <path d={`M-18,-8 C-22,-50 ${Math.sin(t * 9) * 6},-90 0,-120 C${Math.sin(t * 7) * 6},-80 22,-50 18,-8Z`} fill="#ff8a2a" /><path d="M-9,-8 C-11,-30 0,-54 0,-70 C2,-50 11,-30 9,-8Z" fill="#ffd25a" />
  </g>
);

export const SceneStage: React.FC = () => {
  const {f, no} = useScene();
  const s = f / 30;
  const tod: Tod = sceneTod(no) || 'day';
  const data = sceneData(no);
  const sheets = useSheets();
  const place = data.place || 'field';
  const interior = place === 'palace' || place === 'chamber';
  const cast = (data.cast || []).map((m) => ({m, sheet: sheets.find((c) => c.id === m.id)}));
  const flashes = beatTimes(no, 'flash');
  const petals = beatTimes(no, 'petals');
  const raises = beatTimes(no, 'raise_sword');
  const dissolves = beatTimes(no, 'dissolve');
  const labels = planBeatLabels(no);
  const [g0, g1, g2] = GROUND[tod];
  const [w0, w1] = WALL[tod];
  const sunAt: Record<Tod, [number, number]> = {dawn: [330, 960], day: [760, 520], dusk: [640, 900], night: [770, 500]};
  const flying = cast.some(({m}) => m.pose === 'ride');
  const label = planLabel(no, '');
  const title = ease((s - 0.5) / 0.8);
  const flash0 = flashes.length ? Math.min(...flashes.map((t) => clamp((s - t) / 0.55)).filter((k) => k > 0 && k < 1), 1) : 1;
  return (
    <AbsoluteFill style={{background: '#000'}}>
      <Camera from={[1.02, 0, 0]} to={[1.13, 0, -50]} end={200} shake={0.3 + (flash0 < 1 ? 3 * (1 - flash0) : 0)}>
        {interior ? (
          <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
            <defs><linearGradient id="wallS" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={w0} /><stop offset="1" stopColor={w1} /></linearGradient>
              <linearGradient id="winS" x1="0" y1="0" x2="0" y2="1">{SKY_STOPS[tod].map(([o, c], i) => <stop key={i} offset={o} stopColor={c} />)}</linearGradient></defs>
            <rect width={W} height={H} fill="url(#wallS)" />
            {[190, 540, 890].map((cx) => <g key={cx}><path d={archPath(cx, 330, 1380, 150)} fill="url(#winS)" opacity="0.9" /><path d={archPath(cx, 330, 1380, 150)} fill="none" stroke="#6a5a42" strokeWidth="10" /></g>)}
            <rect y="1380" width={W} height={H - 1380} fill={g1} /><rect y="1380" width={W} height="10" fill="#00000040" />
          </svg>
        ) : (
          <>
            <Sky stops={SKY_STOPS[tod]} />
            {tod === 'night' && <Stars count={110} seed={7} maxY={900} t={s} />}
            <Sun x={sunAt[tod][0]} y={sunAt[tod][1]} r={tod === 'night' ? 70 : 100} t={s} core={SUN_LOOK[tod].core} glow={SUN_LOOK[tod].glow} />
            <Clouds y={560} h={240} color={tod === 'night' ? '90,110,170' : tod === 'day' ? '255,255,255' : '255,170,120'} opacity={0.5} t={s} speed={8} seed={3} />
            <Ridge base={place === 'hill' ? 900 : 1040} amp={place === 'hill' ? 160 : 90} color={tod === 'night' ? '#161d38' : tod === 'day' ? '#6f8aa8' : '#55405a'} seed={5} shift={s * 7} />
            <Ridge base={place === 'hill' ? 1060 : 1130} amp={60} color={tod === 'night' ? '#0e1328' : tod === 'day' ? '#52705a' : '#3a2c3e'} seed={9} shift={s * 12} />
            {(place === 'fort' || place === 'courtyard') && <Fort x={-70} y={930} w={1220} h={360} tint={tod === 'night' ? '#4a4258' : '#b49468'} flagT={s} lit="#ffd19a" />}
            <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
              <defs><linearGradient id="earthS" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={g0} /><stop offset="0.4" stopColor={g1} /><stop offset="1" stopColor={g2} /></linearGradient></defs>
              <rect x="0" y="1250" width={W} height={H - 1250} fill="url(#earthS)" />
              {place === 'road' && <path d="M500,1252 L580,1252 C640,1450 1000,1650 1160,1920 L-80,1920 C140,1700 440,1500 500,1252Z" fill="#c9a574" opacity="0.8" />}
              {place === 'hill' && [[120, 1330, 90], [900, 1360, 110], [680, 1300, 60]].map(([x, y, r], i) => <path key={i} d={`M${x - r},${y} L${x - r * 0.4},${y - r * 0.9} L${x + r * 0.5},${y - r * 0.7} L${x + r},${y}Z`} fill={tod === 'night' ? '#1c2234' : '#6a5a48'} />)}
            </svg>
            <Fog y={1260} h={200} opacity={tod === 'dawn' ? 0.6 : 0.3} color={tod === 'night' ? '120,150,220' : '255,220,190'} seed={5} speed={12} />
          </>
        )}
        {interior && [220, 860].map((x, i) => <Lamp key={i} x={x} y={260} t={s} seed={i} />)}
        <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
          {(data.props || []).includes('torch') && <Flame x={110} y={1560} t={s} />}
          {(data.props || []).includes('diya') && [380, 540, 700].map((x, i) => <g key={i} transform={`translate(${x},1830)`}><ellipse cx="0" cy="0" rx="26" ry="9" fill="#b8742a" /><path d={`M-6,-4 C-8,-24 ${Math.sin(s * 8 + i) * 3},-34 0,-44 C${Math.sin(s * 8 + i) * 3},-30 8,-24 6,-4Z`} fill="#ffd25a" /></g>)}
          {(data.props || []).includes('flag') && <g transform="translate(990,1000)"><rect x="-4" y="0" width="8" height="640" fill="#3a2414" /><path d={`M4,10 C${70 + Math.sin(s * 3) * 10},4 ${110},${30} ${150 + Math.sin(s * 3) * 10},20 L${150},${120} C${100},${110} ${60},${130} 4,${120}Z`} fill="#f08a24" /></g>}
          {[...cast].sort((a, b) => (a.m.position === 'background' ? -1 : 0) - (b.m.position === 'background' ? -1 : 0)).map(({m, sheet}, i) => {
            const slot = SLOT[m.position] || SLOT.centre;
            const kind = KIND[m.rig] || 'attendant';
            const traits = sheet?.traits || [];
            const lie = m.pose === 'lie', kneel = m.pose === 'kneel';
            const fly = m.pose === 'ride' || (data.tpl === 'journey' && traits.includes('vanara'));  // a vanara on a journey flies
            const raised = m.pose === 'raise_sword' || raises.some((t) => s > t);
            const dissolved = dissolves.length ? ease((s - Math.min(...dissolves)) / 0.9) : 0;
            const fx = fly ? lerp(-140, 1180, clamp(s / 5.5)) : lie ? slot.x + 300 : slot.x;
            const fy = fly ? 560 + Math.sin(s * 2) * 24 + clamp(s / 5.5) * 40 : lie ? slot.y - 40 : kneel ? slot.y + 40 : slot.y;
            const rot = fly ? 78 : lie ? -90 : 0;
            const arms = raised ? {armR: 168, elbowR: 6, armL: 20, elbowL: 20} : m.pose === 'point' ? {armR: 80, elbowR: 10, armL: 8, elbowL: 8} : {armR: 8, elbowR: 8, armL: 8, elbowL: 8};
            const hold = traits.includes('mace') && (raised || m.pose === 'stand') ? 'mace' : raised ? 'sword' : 'none';
            return (
              <g key={m.id + i} opacity={1 - dissolved * 0.55} transform={`translate(${fx},${fy}) rotate(${rot})`}>
                {fly && <g opacity="0.35">{[0, 1, 2].map((k) => <path key={k} d={`M${-60 - k * 40},${-120 - k * 60} L${-260 - k * 40},${-120 - k * 60}`} stroke="#fff" strokeWidth="6" strokeLinecap="round" />)}</g>}
                <Person kind={kind} t={s} x={0} y={0} scale={slot.s * (kneel ? 0.82 : 1) * (fly ? 0.62 : 1) * (lie ? 0.6 : 1)} mood={MOOD[m.expression] || 'neutral'} sheet={sheet?.palette} traits={traits} hold={hold}
                  lean={kneel ? 14 : 0} seed={i + 1} light={tod === 'night' ? '#9fb4ff' : '#ffc27a'} dim={m.position === 'background' ? 0.3 : 0} haze="#2a1a24" {...arms} />
              </g>
            );
          })}
          {cast.some(({m, sheet}) => m.pose === 'raise_sword' && (sheet?.traits || []).includes('vanara')) && (
            <g transform={`translate(${SLOT[(cast.find(({m}) => m.pose === 'raise_sword') as {m: {position: string}}).m.position]?.x || 540},${600 - clamp((s - 0.4) / 1.4) * 50}) scale(1.7)`} opacity={clamp((s - 0.3) / 0.6)}>
              <path d="M-170,60 L-90,-40 L-30,-10 L40,-120 L110,-30 L170,60Z" fill={tod === 'night' ? '#2a3046' : '#7a6a58'} /><path d="M-60,-20 L-30,-60 L0,-30 L-20,10Z M60,-30 L90,-70 L120,-30Z" fill="#3f6a3a" />
            </g>
          )}
        </svg>
        <Particles kind="dust" count={26} seed={4} color={tod === 'night' ? '#8aa0d0' : '#e8c48e'} size={5} speed={1.4} dir={[-0.6, -0.1]} area={[0, 1150, W, 700]} opacity={0.4} />
        {petals.map((t, i) => s > t && <Particles key={i} kind="petal" count={26} seed={12 + i} color="#ff9933" size={[4, 9]} speed={0.9} dir={[0.3, -0.5]} opacity={clamp((s - t) / 0.5)} />)}
        {flashes.map((t, i) => <Flash key={i} x={540} y={1000} k={clamp((s - t) / 0.55)} size={520} color={tod === 'night' ? '170,200,255' : '255,200,120'} />)}
        {dissolves.map((t, i) => s > t && <Rays key={i} x={540} y={1100} angle={90} spread={110} color="255,230,160" opacity={0.3 * ease((s - t) / 0.8)} seed={4 + i} />)}
      </Camera>
      <Grade warm={tod === 'night' ? '90,120,220' : '255,150,60'} shadow="10,30,80" amount={tod === 'day' ? 0.1 : 0.26} />
      <Vignette strength={0.58} color="8,6,16" />
      {label && <div style={{position: 'absolute', top: 250, left: 0, right: 0, textAlign: 'center', opacity: title, color: C.goldPale, fontFamily: 'NotoDev', fontSize: 52, textShadow: '0 0 24px #ff9a3a, 0 3px 6px #000'}}>{label}</div>}
      {labels.filter((b) => b.text.normalize('NFC') !== label.normalize('NFC')).map((b, i) => <div key={i} style={{position: 'absolute', top: 330, left: 0, right: 0, textAlign: 'center', fontFamily: 'NotoDev', fontSize: 58, color: C.goldPale, textShadow: '0 0 24px #ff9a3a, 0 3px 6px #000', opacity: ease((s - b.t) / 0.5) * (1 - ease((s - b.t - 2.6) / 0.5))}}>{b.text}</div>)}
    </AbsoluteFill>
  );
};
