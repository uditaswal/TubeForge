import React, {createContext, useContext} from 'react';

/** The series' character sheets (kahani CharacterSheet): rig kind and palette. Empty for the original reel (rigs keep their built-in colours). */
export type Sheet = {id: string; rig: string; display_name?: string; traits?: string[]; palette: {garment: string; accent: string; skin: string; hair: string}};
export const CastCtx = createContext<Sheet[]>([]);
/** palette of the first character with this rig, or undefined */
export function useRigPalette(rig: string) {
  const sheets = useContext(CastCtx);
  return sheets.find((s) => s.rig === rig)?.palette;
}
export function useSheets() { return useContext(CastCtx); }
