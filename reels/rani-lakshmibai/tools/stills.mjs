// Bundle once, render many stills.  Usage: node tools/stills.mjs <CompId> <outDir> <frame[,frame...]> [prefix]
import {bundle} from '@remotion/bundler';
import {renderStill, selectComposition, openBrowser} from '@remotion/renderer';
import path from 'node:path';
import fs from 'node:fs';
const [,, comp, outDir, frames, prefix = comp] = process.argv;
fs.mkdirSync(outDir, {recursive: true});
const entry = path.resolve('src/index.ts');
const serveUrl = await bundle({entryPoint: entry, publicDir: path.resolve('public')});
let browser;
for (let i = 0; i < 8 && !browser; i++) {
  try { browser = await openBrowser('chrome', {browserExecutable: null, chromiumOptions: {gl: 'angle'}}); }
  catch (e) { console.log('browser launch retry', i + 1); }
}
const composition = await selectComposition({serveUrl, id: comp, puppeteerInstance: browser, timeoutInMilliseconds: 600000});
for (const f of frames.split(',').map(Number)) {
  const out = path.join(outDir, `${prefix}-${String(f).padStart(4, '0')}.jpg`);
  const t = Date.now();
  await renderStill({composition, serveUrl, frame: f, output: out, imageFormat: 'jpeg', jpegQuality: 90, puppeteerInstance: browser, timeoutInMilliseconds: 600000});
  console.log('frame', f, '->', out, ((Date.now() - t) / 1000).toFixed(1) + 's');
}
await browser.close({silent: true});
