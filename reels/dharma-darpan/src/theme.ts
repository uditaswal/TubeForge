export const W = 1080;
export const H = 1920;
export const FPS = 30;
export const C = {
  gold: '#FFC93C', goldDeep: '#C8921A', goldPale: '#FFE9A8',
  crimson: '#9B1B2A', crimsonDark: '#5E0F1B', saffron: '#F08A24',
  ivory: '#F3E7D0', skin: '#C58D62', skinDark: '#9A6644', skinLight: '#E0AB80',
  night: '#070B1A', navy: '#0E1633', stone: '#8C7A63', stoneDark: '#4B3F33',
  teal: '#1E5460', redcoat: '#B3202B',
};
export function rng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
export const clamp = (v: number, a = 0, b = 1) => Math.max(a, Math.min(b, v));
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
export const ease = (t: number) => { t = clamp(t); return t * t * (3 - 2 * t); };
export const easeOut = (t: number) => 1 - Math.pow(1 - clamp(t), 3);
export const easeInOut = (t: number) => { t = clamp(t); return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; };
