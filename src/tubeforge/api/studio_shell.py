"""Reference-inspired shell for the real Creator Studio dashboard.

The dashboard prototype is a visual reference only. This shell moves existing
API-backed controls into navigable sections without replacing their handlers.
"""
import html

from tubeforge.api.design_system import design_head, render_app_shell, render_sidebar


STUDIO_NAV_ITEMS = [
    ("references", "/references", "Reference videos"),
    ("long-form", "/long-form", "Long-form scripts"),
    ("plans", "/plans", "All plans"),
    ("batch", "/batch", "Batch plans"),
    ("clips", "/clips", "Clips"),
    ("studio", "/#studio", "Studio"),
    ("generations", "/#generations", "Generations"),
    ("scheduling", "/#scheduling", "Scheduling"),
    ("accounts", "/#accounts", "Accounts"),
    ("media", "/#media", "Media tools"),
    ("publishing", "/#publishing", "Publishing"),
    ("images", "/library/images", "Media library"),
    ("telemetry", "/telemetry", "Costs & Timing"),
    ("settings", "/settings", "Settings"),
]


def render_studio_sidebar(active: str) -> str:
    """Sidebar for standalone pages (Batch plans, Day review, ...). Shared with the design system."""
    return render_sidebar(active, STUDIO_NAV_ITEMS)


def wrap_studio_page(active: str, username: str | None, breadcrumb: str, main_html: str) -> str:
    """Design-system chrome (sidebar, top bar) around a standalone page's main content.

    Design tags come first. The page's component styles follow the config: Tailwind's Play CDN only
    applies @apply rules that are inside the body after the config script (a head style is read too early).
    """
    return (
        design_head()
        + render_app_shell(active, STUDIO_NAV_ITEMS, breadcrumb, username)
        + main_html
        + "</div></div>"
    )


STUDIO_STATIC_MENU_SCRIPT = r"""
document.querySelectorAll('#signOutButton').forEach(button=>button.addEventListener('click',async()=>{button.disabled=true;try{const csrf=decodeURIComponent((document.cookie.match(/(?:^|; )tubeforge_csrf=([^;]+)/)||[])[1]||'');await fetch('/logout',{method:'POST',headers:{'x-csrf-token':csrf}});}catch(_){}finally{location.assign('/login');}}));
"""


STUDIO_SCRIPT = r"""<script>
(() => {
  const shell=document.querySelector('.shell'), grid=shell?.querySelector('.studio-grid');
  if(!shell||!grid)return;
  const header=document.querySelector('#spaTopbar');
  const connection=document.querySelector('#connection');
  const authInfo=document.querySelector('#authInfo');
  const crumb=document.querySelector('#studioBreadcrumb');
  const nav=document.querySelector('aside[data-nav]');
  const backdrop=document.querySelector('.tf-nav-backdrop');
  const publishing=shell.querySelector('#publishVideo')?.closest('.panel');
  const accounts=shell.querySelector('#accountProfileForm')?.closest('.panel');
  const scheduling=shell.querySelector('#bulkTopics')?.closest('.panel');
  if(!header||!connection||!authInfo||!crumb||!nav||!backdrop||!publishing||!accounts||!scheduling)return;
  const labels={studio:['Studio','See current work and create a video.'],generations:['Generations','Review saved videos, inputs, scripts and activity.'],scheduling:['Scheduling','Choose an account to manage its topic queue and generation schedules.'],accounts:['Accounts','Manage local account profiles and verified connections.'],media:['Media tools','Clip an existing source or add licensed music.'],publishing:['Publishing','Prepare exact video and destination drafts for review.']};
  if(authInfo){
    const username=authInfo.dataset.username||'';
    authInfo.replaceChildren();
    const label=document.createElement('span');label.className='hidden whitespace-nowrap sm:inline';label.textContent=username?('Signed in as '+username):'Local access';authInfo.append(label);
    if(username){
      const signOut=document.createElement('button');signOut.type='button';signOut.id='signOutButton';signOut.className='inline-flex h-8 items-center whitespace-nowrap rounded-md border border-tf-line-strong bg-tf-raised px-3 text-sm font-medium text-tf-text hover:border-tf-muted';signOut.textContent='Sign out';
      signOut.addEventListener('click',async()=>{signOut.disabled=true;try{const csrf=decodeURIComponent((document.cookie.match(/(?:^|; )tubeforge_csrf=([^;]+)/)||[])[1]||'');await fetch('/logout',{method:'POST',headers:{'x-csrf-token':csrf}});}catch(_){}finally{location.assign('/login');}});
      authInfo.append(signOut);
    }
  }
  const pages={};
  for(const [key,[title,description]] of Object.entries(labels)){
    const page=document.createElement('section');page.className='studio-page';page.dataset.studioPage=key;page.id='studio-'+key;
    const head=document.createElement('div');head.className='studio-page-head';
    const heading=document.createElement('div');const h1=document.createElement('h1');h1.textContent=title;const p=document.createElement('p');p.textContent=description;heading.append(h1,p);head.append(heading);page.append(head);pages[key]=page;shell.append(page);
  }
  const overview=document.createElement('section');overview.className='panel studio-overview';overview.innerHTML='<h2>Work in progress</h2><p class="sub">Queued topics and saved generation states across accounts.</p><div id="studioOverviewStatus" class="sub" role="status">Loading queue…</div><div id="studioOverviewList" class="studio-overview-list"></div><p><a href="#scheduling">Open account queues and schedules</a></p>';
  const createPanel=grid.children[0],generationList=grid.children[1];createPanel.id='createPanel';generationList.classList.add('generation-list');pages.studio.append(overview,createPanel);pages.generations.append(generationList);grid.remove();const releaseControls=document.querySelector('#releaseControls');if(releaseControls)pages.publishing.append(releaseControls);pages.publishing.append(publishing);pages.accounts.append(accounts);pages.scheduling.append(scheduling);
  const clipPanel=shell.querySelector('#clipsLink'),musicPanel=shell.querySelector('#musicUpload')?.closest('fieldset');if(clipPanel)pages.media.append(clipPanel);if(musicPanel)pages.media.append(musicPanel);
  const voiceEx=document.createElement('section');voiceEx.className='panel';voiceEx.id='voiceExamples';voiceEx.innerHTML='<h2>Voice examples</h2><p class="sub">Saved narration for comparison only. Videos for upload use the Google voice; the local voice is kept here as an example and is not used as a fallback (Settings).</p><div id="voiceExStatus" class="sub" role="status">Loading voice examples…</div><div id="voiceExList" style="display:grid;gap:12px;margin-top:8px"></div>';pages.media.append(voiceEx);
  (async()=>{const st=voiceEx.querySelector('#voiceExStatus'),list=voiceEx.querySelector('#voiceExList');try{const r=await fetch('/api/voice-examples');if(!r.ok)throw new Error('HTTP '+r.status);const rows=await r.json();st.textContent=rows.length?'':'No voice examples saved yet.';for(const x of rows){const box=document.createElement('div');box.style.cssText='border:1px solid rgba(148,163,184,.18);border-radius:10px;padding:10px 12px';const h=document.createElement('strong');h.textContent=x.title;const meta=document.createElement('div');meta.className='sub';meta.textContent=[x.engine,x.voice,x.made,x.duration_seconds?Math.round(x.duration_seconds/60)+' min':null].filter(Boolean).join(', ');const v=document.createElement('p');v.className='sub';v.textContent=x.verdict||'';const au=document.createElement('audio');au.controls=true;au.preload='none';au.src=x.url;au.style.width='100%';au.setAttribute('aria-label','Play '+x.title);const dl=document.createElement('a');dl.href=x.download_url;dl.textContent='Download';dl.className='button small secondary';const path=document.createElement('code');path.style.cssText='display:block;user-select:all;word-break:break-all;font-size:12px;margin-top:6px';path.textContent=x.scp||'';box.append(h,meta,v,au,dl,path);list.append(box)}}catch(e){st.textContent='Voice examples could not be loaded ('+e.message+'). Refresh to try again.'}})();
  // Reuse the Studio selectors and their preview handlers in Media tools.
  // Form association keeps the selected voice/music in subsequent Studio jobs.
  const createForm=shell.querySelector('#createForm');
  // Move the existing nodes rather than cloning them: their handlers, values and form association stay intact.
  function groupRange(title,start,end){
    if(!createForm||!start||!end||start.parentElement!==createForm||end.parentElement!==createForm)return null;
    const nodes=[];let node=start;while(node){nodes.push(node);if(node===end)break;node=node.nextElementSibling;}
    if(nodes[nodes.length-1]!==end)return null;
    const group=document.createElement('details');group.className='studio-options';
    const summary=document.createElement('summary');summary.textContent=title;
    const content=document.createElement('div');content.className='studio-options-content';
    group.append(summary,content);start.before(group);for(const item of nodes)content.append(item);return content;
  }
  const byName=name=>createForm?.querySelector('[name="'+name+'"]')?.closest('label');
  // The watermark field sits inside its own wrapper: group the form child that holds it.
  const formChild=node=>{while(node&&node.parentElement!==createForm)node=node.parentElement;return node;};
  groupRange('On-screen branding',formChild(byName('show_source_credit')),formChild(byName('channel_watermark')));
  groupRange('Video and review settings',byName('channel_identity'),byName('captions_enabled'));
  const thumbnail=createForm?.querySelector('#thumbnailGuidance');
  const scriptBar=createForm?.querySelector('.st-bar');
  groupRange('Script and thumbnail guidance',thumbnail?.previousElementSibling,scriptBar);
  const submit=createForm?.querySelector('button[type="submit"]');
  const audioGroup=document.createElement('details');audioGroup.className='studio-options';
  const audioSummary=document.createElement('summary');audioSummary.textContent='Narrator, audio and music';
  const audioContent=document.createElement('div');audioContent.className='studio-options-content';
  audioGroup.append(audioSummary,audioContent);submit?.before(audioGroup);
  // The audio style, voice source and Google voice choices belong with the narrator, not in the general review settings.
  for(const name of ['audio_delivery','voice_source','google_voice']){const label=createForm?.querySelector('[name="'+name+'"]')?.closest('label');if(label)audioContent.append(label);}
  // Native validation can focus a required control even when its section was collapsed.
  createForm?.addEventListener('invalid',event=>{for(let parent=event.target.parentElement;parent&&parent!==createForm;parent=parent.parentElement)if(parent.tagName==='DETAILS')parent.open=true;},true);
  const sharedMediaControls=['voiceSelect','musicSelect'].map(id=>shell.querySelector('#'+id)?.closest('label')).filter(Boolean);
  const library=document.createElement('section');library.className='panel';
  const libraryTitle=document.createElement('h2');libraryTitle.textContent='Music library and voices';
  const libraryHelp=document.createElement('p');libraryHelp.className='sub';libraryHelp.textContent='Listen to available tracks and narrator samples. Studio selections are retained; choose saved series defaults in Batch plans.';
  library.append(libraryTitle,libraryHelp);pages.media.prepend(library);
  for(const control of sharedMediaControls)for(const select of control.querySelectorAll('select'))select.setAttribute('form','createForm');
  function placeMediaControls(key){for(const control of sharedMediaControls){if(key==='media')library.append(control);else audioContent.append(control);}}
  async function refreshOverview(){try{const responses=await Promise.all(['/api/topics?queue_overview=true','/api/jobs','/api/schedules','/api/social-accounts'].map(url=>fetch(url)));if(responses.some(response=>!response.ok))throw Error('API unavailable');const [topics,jobs,schedules,accounts]=await Promise.all(responses.map(response=>response.json()));const byJob=new Map(jobs.map(job=>[job.id,job])),byAccount=new Map(accounts.map(account=>[account.id,account]));const terminal=new Set(['final_ready','publication_approval_required','publication_ready','published','failed_validation','failed_exhausted','cancelled','auth_required']);const waitingStates=new Set(['script_approval_required','preview_ready','preview_approval_required','publish_approval_required','failed_retryable']);const queued=topics.filter(topic=>topic.status==='ready'||topic.status==='generating'&&topic.job_state==='topic_created'),waiting=topics.filter(topic=>topic.status==='generating'&&waitingStates.has(topic.job_state)),active=topics.filter(topic=>topic.status==='generating'&&topic.job_state&&topic.job_state!=='topic_created'&&!terminal.has(topic.job_state)&&!waitingStates.has(topic.job_state));overview.querySelector('#studioOverviewStatus').textContent=queued.length+' queued · '+active.length+' generating · '+waiting.length+' waiting · '+schedules.filter(schedule=>schedule.enabled).length+' enabled schedules';const list=overview.querySelector('#studioOverviewList');list.replaceChildren();for(const topic of [...active,...waiting,...queued].slice(0,8)){const item=document.createElement('div');item.className='studio-overview-item';const title=document.createElement('strong');title.textContent=topic.title;const detail=document.createElement('span'),job=byJob.get(topic.generation_job_id),account=byAccount.get(topic.account_id);detail.textContent=(account?account.display_name+' · '+account.platform:'Unassigned')+' · '+(topic.job_state?topic.job_state.replaceAll('_',' ')+(job&&job.latest_event?' · '+(job.latest_event.stage||job.latest_event.event_type).replaceAll('_',' '):''):'Queued');item.append(title,detail);if(topic.generation_job_id){const link=document.createElement('a');link.href='#generations';link.textContent='Open generation';link.onclick=()=>sessionStorage.setItem('tubeforge:focus-job',topic.generation_job_id);item.append(link);}list.append(item);}if(!queued.length&&!active.length&&!waiting.length){const empty=document.createElement('p');empty.className='sub';empty.textContent='No topics are queued or generating. Add topics under an account in Scheduling.';list.append(empty);}}catch(_){overview.querySelector('#studioOverviewStatus').textContent='Could not refresh queue; showing last known items.';}}
  refreshOverview();setInterval(refreshOverview,10000);
  function closeMenu(restoreFocus=false){nav.dataset.open='false';backdrop.hidden=true;const menu=document.querySelector('[data-nav-open]');if(menu){menu.setAttribute('aria-expanded','false');if(restoreFocus)menu.focus();}}
  function showPage(){const key=Object.hasOwn(pages,location.hash.slice(1))?location.hash.slice(1):'studio';const transferFocus=nav.contains(document.activeElement);for(const [name,page] of Object.entries(pages))page.hidden=name!==key;for(const link of nav.querySelectorAll('a[href^="/#"]')){if(link.getAttribute('href')==='/#'+key)link.setAttribute('aria-current','page');else link.removeAttribute('aria-current');}crumb.replaceChildren(document.createTextNode('Workspace / '));const strong=document.createElement('strong');strong.className='font-semibold text-tf-text';strong.textContent=labels[key][0];crumb.append(strong);closeMenu();if(transferFocus){const heading=pages[key].querySelector('h1');heading.tabIndex=-1;heading.focus({preventScroll:true});}window.scrollTo(0,0);}
  backdrop.addEventListener('click',()=>closeMenu(true));
  window.addEventListener('hashchange',()=>{showPage();placeMediaControls(location.hash.slice(1));});showPage();placeMediaControls(location.hash.slice(1));
})();
</script>"""
