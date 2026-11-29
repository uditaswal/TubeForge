"""Shared audio browser using Studio's existing catalog and preview endpoints."""
AUDIO_LIBRARY_HTML = '''
<section class="panel audio-library" id="audio-library">
<h2>Audio library</h2>
<p class="sub">Listen before choosing a track or narrator for an episode. Use the track name or voice ID in your plan.</p>
<label for="libraryMusic">Background music</label><select id="libraryMusic"></select>
<audio id="libraryMusicPlayer" controls preload="none" aria-label="Music preview"></audio>
<label for="libraryVoice">Narrator voice</label><select id="libraryVoice"></select>
<button type="button" id="libraryVoicePlay">Preview voice</button>
<audio id="libraryVoicePlayer" controls preload="none" aria-label="Narrator preview"></audio>
<form id="libraryUpload" class="series-form"><label for="libraryName">New track name</label><input id="libraryName" required maxlength="200">
<label for="libraryFile">Audio file</label><input id="libraryFile" type="file" accept="audio/*" required>
<button type="submit">Upload audio</button></form>
<p id="libraryStatus" role="status" aria-live="polite"></p>
</section>
'''
AUDIO_LIBRARY_SCRIPT = r'''
<script>
(()=>{
const music=document.querySelector('#libraryMusic'),voice=document.querySelector('#libraryVoice'),notice=document.querySelector('#libraryStatus');
async function get(url){const r=await fetch(url);if(!r.ok)throw Error(await r.text());return r.json()}
function options(select,items,key,label){select.replaceChildren(...items.map(x=>{const o=document.createElement('option');o.value=x[key];o.textContent=label(x);return o}));}
let tracks=[];
async function loadMusic(){tracks=await get('/api/music');options(music,tracks,'name',x=>x.name);music.onchange();}
music.onchange=()=>{const player=document.querySelector('#libraryMusicPlayer');player.pause();player.removeAttribute('src');if(tracks.find(x=>x.name===music.value)?.previewable)player.src='/api/music/'+encodeURIComponent(music.value)+'/preview';player.load();};
document.querySelector('#libraryVoicePlay').onclick=()=>{if(!voice.value)return;const p=document.querySelector('#libraryVoicePlayer');p.src='/api/voices/'+encodeURIComponent(voice.value)+'/preview';p.play().catch(e=>notice.textContent='Voice preview unavailable: '+e.message);};
document.querySelector('#libraryUpload').onsubmit=async e=>{e.preventDefault();const button=e.target.querySelector('button');button.disabled=true;notice.textContent='Uploading audio…';try{const file=document.querySelector('#libraryFile').files[0];if(!file)throw Error('Select an audio file');const query=new URLSearchParams({name:document.querySelector('#libraryName').value.trim(),filename:file.name});const csrf=decodeURIComponent((document.cookie.match(/(?:^|; )tubeforge_csrf=([^;]+)/)||[])[1]||'');const r=await fetch('/api/music?'+query,{method:'POST',headers:{'x-csrf-token':csrf,'content-type':'application/octet-stream'},body:file});if(!r.ok)throw Error(await r.text());const saved=await r.json();await loadMusic();music.value=saved.name;music.onchange();notice.textContent='Audio uploaded: '+saved.name;e.target.reset();}catch(error){notice.textContent='Upload failed: '+error.message;}finally{button.disabled=false;}};
Promise.all([loadMusic(),get('/api/voices').then(items=>options(voice,items,'id',x=>x.label+' ('+x.id+')'))]).catch(e=>notice.textContent='Audio library unavailable: '+e.message);
})();
</script>
'''
