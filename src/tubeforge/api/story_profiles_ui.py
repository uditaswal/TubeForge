"""Series profile form, embedded in Batch plans."""
PROFILE_HTML = '''
<section class="panel"><h2>Series profiles</h2>
<label for="storyProfile">Profile for new imports</label><select id="storyProfile"><option value="">Episode settings only</option></select>
<button type="button" id="newStoryProfile">New profile</button>
<form id="storyProfileForm" class="series-form">
<label>Profile ID<input name="profile_id" required pattern="[a-z0-9-]{1,80}" placeholder="mahabharat-series"></label>
<label>Name<input name="name" required maxlength="200"></label>
<label>Account group<select name="account_group_id"><option value="">No group selected</option></select></label><a href="/#accounts">Manage existing account groups</a>
<label>Group destinations<select name="group_platforms"><option value="youtube">YouTube only</option><option value="instagram" disabled>Instagram only (saved selection; parked)</option><option value="all">All group connections (Instagram remains parked)</option></select></label>
<p class="sub">This choice applies to new episode imports. Saved episodes keep their exact destinations; Instagram is never enabled by this choice.</p>
<label>Production pipeline<select name="profile"><option value="standard">Standard</option><option value="kahani">Hindi Kahani (Mahabharat)</option></select></label>
<div id="profileStyle"></div>
<label>Language code<input name="language" value="en" required placeholder="hi for Hindi"></label>
<label>Timezone<input name="timezone" value="Asia/Kolkata" required></label>
<label>Daily release slots (HH:MM, comma separated)<input name="slots" value="09:00,13:00,19:00" required></label>
<label for="storyStartDate">Assign new imports from this date (optional)</label><input type="date" id="storyStartDate">
<label>Publishing mode<select name="dispatch_mode"><option value="manual">Manual dispatch</option><option value="deadline">Automatic dispatch at reviewed deadline</option></select></label>
<label>Prepare upload this many minutes before release<input name="dispatch_lead_minutes" type="number" min="1" max="10080" value="30" required></label>
<p class="sub">New episodes inherit this preference. Review each exact publishing draft before arming its automatic deadline.</p>
<label>Prepare a publishing draft after exact video approval<input name="prepare_draft_after_review" type="checkbox"></label>
<p class="sub">Uses the episode's saved destinations and description. Review and arm the resulting exact post separately; this does not authorize an upload.</p>
<label>Script writer<select name="script_model"><option value="">Configured default writer</option></select></label>
<label>Audience<input name="audience" value="general" required maxlength="200"></label>
<label>Visual source<select name="visual_source"><option value="generated">Generated Story visuals</option><option value="stock">Stock visuals</option></select></label>
<label>Visual style<input name="visual_style" maxlength="100"></label>
<label>Channel watermark<input name="channel_watermark" maxlength="40"></label>
<label>Thumbnail guidance<textarea name="thumbnail_guidance" maxlength="1000"></textarea></label>
<label>Show source credits<input name="show_source_credit" type="checkbox"></label>
<label>Show mascot<input name="show_mascot" type="checkbox"></label>
<label>Default description<textarea name="description" maxlength="5000"></textarea></label>
<label>AI guidance<textarea name="ai_guidance" maxlength="4000"></textarea></label>
<label>Background music<select name="music_track"><option value="">Configured default / theme selection</option></select></label>
<label>Narrator voice<select name="voice_id"><option value="">Configured default voice</option></select></label>
<button type="submit">Save profile defaults</button>
<p id="storyProfileStatus" role="status" aria-live="polite"></p>
</form></section>
'''
PROFILE_SCRIPT = r'''
<script>
(()=>{
const select=document.querySelector('#storyProfile'),form=document.querySelector('#storyProfileForm'),notice=document.querySelector('#storyProfileStatus');let profiles=[],current=null;
const input=k=>form.elements.namedItem(k);const stylePicker=window.TFStylePicker?window.TFStylePicker.mount(document.querySelector('#profileStyle'),{id:'profileStylePreset',label:'Style preset (optional)',disableAll:'Series profiles do not carry a style preset yet. Choose a preset on Batch plans.',emptyLabel:'No preset: keep the profile\u2019s own settings'}):{value:''};let voiceRequest=0;
async function loadProfileVoices(){const version=++voiceRequest,profile=input('profile').value,selected=input('voice_id').value;const r=await fetch('/api/voices?profile='+encodeURIComponent(profile));if(!r.ok)throw Error(await r.text());const voices=await r.json();if(version!==voiceRequest||input('profile').value!==profile)return;const control=input('voice_id');control.replaceChildren(new Option('Configured default voice',''));for(const voice of voices)control.append(new Option(voice.label,voice.id));if(voices.some(v=>v.id===selected))control.value=selected;else if(selected&&current?.settings.voice_id===selected&&current.settings.profile===profile){control.append(new Option(selected+' (saved; preview unavailable)',selected));control.value=selected;}}
input('profile').onchange=()=>loadProfileVoices().catch(error=>notice.textContent='Voice choices unavailable: '+error.message);
function populate(){current=profiles.find(p=>p.profile_id===select.value)||null;input('profile_id').value=current?.profile_id||'';input('profile_id').readOnly=!!current;for(const key of ['name','description','ai_guidance','music_track','voice_id','script_model','audience','visual_source','visual_style','channel_watermark','thumbnail_guidance']){const control=input(key),value=current?.settings[key]||'';if(control.tagName==='SELECT'&&value&&!Array.from(control.options).some(o=>o.value===value))control.append(new Option(value+' (saved selection)',value));control.value=value;}input('audience').value=current?.settings.audience||'general';input('visual_source').value=current?.settings.visual_source||'generated';for(const key of ['show_source_credit','show_mascot','prepare_draft_after_review'])input(key).checked=current?.settings[key]||false;input('dispatch_mode').value=current?.settings.dispatch_mode||'manual';input('dispatch_lead_minutes').value=current?.settings.dispatch_lead_minutes??30;input('language').value=current?.settings.language||'en';stylePicker.value=current?.settings.style_preset||'';input('timezone').value=current?.settings.timezone||'Asia/Kolkata';input('slots').value=(current?.settings.slots||['09:00','13:00','19:00']).join(',');input('account_group_id').value=current?.settings.account_group_id||'';input('profile').value=current?.settings.profile||'standard';input('group_platforms').value=current?(current.settings.group_platforms?.length===1?current.settings.group_platforms[0]:'all'):'youtube';loadProfileVoices().catch(error=>notice.textContent='Voice choices unavailable: '+error.message);}
async function load(){const r=await fetch('/api/story-profiles');if(!r.ok)throw Error(await r.text());profiles=await r.json();const old=select.value;select.replaceChildren(new Option('Episode settings only',''));for(const p of profiles)select.append(new Option(p.settings.name+' · revision '+p.revision,p.profile_id));select.value=old;populate();}
select.onchange=()=>{populate();document.querySelector('#commit').disabled=true;notice.textContent='Validate the plan again after changing profiles.';};
document.querySelector('#newStoryProfile').onclick=()=>{select.value='';populate();input('profile_id').focus();};
form.onsubmit=async e=>{e.preventDefault();const button=form.querySelector('[type="submit"]');button.disabled=true;try{const settings={...(current?.settings||{}),name:input('name').value.trim(),destination_account_ids:current?.settings.destination_account_ids||[]};settings.account_group_id=input('account_group_id').value||null;settings.profile=input('profile').value;settings.group_platforms=input('group_platforms').value==='all'?null:[input('group_platforms').value];if(settings.account_group_id)settings.destination_account_ids=[];delete settings.destination_identities;settings.dispatch_mode=input('dispatch_mode').value;settings.dispatch_lead_minutes=Number(input('dispatch_lead_minutes').value);settings.language=input('language').value.trim();if(stylePicker.value)settings.style_preset=stylePicker.value;else delete settings.style_preset;settings.timezone=input('timezone').value.trim();settings.slots=input('slots').value.split(',').map(s=>s.trim()).filter(Boolean);for(const key of ['description','music_track','voice_id','script_model'])settings[key]=input(key).value.trim()||null;settings.ai_guidance=input('ai_guidance').value.trim();settings.audience=input('audience').value.trim();settings.visual_source=input('visual_source').value;for(const key of ['visual_style','channel_watermark','thumbnail_guidance'])settings[key]=input(key).value.trim()||null;for(const key of ['show_source_credit','show_mascot','prepare_draft_after_review'])settings[key]=input(key).checked;const csrf=decodeURIComponent((document.cookie.match(/(?:^|; )tubeforge_csrf=([^;]+)/)||[])[1]||'');const id=input('profile_id').value;const r=await fetch('/api/story-profiles/'+encodeURIComponent(id),{method:'PUT',headers:{'content-type':'application/json','x-csrf-token':csrf},body:JSON.stringify({expected_revision:current?.revision||0,settings})});if(!r.ok)throw Error(await r.text());await load();select.value=id;populate();document.querySelector('#commit').disabled=true;notice.textContent='Profile saved. Existing episodes retain their settings. Validate new imports to use this revision.';}catch(error){notice.textContent='Could not save: '+error.message;}finally{button.disabled=false;}};
(async()=>{try{await Promise.all([['music_track','/api/music','name','name']].map(async([key,url,id,label])=>{const response=await fetch(url);if(!response.ok)throw Error(await response.text());for(const item of await response.json())input(key).append(new Option(item[label],item[id]));}));const writers=await fetch('/api/content-profiles');if(!writers.ok)throw Error(await writers.text());for(const model of (await writers.json()).script_models){const option=new Option(model.label,model.id);option.disabled=!model.enabled;input('script_model').append(option);}const r=await fetch('/api/account-groups');if(!r.ok)throw Error(await r.text());for(const group of await r.json())input('account_group_id').append(new Option(group.name,group.id));await load();}catch(error){notice.textContent='Profiles unavailable: '+error.message;}})();
})();
</script>
'''
