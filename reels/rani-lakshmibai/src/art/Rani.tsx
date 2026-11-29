import React, {useId} from 'react';
import {C as BASE} from '../theme';
import {useRigPalette} from '../cast';

const hex = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
/** blend two #rrggbb colours (k = share of b) */
export const mix = (a: string, b: string, k: number) => '#' + hex(a).map((v, i) => Math.round(v + (hex(b)[i] - v) * k).toString(16).padStart(2, '0')).join('');

/**
 * One Rani Lakshmibai rig, reused in every scene so face, costume and jewellery never change.
 * Local space: origin at the feet, she stands about 880 px tall (head top at y = -880).
 * Arm angle: 0 = hanging, +90 = out to the side, +180 = straight up (mirrored for the left arm).
 */
export type Expression = 'calm' | 'proud' | 'determined' | 'fierce' | 'grief' | 'gentle';
export type RaniProps = {
  t: number; // seconds, drives breathing / cloth / hair
  x?: number; y?: number; scale?: number; flip?: boolean;
  expression?: Expression;
  look?: number; // -1 left .. 1 right (eyes + head)
  tilt?: number; // head tilt deg
  lean?: number; // upper body lean deg
  armR?: number; elbowR?: number; armL?: number; elbowL?: number;
  sword?: 'none' | 'right';
  swordAngle?: number; // extra rotation of the blade relative to the forearm
  lower?: 'stand' | 'none';
  light?: {dir: 1 | -1; color: string; amount?: number}; // rim light side
  talk?: number; // 0..1 mouth movement amount
  wind?: number; // cloth/hair wind multiplier
  parts?: {back?: boolean; torso?: boolean; head?: boolean; armL?: boolean; armR?: boolean};
  blink?: boolean;
  glow?: number; // golden glow behind
  seed?: number;
};

const EXPR: Record<Expression, {brow: number; browIn: number; mouth: number; eye: number; pupil: number}> = {
  calm: {brow: 0, browIn: 0, mouth: 0.15, eye: 1, pupil: 0},
  gentle: {brow: -2, browIn: -3, mouth: 0.45, eye: 0.92, pupil: 0},
  proud: {brow: -3, browIn: 1, mouth: 0.25, eye: 0.95, pupil: -1},
  determined: {brow: 3, browIn: 7, mouth: -0.05, eye: 0.88, pupil: 0},
  fierce: {brow: 6, browIn: 11, mouth: -0.35, eye: 0.82, pupil: 0},
  grief: {brow: -6, browIn: -9, mouth: -0.55, eye: 0.7, pupil: 2},
};

const Limb: React.FC<{len: number; w0: number; w1: number; fill: string; shade?: string}> = ({len, w0, w1, fill, shade}) => (
  <g>
    <path d={`M${-w0 / 2},0 C${-w0 / 2},${len * 0.3} ${-w1 / 2 - 2},${len * 0.7} ${-w1 / 2},${len} L${w1 / 2},${len} C${w1 / 2 + 2},${len * 0.7} ${w0 / 2},${len * 0.3} ${w0 / 2},0Z`} fill={fill} />
    {shade && <path d={`M${w0 / 4},0 L${w0 / 2},0 C${w0 / 2},${len * 0.3} ${w1 / 2 + 2},${len * 0.7} ${w1 / 2},${len} L${w1 / 4},${len}Z`} fill={shade} opacity="0.35" />}
  </g>
);

export const Rani: React.FC<RaniProps> = ({
  t, x = 0, y = 0, scale = 1, flip = false, expression = 'calm', look = 0, tilt = 0, lean = 0,
  armR = 8, elbowR = 8, armL = 8, elbowL = 8, sword = 'none', swordAngle = 0, lower = 'stand',
  light = {dir: -1, color: '#ffd9a0', amount: 0.5}, talk = 0, wind = 1, parts: partsIn = {}, blink = true, glow = 0, seed = 0,
}) => {
  // the series' queen sheet recolours garment, trim and skin; with no sheet the reel's own colours apply
  const pal = useRigPalette('queen');
  const C = pal ? {...BASE, crimson: pal.garment, crimsonDark: mix(pal.garment, '#000000', 0.55), gold: pal.accent, goldDeep: mix(pal.accent, '#000000', 0.35),
    saffron: pal.accent, skin: pal.skin, skinLight: mix(pal.skin, '#ffffff', 0.2), skinDark: mix(pal.skin, '#000000', 0.22)} : BASE;
  const garmentLight = pal ? mix(pal.garment, '#ffffff', 0.12) : '#c0273a';

  const id = useId().replace(/:/g, '');
  const parts = {back: true, torso: true, head: true, armL: true, armR: true, ...partsIn};
  const ex = EXPR[expression];
  const breathe = Math.sin(t * 1.9 + seed) * 1.0;
  const sway = Math.sin(t * 0.9 + seed) * 1.4;
  const w = wind;
  // blink every ~3.4 s for 0.14 s
  const bp = (t + seed) % 3.4;
  const lid = blink && bp < 0.14 ? Math.abs(bp - 0.07) / 0.07 : 1;
  const eyeOpen = ex.eye * (0.15 + 0.85 * lid);
  const mouthOpen = talk > 0 ? talk * (0.5 + 0.5 * Math.sin(t * 13 + seed)) * (0.6 + 0.4 * Math.sin(t * 5.3)) : 0;
  const L = light.dir; const lc = light.color; const la = light.amount ?? 0.5;
  const px = look * 3.2; // pupil shift
  const headRot = tilt + look * 3 + Math.sin(t * 0.7 + seed) * 0.9;

  // dupatta ribbon (saffron), waving behind
  const wave = (k: number, amp: number) => Math.sin(t * 2.4 * w + k) * amp * w;
  const dup = `M-70,-690 C-110,-640 ${-150 + wave(0, 14)},-560 ${-185 + wave(1, 28)},-430 C${-200 + wave(2, 34)},-330 ${-240 + wave(3, 40)},-250 ${-300 + wave(4, 48)},-190 C${-250 + wave(5, 30)},-210 ${-190 + wave(6, 24)},-300 ${-150 + wave(7, 18)},-380 C-110,-470 -90,-570 -40,-680Z`;
  const braid = `M26,-800 C${70 + wave(0, 4)},-780 ${88 + wave(1, 6)},-700 ${84 + wave(2, 10)},-600 C${82 + wave(3, 14)},-520 ${96 + wave(4, 18)},-470 ${110 + wave(5, 22)},-400 C${96 + wave(6, 16)},-440 ${70 + wave(7, 10)},-500 ${62 + wave(8, 8)},-600 C${58 + wave(9, 6)},-690 ${44},-760 14,-800Z`;

  const armGeom = (side: 'L' | 'R') => {
    const a = side === 'R' ? armR : armL; const e = side === 'R' ? elbowR : elbowL; const dir = side === 'R' ? -1 : 1;
    const sx = side === 'R' ? 70 : -70;
    return (
      <g transform={`translate(${sx},-684) rotate(${dir * a})`}>
        <g>
          <Limb len={118} w0={44} w1={38} fill={`url(#sleeve${id})`} shade="#000" />
          <g transform={`translate(0,118) rotate(${dir * e})`}>
            <Limb len={104} w0={36} w1={26} fill={`url(#sleeve${id})`} shade="#000" />
            {/* gold cuff + bangles */}
            <rect x="-15" y="84" width="30" height="9" rx="3" fill={C.gold} />
            <rect x="-14" y="94" width="28" height="4" rx="2" fill={C.goldDeep} />
            {/* hand */}
            <g transform="translate(0,104)">
              <ellipse cx="0" cy="12" rx="13" ry="18" fill={`url(#skin${id})`} />
              <path d="M-11,22 C-12,34 -8,40 -4,40 C0,40 1,32 -1,24Z" fill={C.skin} />
              <path d="M2,24 C2,36 6,40 9,38 C12,36 12,28 10,22Z" fill={C.skin} />
              <ellipse cx="-11" cy="8" rx="4" ry="9" fill={C.skinLight} transform="rotate(14 -11 8)" />
              {sword === 'right' && side === 'R' && (
                <g transform={`rotate(${180 + swordAngle})`}>
                  {/* hilt + guard */}
                  <rect x="-5" y="2" width="10" height="34" rx="4" fill="#3a2a18" />
                  <rect x="-5" y="4" width="10" height="3" fill={C.gold} />
                  <path d="M-26,-4 C-12,-14 12,-14 26,-4 L22,2 C10,-4 -10,-4 -22,2Z" fill={C.gold} />
                  <circle cx="0" cy="38" r="6" fill={C.goldDeep} />
                  {/* curved blade pointing up (negative y) */}
                  <path d="M-8,-4 C-10,-120 -4,-260 14,-340 C20,-352 24,-346 22,-330 C14,-250 14,-110 9,-4Z" fill={`url(#blade${id})`} />
                  <path d="M0,-6 C1,-110 6,-250 17,-338" stroke="#ffffff" strokeWidth="1.8" fill="none" opacity="0.8" />
                  <path d="M-8,-4 C-10,-120 -4,-260 14,-340" stroke="#fff6" strokeWidth="2" fill="none" />
                </g>
              )}
            </g>
          </g>
        </g>
      </g>
    );
  };

  const faceShadeX = L === -1 ? ['0', '1'] : ['1', '0'];

  return (
    <g transform={`translate(${x},${y}) scale(${flip ? -scale : scale},${scale})`}>
      <defs>
        <linearGradient id={`skin${id}`} x1={faceShadeX[0]} y1="0" x2={faceShadeX[1]} y2="0.3">
          <stop offset="0" stopColor={C.skinLight} /><stop offset="0.55" stopColor={C.skin} /><stop offset="1" stopColor={C.skinDark} />
        </linearGradient>
        <linearGradient id={`sleeve${id}`} x1="0" y1="0" x2="1" y2="0.2">
          <stop offset="0" stopColor={garmentLight} /><stop offset="0.5" stopColor={C.crimson} /><stop offset="1" stopColor={C.crimsonDark} />
        </linearGradient>
        <linearGradient id={`tunic${id}`} x1={L === -1 ? '0' : '1'} y1="0" x2={L === -1 ? '1' : '0'} y2="0.5">
          <stop offset="0" stopColor="#b82a3d" /><stop offset="0.5" stopColor={C.crimson} /><stop offset="1" stopColor="#470c17" />
        </linearGradient>
        <linearGradient id={`pants${id}`} x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#f6ecd8" /><stop offset="1" stopColor="#b7a785" />
        </linearGradient>
        <linearGradient id={`dup${id}`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor={pal ? mix(pal.accent, '#ffffff', 0.25) : '#ffb347'} /><stop offset="0.6" stopColor={C.saffron} /><stop offset="1" stopColor={pal ? mix(pal.accent, '#000000', 0.4) : '#b8570d'} />
        </linearGradient>
        <linearGradient id={`blade${id}`} x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#8d99a8" /><stop offset="0.5" stopColor="#f2f6fb" /><stop offset="1" stopColor="#6c7684" />
        </linearGradient>
        <linearGradient id={`wrap${id}`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor={pal ? mix(pal.garment, '#ffffff', 0.1) : '#c12840'} /><stop offset="0.6" stopColor={pal ? mix(pal.garment, '#000000', 0.25) : '#8d1426'} /><stop offset="1" stopColor={pal ? mix(pal.garment, '#000000', 0.6) : '#4a0a14'} />
        </linearGradient>
        <radialGradient id={`glow${id}`}><stop offset="0" stopColor="#ffd88a" stopOpacity="0.95" /><stop offset="1" stopColor="#ffd88a" stopOpacity="0" /></radialGradient>
        <filter id={`soft${id}`}><feGaussianBlur stdDeviation="3" /></filter>
        <filter id={`soft8${id}`}><feGaussianBlur stdDeviation="9" /></filter>
        <clipPath id={`headclip${id}`}><path d="M-48,-815 C-52,-770 -34,-735 0,-728 C34,-735 52,-770 48,-815 C46,-855 22,-872 0,-872 C-22,-872 -46,-855 -48,-815Z" /></clipPath>
      </defs>

      {glow > 0 && <circle cx="0" cy="-640" r="520" fill={`url(#glow${id})`} opacity={glow} />}

      {/* ground contact shadow */}
      {lower === 'stand' && <ellipse cx="0" cy="6" rx="150" ry="20" fill="#000" opacity="0.38" filter={`url(#soft${id})`} />}

      <g transform={`rotate(${lean + sway * 0.4} 0 -430)`}>
        {parts.back && (
          <g>
            <path d={dup} fill={`url(#dup${id})`} />
            <path d={dup} fill="none" stroke="#7a3a08" strokeWidth="2" opacity="0.4" />
            <path d={braid} fill="#0b0808" />
            <path d={braid} fill="none" stroke="#3a2a2a" strokeWidth="2" opacity="0.7" />
            <circle cx={110 + wave(5, 22)} cy={-400} r="7" fill={C.gold} />
          </g>
        )}

        {/* legs */}
        {lower === 'stand' && (
          <g>
            {[-1, 1].map((s) => (
              <g key={s}>
                <path d={`M${s * 6},-340 C${s * 40},-260 ${s * 32},-120 ${s * 36},-14 L${s * 6},-14 C${s * 4},-120 ${s * 2},-260 ${s * 2},-340Z`} fill={`url(#pants${id})`} />
                <path d={`M${s * 34},-24 L${s * 66},-20 C${s * 76},-18 ${s * 76},0 ${s * 62},2 L${s * 30},2Z`} fill="#2a1a10" />
                <rect x={s === 1 ? 10 : -40} y="-34" width="30" height="7" rx="3" fill={C.gold} />
              </g>
            ))}
          </g>
        )}

        {parts.torso && (
          <g transform={`translate(0,${breathe * 0.6}) scale(${1 + breathe * 0.004},${1 + breathe * 0.006})`} style={{transformOrigin: '0px -560px'}}>
            {/* tunic skirt */}
            <path d={`M-72,-470 C-110,-400 -130,-340 ${-118 + sway},-250 L${-30 + sway * 0.4},-232 L0,-300 L${30 + sway * 0.4},-232 L${118 + sway},-250 C130,-340 110,-400 72,-470Z`} fill={`url(#tunic${id})`} />
            <path d={`M${-118 + sway},-250 L${-30 + sway * 0.4},-232 M${118 + sway},-250 L${30 + sway * 0.4},-232`} stroke={C.gold} strokeWidth="6" fill="none" />
            <path d="M-100,-330 C-60,-320 -40,-340 0,-326 C40,-340 60,-320 100,-330" stroke={C.gold} strokeWidth="2.5" fill="none" opacity="0.7" />
            {/* torso */}
            <path d="M-76,-690 C-82,-650 -66,-600 -58,-540 C-56,-500 -66,-470 -72,-440 L72,-440 C66,-470 56,-500 58,-540 C66,-600 82,-650 76,-690 C40,-702 -40,-702 -76,-690Z" fill={`url(#tunic${id})`} />
            {/* embroidered placket + border */}
            <path d="M-16,-700 L-16,-450 M16,-700 L16,-450" stroke={C.gold} strokeWidth="3" opacity="0.8" fill="none" />
            {Array.from({length: 9}).map((_, i) => (
              <circle key={i} cx="0" cy={-670 + i * 27} r="3.6" fill={C.gold} />
            ))}
            <path d="M-60,-560 C-30,-550 30,-550 60,-560" stroke={C.goldDeep} strokeWidth="3" fill="none" />
            {/* kamarband sash */}
            <path d="M-66,-480 L66,-480 L62,-446 L-62,-446Z" fill={C.gold} />
            <path d="M-66,-480 L66,-480 L62,-446 L-62,-446Z" fill="none" stroke={C.goldDeep} strokeWidth="2" />
            <path d="M40,-448 C60,-420 52,-380 66,-340 C42,-368 36,-410 28,-448Z" fill="#f2e6cc" />
            {/* jewellery */}
            <path d="M-34,-712 C-30,-672 30,-672 34,-712" stroke={C.gold} strokeWidth="5" fill="none" />
            <path d="M-44,-706 C-34,-650 34,-650 44,-706" stroke="#f6f0e4" strokeWidth="4" strokeDasharray="1 7" strokeLinecap="round" fill="none" />
            <path d="M0,-668 l7,10 l-7,14 l-7,-14Z" fill="#b01030" stroke={C.gold} strokeWidth="2" />
            {/* collar light */}
            <path d="M-76,-690 C-40,-702 40,-702 76,-690" stroke={lc} strokeWidth="2.5" fill="none" opacity={la * 0.8} />
            {/* rim light on torso side */}
            <path d={L === -1 ? 'M-76,-690 C-82,-650 -66,-600 -58,-540 C-56,-500 -66,-470 -72,-440' : 'M76,-690 C82,-650 66,-600 58,-540 C56,-500 66,-470 72,-440'} stroke={lc} strokeWidth="5" fill="none" opacity={la} filter={`url(#soft${id})`} />
          </g>
        )}

        {/* neck + head */}
        {parts.head && <g>
          <path d="M-21,-742 L-21,-700 C-14,-686 14,-686 21,-700 L21,-742Z" fill={`url(#skin${id})`} />
          <path d="M-21,-742 L21,-742 L21,-722 C8,-712 -8,-712 -21,-722Z" fill="#000" opacity="0.28" />
          <g transform={`translate(0,-728) scale(1.22) translate(0,728) rotate(${headRot} 0 -728)`}>
            {/* ear + jhumka */}
            {[-1, 1].map((s) => (
              <g key={s}>
                <ellipse cx={s * 49} cy="-806" rx="7" ry="13" fill={C.skin} />
                <g transform={`rotate(${Math.sin(t * 3 + s) * 6} ${s * 49} -794)`}>
                  <circle cx={s * 49} cy="-792" r="4" fill={C.gold} />
                  <path d={`M${s * 49 - 7},-786 L${s * 49 + 7},-786 L${s * 49},-762Z`} fill={C.gold} />
                  <circle cx={s * 49} cy="-758" r="3.4" fill="#f6f0e4" />
                </g>
              </g>
            ))}
            {/* face */}
            <path d="M-48,-815 C-52,-770 -34,-735 0,-728 C34,-735 52,-770 48,-815 C46,-855 22,-872 0,-872 C-22,-872 -46,-855 -48,-815Z" fill={`url(#skin${id})`} />
            <g clipPath={`url(#headclip${id})`}>
              {/* cheekbone + jaw shading */}
              <ellipse cx={-L * 36} cy="-770" rx="22" ry="34" fill="#000" opacity="0.14" filter={`url(#soft${id})`} />
              <ellipse cx={L * 22} cy="-786" rx="18" ry="22" fill={C.skinLight} opacity="0.35" filter={`url(#soft${id})`} />
              <ellipse cx="0" cy="-736" rx="26" ry="9" fill="#000" opacity="0.18" filter={`url(#soft${id})`} />
              {/* blush */}
              <ellipse cx="-27" cy="-775" rx="13" ry="8" fill="#c8504a" opacity="0.18" filter={`url(#soft${id})`} />
              <ellipse cx="27" cy="-775" rx="13" ry="8" fill="#c8504a" opacity="0.18" filter={`url(#soft${id})`} />
            </g>
            {/* eyes */}
            {[-1, 1].map((s) => (
              <g key={s} transform={`translate(${s * 21},-808)`}>
                <path d={`M-13,1 C-7,${-9 * eyeOpen} 7,${-9 * eyeOpen} 13,1 C7,${6 * eyeOpen + 1} -7,${6 * eyeOpen + 1} -13,1Z`} fill="#f4ece0" />
                <clipPath id={`eye${id}${s}`}><path d={`M-13,1 C-7,${-9 * eyeOpen} 7,${-9 * eyeOpen} 13,1 C7,${6 * eyeOpen + 1} -7,${6 * eyeOpen + 1} -13,1Z`} /></clipPath>
                <g clipPath={`url(#eye${id}${s})`}>
                  <circle cx={px + ex.pupil * 0.5} cy={ex.pupil * 0.3 - 0.5} r="6.4" fill="#3a2214" />
                  <circle cx={px + ex.pupil * 0.5} cy={ex.pupil * 0.3 - 0.5} r="3.3" fill="#080505" />
                  <circle cx={px + 2.2} cy={-2.6} r="1.6" fill="#fff" />
                </g>
                {/* kohl + upper lid */}
                <path d={`M-14,1.5 C-7,${-10 * eyeOpen - 1} 7,${-10 * eyeOpen - 1} 14,1.5`} stroke="#120a08" strokeWidth="3.4" fill="none" strokeLinecap="round" />
                <path d={`M${s * 12},0.5 L${s * 18},-3`} stroke="#120a08" strokeWidth="2.6" strokeLinecap="round" />
                <path d={`M-12,4 C-6,${6 * eyeOpen + 3} 6,${6 * eyeOpen + 3} 12,4`} stroke="#3a2214" strokeWidth="1.2" fill="none" opacity="0.6" />
                {/* brow */}
                <path d={`M${-s * 6},${-24 - ex.browIn * 0.5} C${s * 4},${-29 - ex.brow * 0.3} ${s * 20},${-28 + ex.brow * 0.2} ${s * 33},${-23 - ex.brow * 0.9}`} stroke="#140c0a" strokeWidth="5.2" fill="none" strokeLinecap="round" transform={`translate(0,0)`} />
              </g>
            ))}
            {/* nose */}
            <path d="M-2,-796 C-5,-782 -9,-776 -9,-770 C-4,-766 4,-766 9,-770 C9,-776 5,-782 2,-796" fill="#000" opacity="0.12" />
            <path d="M-9,-771 C-4,-765 4,-765 9,-771" stroke="#6b4129" strokeWidth="2" fill="none" />
            <circle cx={-L * -6.5} cy="-770" r="2" fill="#f1d9a0" />
            {/* bindi */}
            <ellipse cx="0" cy="-839" rx="4.2" ry="5.4" fill="#c4141c" />
            {/* mouth */}
            <g transform="translate(0,-748)">
              <path d={`M-13,${-ex.mouth * 1}  C-6,${2 - ex.mouth * 4} 6,${2 - ex.mouth * 4} 13,${-ex.mouth * 1} C6,${4 + mouthOpen * 7 - ex.mouth * 3} -6,${4 + mouthOpen * 7 - ex.mouth * 3} -13,${-ex.mouth * 1}Z`} fill="#a31f30" />
              {mouthOpen > 0.1 && <path d={`M-9,1 C-4,${1 + mouthOpen * 4} 4,${1 + mouthOpen * 4} 9,1`} fill="#2a0a0e" opacity="0.8" />}
              <path d={`M-13,${-ex.mouth * 1} C-6,${-ex.mouth * 2 - 2} 6,${-ex.mouth * 2 - 2} 13,${-ex.mouth * 1}`} stroke="#6e1220" strokeWidth="1.6" fill="none" />
              <path d="M-12,4 C-4,9 4,9 12,4" stroke="#fff" strokeWidth="1.4" fill="none" opacity="0.28" />
            </g>
            {/* head wrap (turban-style, crimson with gold band) */}
            <path d="M-54,-806 C-62,-852 -40,-890 0,-894 C40,-890 62,-852 54,-806 C50,-830 36,-852 0,-856 C-36,-852 -50,-830 -54,-806Z" fill={`url(#wrap${id})`} />
            <path d="M-54,-806 C-50,-830 -36,-852 0,-856 C36,-852 50,-830 54,-806" stroke={C.gold} strokeWidth="5" fill="none" />
            <path d="M-46,-848 C-24,-880 24,-880 46,-848 M-30,-868 C-10,-884 14,-884 32,-868" stroke="#00000044" strokeWidth="3" fill="none" />
            <path d="M-50,-860 C-30,-884 30,-884 50,-860" stroke="#e6495e" strokeWidth="2" fill="none" opacity="0.5" />
            {/* sarpech jewel */}
            <g transform="translate(0,-858)">
              <path d="M-9,0 L0,-17 L9,0 L0,14Z" fill={C.gold} />
              <path d="M-5,0 L0,-9 L5,0 L0,7Z" fill="#c4141c" />
              <path d="M0,-18 C-6,-34 6,-42 4,-54 C10,-42 14,-30 2,-18Z" fill="#f6f0e4" />
            </g>
            {/* pearl strand at hairline */}
            <path d="M-46,-822 C-28,-846 28,-846 46,-822" stroke="#f6f0e4" strokeWidth="3.4" strokeDasharray="1 6" strokeLinecap="round" fill="none" />
            {/* hair strands at temples */}
            <path d="M-50,-822 C-52,-806 -50,-796 -48,-790 C-46,-804 -46,-814 -44,-824Z" fill="#0b0808" />
            <path d="M50,-822 C52,-806 50,-796 48,-790 C46,-804 46,-814 44,-824Z" fill="#0b0808" />
            {/* rim light on face edge */}
            <path d={L === -1 ? 'M-48,-815 C-52,-770 -34,-735 0,-728' : 'M48,-815 C52,-770 34,-735 0,-728'} stroke={lc} strokeWidth="3" fill="none" opacity={la} filter={`url(#soft${id})`} />
          </g>
        </g>}

        {/* arms */}
        {parts.armL && armGeom('L')}
        {parts.armR && armGeom('R')}
      </g>
    </g>
  );
};
