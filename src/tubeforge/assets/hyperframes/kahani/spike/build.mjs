// node build.mjs <reelSrcDir> <timelineJson> <outFile> [beatsJson]      env: ENTRY=entry.tsx|reel-entry.tsx, ESBUILD_PATH, NODE_PATH
import {createRequire} from 'node:module';
import path from 'node:path';
const require = createRequire(import.meta.url);
const esbuild = require(process.env.ESBUILD_PATH || 'esbuild');
const [reelSrc, timeline, outFile, beats] = process.argv.slice(2);
const here = path.dirname(new URL(import.meta.url).pathname);
await esbuild.build({
  entryPoints: [path.join(here, process.env.ENTRY || 'entry.tsx')],
  bundle: true, minify: true, format: 'iife', target: 'chrome110', jsx: 'transform', outfile: outFile, logLevel: 'info',
  alias: {'@reel': reelSrc, remotion: path.join(here, 'remotion-shim.ts')},
  nodePaths: (process.env.NODE_PATH || '').split(':').filter(Boolean),
  plugins: [{name: 'plan-data', setup(b) {
    b.onResolve({filter: /data\/timeline\.json$/}, () => ({path: path.resolve(timeline)}));
    if (beats) b.onResolve({filter: /^\.\/beats$/}, () => ({path: path.resolve(beats)}));
  }}],
});
