import React from 'react';
import {D} from '../palette';

/** A seated Vedic sage (Character A), drawn flat: ochre robe and shawl, folded hands, white beard, tied jata, rudraksha mala, ash tilak.
 *  `gesture` (0..1) raises the right hand as if teaching; `blink` (0..1) closes the eyes. */
export const SageSeated: React.FC<{x: number; y: number; s?: number; gesture?: number; blink?: number}> = ({x, y, s = 1, gesture = 0, blink = 0}) => (
  <g transform={`translate(${x} ${y}) scale(${s})`}>
    <ellipse cx="0" cy="10" rx="230" ry="26" fill="rgba(0,0,0,0.22)" />
    <path d="M-215,2 C-222,-62 -150,-132 -104,-180 L104,-180 C150,-132 222,-62 215,2 C100,26 -100,26 -215,2Z" fill={D.robe} />
    <path d="M-200,-8 C-110,12 110,12 200,-8" stroke={D.ochre} strokeWidth="6" fill="none" opacity="0.7" />
    <path d="M-128,-222 C-120,-250 -60,-262 0,-262 C60,-262 120,-250 128,-222 L110,-150 C60,-126 -60,-126 -110,-150Z" fill={D.robe} />
    <path d="M-126,-224 L-64,-244 L124,-110 L76,-84 Z" fill={D.ochre} opacity="0.85" />
    <path d="M-110,-214 C-176,-190 -176,-116 -118,-100 L-34,-128 L-44,-160 C-94,-150 -104,-186 -88,-222Z" fill="#c9731c" stroke={D.goldDeep} strokeWidth="3" />
    <g transform={`rotate(${-gesture * 34} 112 -216)`}>
      <path d="M110,-214 C176,-190 176,-116 118,-100 L34,-128 L44,-160 C94,-150 104,-186 88,-222Z" fill="#c9731c" stroke={D.goldDeep} strokeWidth="3" />
      <ellipse cx="42" cy="-132" rx="34" ry="21" fill={D.skin} />
    </g>
    <ellipse cx="-38" cy="-134" rx="30" ry="19" fill={D.skin} />
    <rect x="-26" y="-290" width="52" height="64" rx="20" fill={D.skin} />
    <ellipse cx="0" cy="-326" rx="62" ry="70" fill={D.skin} />
    <path d="M-62,-322 C-78,-258 -44,-218 0,-208 C44,-218 78,-258 62,-322 C50,-282 30,-262 0,-262 C-30,-262 -50,-282 -62,-322Z" fill={D.hair} />
    <path d="M-62,-340 C-66,-392 -28,-404 0,-404 C28,-404 66,-392 62,-340 C44,-362 24,-366 0,-366 C-24,-366 -44,-362 -62,-340Z" fill={D.hair} />
    <circle cx="0" cy="-424" r="32" fill={D.hair} />
    <g stroke={D.hair} strokeWidth="5" opacity="0.9"><line x1="-18" y1="-376" x2="18" y2="-376" /><line x1="-14" y1="-366" x2="14" y2="-366" /></g>
    <circle cx="0" cy="-352" r="5" fill={D.saffron} />
    <ellipse cx="-23" cy="-333" rx="9" ry={7 - blink * 6.4} fill="#26180f" /><ellipse cx="23" cy="-333" rx="9" ry={7 - blink * 6.4} fill="#26180f" />
    <path d="M-36,-350 C-28,-358 -14,-358 -8,-352 M8,-352 C14,-358 28,-358 36,-350" stroke={D.hair} strokeWidth="7" fill="none" strokeLinecap="round" />
    <path d="M-4,-326 C-10,-312 -8,-304 2,-304" stroke={D.skinDark} strokeWidth="4" fill="none" strokeLinecap="round" />
    <path d="M-30,-290 C-14,-300 14,-300 30,-290 C14,-284 -14,-284 -30,-290Z" fill={D.hair} />
    <path d="M-15,-282 C-6,-276 6,-276 15,-282" stroke="#7a3f2a" strokeWidth="5" fill="none" strokeLinecap="round" />
    <path d="M-54,-246 C-38,-170 38,-170 54,-246" stroke={D.brown} strokeWidth="5" fill="none" />
    {[...Array(9)].map((_, i) => <circle key={i} cx={-52 + i * 13} cy={-236 + Math.sin((i / 8) * Math.PI) * 78} r="9.5" fill={D.earth} stroke={D.brown} strokeWidth="2" />)}
  </g>
);

/** A student seen from the side/back: cream clothing, hair knot. `bob` lifts the body for a walking step. */
export const Student: React.FC<{x: number; y: number; s?: number; bob?: number; back?: boolean; sit?: boolean; flip?: boolean}> = ({x, y, s = 1, bob = 0, back = false, sit = false, flip = false}) => (
  <g transform={`translate(${x} ${y - bob}) scale(${(flip ? -1 : 1) * s} ${s})`}>
    <ellipse cx="0" cy={sit ? 6 : 12} rx={sit ? 78 : 52} ry="12" fill="rgba(0,0,0,0.2)" />
    {sit ? (
      <>
        <path d="M-70,0 C-70,-50 -40,-90 0,-96 C40,-90 70,-50 70,0 C30,14 -30,14 -70,0Z" fill={D.cream} />
        <path d="M-40,-90 C-30,-60 30,-60 40,-90" stroke={D.sand} strokeWidth="4" fill="none" />
      </>
    ) : (
      <>
        <path d="M-34,-4 L-30,-120 L30,-120 L34,-4 Z" fill={D.cream} />
        <path d="M-20,-4 L-18,-74 M20,-4 L18,-74" stroke={D.sand} strokeWidth="4" />
        <rect x="-30" y="-6" width="22" height="12" rx="5" fill={D.skinDark} /><rect x="8" y="-6" width="22" height="12" rx="5" fill={D.skinDark} />
      </>
    )}
    <path d={sit ? 'M-50,-90 C-50,-130 -30,-150 0,-150 C30,-150 50,-130 50,-90Z' : 'M-40,-120 C-44,-170 -26,-196 0,-196 C26,-196 44,-170 40,-120Z'} fill={D.cream} />
    <circle cx="0" cy={sit ? -172 : -222} r="30" fill={D.skin} />
    <path d={`M-30,${sit ? -178 : -228} C-30,${sit ? -210 : -260} 30,${sit ? -210 : -260} 30,${sit ? -178 : -228} C14,${sit ? -194 : -244} -14,${sit ? -194 : -244} -30,${sit ? -178 : -228}Z`} fill="#23140d" />
    <circle cx="0" cy={sit ? -204 : -254} r="14" fill="#23140d" />
    {back ? null : <><circle cx="-10" cy={sit ? -170 : -220} r="3" fill="#26180f" /><circle cx="10" cy={sit ? -170 : -220} r="3" fill="#26180f" /></>}
  </g>
);
