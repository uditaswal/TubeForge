// Renders one hero still per scene from the real Reel (captions + transitions included) and tiles them into storyboard/storyboard.jpg
import {execFileSync} from 'node:child_process';
import fs from 'node:fs';
const frames = process.argv[2] || '147,327,504,793,942,1134,1230,1308,1422,1560';
execFileSync('node', ['tools/stills.mjs', 'Reel', 'storyboard/frames', frames, 'f'], {stdio: 'inherit'});
const list = frames.split(',').map((f) => `storyboard/frames/f-${String(f).padStart(4, '0')}.jpg`);
const inputs = list.flatMap((f) => ['-i', f]);
const n = list.length;
const filt = list.map((_, i) => `[${i}:v]scale=432:768[v${i}]`).join(';') + ';' + list.map((_, i) => `[v${i}]`).join('') + `xstack=inputs=${n}:layout=${list.map((_, i) => `${(i % 5) * 432}_${Math.floor(i / 5) * 768}`).join('|')}[o]`;
execFileSync('ffmpeg', ['-y', '-loglevel', 'error', ...inputs, '-filter_complex', filt, '-map', '[o]', '-frames:v', '1', '-q:v', '3', 'storyboard/storyboard.jpg'], {stdio: 'inherit'});
console.log('storyboard/storyboard.jpg');
