import React, {createContext, useContext} from 'react';
import {useCurrentFrame} from 'remotion';
import data from './data/timeline.json';
import beatData from './beats';

export type Word = {word: string; start: number; end: number; hl: boolean; scene: number};
export const TL = data as unknown as {fps: number; totalFrames: number; scenes: {id: number; name: string; from: number; to: number; voiceStart: number; voiceEnd: number}[]; words: Word[]};
export const OVERLAP = 10; // frames a scene starts before its nominal start (cross-dissolve)

const Ctx = createContext({from: 0, to: 0, lead: 0, no: 0});
export const SceneProvider: React.FC<{from: number; to: number; lead: number; no: number; children: React.ReactNode}> = ({from, to, lead, no, children}) => (
  <Ctx.Provider value={{from, to, lead, no}}>{children}</Ctx.Provider>
);
/** f: frames since this scene's sequence began; sec: seconds since the scene's nominal start; dur: nominal seconds. */
export function useScene() {
  const frame = useCurrentFrame();
  const {from, to, lead, no} = useContext(Ctx);
  return {f: frame, t: (frame - lead) / 30, sec: (frame - lead) / 30, dur: (to - from) / 30, abs: frame - lead + from, lead, no};
}
/** local time (seconds from scene start) when the n-th word containing `text` of this scene is spoken */
export function wordTime(scene: number, text: string): number {
  const sc = TL.scenes[scene - 1];
  const w = TL.words.find((x) => x.scene === scene && x.word.includes(text));
  return w ? w.start - sc.from / 30 : 0;
}

/** seconds on a scene's own clock (frame/30 inside its Sequence, overlap included) when a word is spoken */
export function wordS(scene: number, text: string, nth = 0): number {
  const sc = TL.scenes[scene - 1];
  const lead = scene === 1 ? 0 : OVERLAP;
  const hits = TL.words.filter((x) => x.scene === scene && x.word.includes(text));
  const w = hits[Math.min(nth, hits.length - 1)];
  return w ? w.start - (sc.from - lead) / 30 : 0;
}
export const sceneSeconds = (scene: number) => {
  const sc = TL.scenes[scene - 1];
  return (sc.to - sc.from) / 30 + (scene === 1 ? 0 : OVERLAP / 30);
};

/** local seconds of the plan beat `action` in scene `scene` (nth occurrence); with no such beat, the word the reel always used. */
export function beatS(scene: number, action: string, fallbackWord: string, nth = 0): number {
  const hits = (beatData[String(scene)] || []).filter((b) => b.action === action);
  const hit = hits[Math.min(nth, hits.length - 1)];
  return wordS(scene, hit ? hit.at_word : fallbackWord);
}

/** the plan's on-screen label for a scene (place_label, carried as a `scene_label` entry); with none, the text the reel always showed. */
export function planLabel(scene: number, fallback: string): string {
  const hit = (beatData[String(scene)] || []).find((b) => b.action === 'scene_label');
  return hit && hit.text ? hit.text : fallback;
}

import type {Tod} from './tod';
export type {Tod};
/** time of day the plan gives scene `no` (1-based); the original reel has none (each scene keeps its own light). */
export function sceneTod(no: number): Tod | undefined {
  return (TL.scenes[no - 1] as unknown as {tod?: Tod} | undefined)?.tod;
}

/** local seconds of every plan beat with this action in scene `no` (empty when the plan has none) */
export function beatTimes(no: number, action: string): number[] {
  return (beatData[String(no)] || []).filter((b) => b.action === action && b.at_word).map((b) => wordS(no, b.at_word));
}
export function sceneData(no: number): {cast?: {id: string; rig: string; position: string; expression: string; pose: string}[]; props?: string[]; place?: string; tpl?: string} {
  return (TL.scenes[no - 1] as never) || {};
}
export function planBeatLabels(no: number): {t: number; text: string}[] {
  return (beatData[String(no)] || []).filter((x) => x.action === 'place_label' && x.at_word && x.text).map((x) => ({t: wordS(no, x.at_word), text: x.text as string}));
}
