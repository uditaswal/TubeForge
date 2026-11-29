import React, {useId} from 'react';
import {C} from '../theme';
import {useRigPalette} from '../cast';

/** which character-sheet rig dresses each built-in look */
const RIG_OF: Record<string, string> = {british: 'official', sepoy: 'soldier', woman: 'woman', king: 'king', child: 'child', attendant: 'man'};

export type PersonProps = {
  t?: number; x?: number; y?: number; scale?: number; flip?: boolean;
  kind: 'british' | 'sepoy' | 'woman' | 'king' | 'child' | 'attendant';
  armR?: number; elbowR?: number; armL?: number; elbowL?: number;
  hold?: 'none' | 'spear' | 'sword' | 'musket' | 'scroll' | 'flag' | 'torch' | 'fan' | 'mace';
  mood?: 'neutral' | 'stern' | 'smug' | 'sad' | 'shout';
  closedEyes?: boolean;
  light?: string; // rim colour
  dim?: number; // 0..1 darken for depth
  haze?: string; // colour blended on for distance
  talk?: number; march?: number; seed?: number; lean?: number; skin?: string;
  sheet?: {garment: string; accent: string; skin: string; hair: string}; // this character's own palette (wins over the rig's first sheet)
  traits?: string[]; // 'tail' | 'mace' | 'crown' | 'vanara' (muzzle)
};

const mix = (hex: string, amt: number, to = '#000') => {
  const p = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
  const a = p(hex), b = p(to.length === 4 ? '#' + to[1] + to[1] + to[2] + to[2] + to[3] + to[3] : to);
  return '#' + a.map((v, i) => Math.round(v + (b[i] - v) * amt).toString(16).padStart(2, '0')).join('');
};

export const Person: React.FC<PersonProps> = ({
  t = 0, x = 0, y = 0, scale = 1, flip = false, kind, armR = 6, elbowR = 6, armL = 6, elbowL = 6, hold = 'none', mood = 'neutral', closedEyes = false,
  light = '#ffd9a0', dim = 0, haze = '#1a1020', talk = 0, march = 0, seed = 0, lean = 0, skin, sheet, traits = [],
}) => {
  const id = useId().replace(/:/g, '');
  const cfg = {
    british: {coat: '#b3202b', coatD: '#5b0d15', pants: '#ece6dc', skin: '#e6b79a', hat: 'pith', hair: '#c9a46a', stache: true, trim: '#e8d9a6'},
    sepoy: {coat: '#2e3b4a', coatD: '#141b24', pants: '#d9ccb0', skin: '#a9714b', hat: 'turban', hair: '#101010', stache: true, trim: '#d9a43a'},
    woman: {coat: '#7a1f3a', coatD: '#3a0c1b', pants: '#e8d8b8', skin: '#b87d55', hat: 'scarf', hair: '#0e0a0a', stache: false, trim: '#ffc93c'},
    king: {coat: '#e9dfc4', coatD: '#8a7c5c', pants: '#e9dfc4', skin: '#b37a52', hat: 'turban-w', hair: '#d8d8d8', stache: true, trim: '#c8921a'},
    child: {coat: '#f0a020', coatD: '#8a4f08', pants: '#f3e7d0', skin: '#c58d62', hat: 'cap', hair: '#0e0a0a', stache: false, trim: '#ffc93c'},
    attendant: {coat: '#2b6a6f', coatD: '#0d2f33', pants: '#efe3c7', skin: '#b07850', hat: 'scarf', hair: '#0e0a0a', stache: false, trim: '#ffc93c'},
  }[kind];
  // the series' sheet for this rig recolours coat, trim, skin and hair; with no sheet the reel's own colours apply
  const rigPal = useRigPalette(RIG_OF[kind]);
  const pal = sheet ?? rigPal;
  if (pal) Object.assign(cfg, {coat: pal.garment, coatD: mix(pal.garment, 0.55), trim: pal.accent, skin: pal.skin, hair: pal.hair});
  const sk = skin ?? cfg.skin;
  const f = (c: string) => mix(c, dim * 0.7, '#0a0814');
  const hz = (c: string) => mix(f(c), dim * 0.35, haze.startsWith('#') && haze.length === 7 ? haze : '#1a1020');
  const coat = hz(cfg.coat), coatD = hz(cfg.coatD), pants = hz(cfg.pants), skin_ = hz(sk), trim = hz(cfg.trim);
  const breathe = Math.sin(t * 1.8 + seed) * 1.2;
  const step = Math.sin(t * 6 + seed) * march;
  const m = {neutral: 0, stern: -1, smug: 0.6, sad: -1.4, shout: -0.2}[mood];
  const mo = talk > 0 ? talk * (0.5 + 0.5 * Math.sin(t * 12 + seed)) : mood === 'shout' ? 1 : 0;
  const H = kind === 'child' ? 0.48 : 1;
  const dirR = -1, dirL = 1;

  const arm = (side: 'L' | 'R') => {
    const a = side === 'R' ? armR : armL, e = side === 'R' ? elbowR : elbowL, d = side === 'R' ? dirR : dirL;
    const sx = side === 'R' ? 62 : -62;
    const holdsHere = (side === 'R' && hold !== 'none' && hold !== 'fan') || (side === 'L' && hold === 'fan');
    return (
      <g transform={`translate(${sx},-672) rotate(${d * (a + step * 6)})`}>
        <path d="M-17,0 C-19,40 -17,80 -15,112 L15,112 C17,80 19,40 17,0Z" fill={coat} />
        <g transform={`translate(0,112) rotate(${d * e})`}>
          <path d="M-14,0 C-15,40 -12,80 -10,100 L10,100 C12,80 15,40 14,0Z" fill={coat} />
          <rect x="-12" y="86" width="24" height="9" rx="3" fill={trim} />
          <g transform="translate(0,100)">
            <ellipse cx="0" cy="10" rx="11" ry="15" fill={skin_} />
            {holdsHere && hold === 'spear' && <g><rect x="-3" y="-420" width="6" height="560" fill="#3a2414" /><path d="M0,-470 L-10,-420 L10,-420Z" fill="#cfd6df" /></g>}
            {holdsHere && hold === 'sword' && <g transform="rotate(0)"><rect x="-4" y="0" width="8" height="26" fill="#3a2a18" /><path d="M-18,-2 L18,-2 L14,4 L-14,4Z" fill={trim} /><path d="M-6,-2 C-8,-120 -2,-230 12,-300 C16,-306 18,-300 16,-290 C8,-220 10,-110 7,-2Z" fill="#e8eef5" /></g>}
            {holdsHere && hold === 'musket' && <g transform="rotate(-8)"><rect x="-4" y="-330" width="8" height="470" fill="#3a2414" /><rect x="-2" y="-330" width="4" height="260" fill="#9aa3ad" /><path d="M0,-338 L-3,-322 L3,-322Z" fill="#cfd6df" /></g>}
            {holdsHere && hold === 'scroll' && <g><rect x="-26" y="-6" width="52" height="16" rx="8" fill="#efe3c7" /><circle cx="-26" cy="2" r="8" fill="#d8c8a2" /><circle cx="26" cy="2" r="8" fill="#d8c8a2" /><circle cx="0" cy="4" r="7" fill="#9b1b1b" /></g>}
            {holdsHere && hold === 'flag' && <g><rect x="-3" y="-420" width="6" height="540" fill="#3a2414" /><path d={`M3,-420 C${60 + Math.sin(t * 4) * 10},${-440 + Math.sin(t * 5) * 6} ${100 + Math.sin(t * 4 + 1) * 14},${-390} ${150 + Math.sin(t * 4.5) * 14},${-410} L${150 + Math.sin(t * 4.5) * 14},${-330} C${100 + Math.sin(t * 4 + 1) * 14},${-310} ${60},${-350 + Math.sin(t * 5) * 6} 3,-330Z`} fill={C.saffron} stroke={C.gold} strokeWidth="3" /></g>}
            {holdsHere && hold === 'torch' && <g><rect x="-3" y="-90" width="6" height="110" fill="#3a2414" /><ellipse cx="0" cy={-110 + Math.sin(t * 12) * 3} rx="18" ry="34" fill="#ff9a1f" opacity="0.9" /><ellipse cx="0" cy="-104" rx="9" ry="20" fill="#fff0b0" /></g>}
            {holdsHere && hold === 'mace' && <g transform="rotate(-14)"><rect x="-5" y="-130" width="10" height="150" rx="4" fill="#8a5a2a" /><circle cx="0" cy="-152" r="32" fill="#c8921a" stroke="#7a5a12" strokeWidth="4" /><circle cx="0" cy="-152" r="12" fill="#ffd96a" opacity="0.8" /></g>}
            {holdsHere && hold === 'fan' && <g transform="rotate(-20)"><rect x="-2" y="-130" width="4" height="150" fill="#6b4a22" /><path d="M-60,-130 C-60,-200 60,-200 60,-130Z" fill="#f6efe0" stroke={C.gold} strokeWidth="3" /></g>}
          </g>
        </g>
      </g>
    );
  };

  const hat = () => {
    switch (cfg.hat) {
      case 'pith':
        return (<g><path d="M-52,-838 C-54,-884 -26,-908 0,-908 C26,-908 54,-884 52,-838Z" fill={hz('#efe6d2')} /><path d="M-66,-838 C-40,-848 40,-848 66,-838 C60,-826 -60,-826 -66,-838Z" fill={hz('#d4c8ae')} /><rect x="-52" y="-846" width="104" height="8" fill={hz('#b3202b')} opacity="0.9" /></g>);
      case 'turban':
        return (<g><path d="M-52,-826 C-60,-880 -30,-912 0,-912 C30,-912 60,-880 52,-826 C40,-846 -40,-846 -52,-826Z" fill={hz('#a4202e')} /><path d="M-48,-850 C-20,-872 20,-872 48,-850 M-40,-876 C-10,-896 20,-892 42,-872" stroke="#0006" strokeWidth="3" fill="none" /><path d="M-52,-826 C-30,-842 30,-842 52,-826" stroke={trim} strokeWidth="4" fill="none" /></g>);
      case 'turban-w':
        return (<g><path d="M-54,-826 C-62,-884 -30,-916 0,-916 C30,-916 62,-884 54,-826 C40,-846 -40,-846 -54,-826Z" fill={hz('#f1ead8')} /><path d="M-48,-852 C-20,-876 20,-876 48,-852 M-40,-880 C-10,-900 20,-896 42,-876" stroke="#0004" strokeWidth="3" fill="none" /><path d="M-54,-826 C-30,-842 30,-842 54,-826" stroke={trim} strokeWidth="5" fill="none" /><path d="M0,-846 l8,12 l-8,14 l-8,-14Z" fill="#b01030" /></g>);
      case 'cap':
        return (<path d="M-50,-826 C-52,-870 -26,-884 0,-884 C26,-884 52,-870 50,-826 C30,-840 -30,-840 -50,-826Z" fill={hz('#f0a020')} stroke={trim} strokeWidth="3" />);
      default:
        return (<g><path d="M-50,-820 C-54,-870 -24,-890 0,-890 C24,-890 54,-870 50,-820 C46,-846 -46,-846 -50,-820Z" fill={hz(cfg.hair)} /><path d="M-52,-826 C-52,-780 -54,-740 -46,-700 L-30,-700 C-40,-740 -42,-780 -40,-820Z" fill={coat} opacity="0.95" /></g>);
    }
  };

  return (
    <g transform={`translate(${x},${y}) scale(${flip ? -scale : scale},${scale})`}>
      <defs>
        <filter id={`ps${id}`}><feGaussianBlur stdDeviation="3" /></filter>
        <linearGradient id={`pc${id}`} x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor={coat} /><stop offset="1" stopColor={coatD} /></linearGradient>
      </defs>
      <ellipse cx="0" cy="4" rx="90" ry="12" fill="#000" opacity={0.35 * (1 - dim * 0.5)} filter={`url(#ps${id})`} />
      <g transform={`scale(1,${H}) rotate(${lean} 0 -430)`} style={{transformOrigin: '0 0'}}>
        {traits.includes('tail') && <path d="M-8,-360 C-140,-320 -210,-440 -160,-620 C-150,-660 -120,-690 -98,-668" stroke={skin_} strokeWidth="26" fill="none" strokeLinecap="round" />}
        {/* legs */}
        {[-1, 1].map((s) => {
          const sw = step * 10 * s;
          return (
            <g key={s}>
              <path d={`M${s * 4},-420 L${s * 44 + sw},-30 L${s * 14 + sw},-30 L${s * -6},-420Z`} fill={pants} />
              <path d={`M${s * 12 + sw},-120 L${s * 44 + sw},-120 L${s * 46 + sw},-8 L${s * 8 + sw},-8Z`} fill={kind === 'british' ? hz('#16110e') : pants} opacity={kind === 'british' ? 1 : 0} />
              <path d={`M${s * 8 + sw},-34 L${s * 50 + sw},-34 L${s * 62 + sw},0 L${s * 4 + sw},0Z`} fill={hz('#1a110b')} />
            </g>
          );
        })}
        {/* long coat / kurta skirt for non-british */}
        {(kind === 'sepoy' || kind === 'king' || kind === 'attendant') && <path d="M-62,-470 L62,-470 L82,-190 L-82,-190Z" fill={`url(#pc${id})`} />}
        {kind === 'woman' && <path d="M-62,-470 L62,-470 L100,-140 L-100,-140Z" fill={`url(#pc${id})`} />}
        {/* torso */}
        <g transform={`translate(0,${breathe * 0.5})`}>
          <path d="M-70,-686 C-76,-640 -62,-560 -58,-450 L58,-450 C62,-560 76,-640 70,-686 C36,-700 -36,-700 -70,-686Z" fill={`url(#pc${id})`} />
          {kind === 'british' && (
            <g>
              <path d="M-64,-690 L40,-460 M64,-690 L-40,-460" stroke={hz('#f2efe6')} strokeWidth="9" opacity="0.95" />
              <path d="M-58,-470 L58,-470 L58,-452 L-58,-452Z" fill={hz('#f2efe6')} />
              {Array.from({length: 6}).map((_, i) => <circle key={i} cx="0" cy={-660 + i * 34} r="4.5" fill={trim} />)}
              <path d="M-70,-686 L-86,-668 L-62,-660Z M70,-686 L86,-668 L62,-660Z" fill={trim} />
            </g>
          )}
          {kind === 'sepoy' && <path d="M0,-700 L0,-450" stroke={trim} strokeWidth="4" />}
          {kind === 'woman' && <path d="M-20,-690 C20,-600 40,-520 52,-450" stroke={trim} strokeWidth="6" fill="none" />}
          {kind === 'king' && <path d="M0,-700 L0,-450 M-58,-560 L58,-560" stroke={trim} strokeWidth="3" opacity="0.7" />}
          <path d="M-70,-686 C-76,-640 -62,-560 -58,-450" stroke={light} strokeWidth="4" fill="none" opacity={0.5 * (1 - dim)} filter={`url(#ps${id})`} />
        </g>
        {/* neck + head */}
        <path d="M-18,-740 L-18,-696 L18,-696 L18,-740Z" fill={skin_} />
        <g transform={`rotate(${Math.sin(t * 0.8 + seed) * 1.4 + (mood === 'sad' ? 8 : 0)} 0 -724)`}>
          <ellipse cx="0" cy="-790" rx="46" ry="60" fill={skin_} />
          <ellipse cx="-12" cy="-780" rx="30" ry="42" fill="#000" opacity="0.08" />
          {/* hair at sides */}
          {kind !== 'child' && <path d="M-46,-806 C-48,-780 -44,-760 -40,-750 L-44,-790Z M46,-806 C48,-780 44,-760 40,-750 L44,-790Z" fill={hz(cfg.hair)} />}
          {/* eyes */}
          {[-1, 1].map((s) => (
            <g key={s} transform={`translate(${s * 18},-796)`}>
              {closedEyes ? <path d="M-9,0 C-3,4 3,4 9,0" stroke="#1a0f0a" strokeWidth="2.6" fill="none" /> : (
                <>
                  <ellipse cx="0" cy="0" rx="9" ry="5.5" fill="#efe6d8" />
                  <circle cx={Math.sin(t * 0.6 + seed) * 1.2} cy="0" r="3.8" fill="#1a0f0a" />
                </>
              )}
              <path d={`M${-s * 6},${-13 + (mood === 'stern' || mood === 'shout' ? 2 : 0) - (mood === 'sad' ? 2 : 0)} L${s * 14},${-13 + (mood === 'stern' || mood === 'shout' ? -4 : mood === 'sad' ? -1 : 0)}`} stroke={kind === 'british' ? hz('#8a6a3a') : '#120a08'} strokeWidth="4.2" strokeLinecap="round" />
            </g>
          ))}
          <path d="M-3,-784 C-6,-768 -8,-764 -4,-760 L4,-760 C8,-764 6,-768 3,-784" fill="#000" opacity="0.12" />
          {cfg.stache && <path d={`M-22,-754 C-12,-762 -4,-760 0,-756 C4,-760 12,-762 22,-754 C12,-748 4,-750 0,-751 C-4,-750 -12,-748 -22,-754Z`} fill={kind === 'king' ? '#cfcfcf' : hz(cfg.hair === '#c9a46a' ? '#8a6a3a' : '#0c0808')} />}
          {kind === 'british' && <path d="M-44,-790 C-46,-760 -40,-745 -34,-740 L-36,-770Z M44,-790 C46,-760 40,-745 34,-740 L36,-770Z" fill={hz('#8a6a3a')} />}
          <path d={`M-10,${-738 - m * 0}  C-4,${-736 + m * 2 + mo * 3} 4,${-736 + m * 2 + mo * 3} 10,${-738}`} stroke="#4a1a14" strokeWidth={2.2 + mo * 2.4} fill="none" />
          {kind === 'woman' && <ellipse cx="0" cy="-818" rx="3.2" ry="4" fill="#c4141c" />}
          {kind === 'king' && <path d="M-30,-745 L30,-745 L22,-690 L-22,-690Z" fill="#d8d8d8" opacity="0.9" />}
          {hat()}
          {traits.includes('vanara') && <ellipse cx="0" cy="-752" rx="26" ry="17" fill={mix(skin_, 0.2)} opacity="0.7" />}
          {traits.includes('crown') && <path d="M-48,-826 L-42,-872 L-22,-844 L0,-886 L22,-844 L42,-872 L48,-826Z" fill={trim} stroke="#7a5a12" strokeWidth="3" />}
        </g>
        {arm('L')}
        {arm('R')}
      </g>
    </g>
  );
};
