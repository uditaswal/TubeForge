// node build.mjs <reelSrcDir> <timelineJson> <outFile>   (esbuild must be resolvable: NODE_PATH or local node_modules)
import {createRequire} from 'node:module';
import path from 'node:path';
const require = createRequire(import.meta.url);
const esbuild = require(process.env.ESBUILD_PATH || 'esbuild');
const [reelSrc, timeline, outFile] = process.argv.slice(2);
const here = path.dirname(new URL(import.meta.url).pathname);
await esbuild.build({
  entryPoints: [path.join(here, 'entry.tsx')],
  bundle: true, minify: true, format: 'iife', target: 'chrome110', jsx: 'transform', outfile: outFile, logLevel: 'info',
  alias: {'@reel': reelSrc, remotion: path.join(here, 'remotion-shim.ts')},
  nodePaths: (process.env.NODE_PATH || '').split(':').filter(Boolean),
  plugins: [{name: 'timeline-fixture', setup(b) { b.onResolve({filter: /data\/timeline\.json$/}, () => ({path: path.resolve(timeline)})); }}],
});
