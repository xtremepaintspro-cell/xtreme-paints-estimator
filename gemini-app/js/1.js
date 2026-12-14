/* server */
async function api(file,a,data,qs){const h={'X-Pass':PASS};let opt={method:'GET',headers:h};if(data){h['Content-Type']='application/json';opt={method:'POST',headers:h,body:JSON.stringify({a,...data})}}
  let r;try{r=await fetch('api/'+file+(data?'':'?a='+a+(qs||'')),opt)}catch(e){throw new Error('No connection. Check your internet and try again.')}
  let j;try{j=await r.json()}catch(e){throw new Error('Server error ('+r.status+')')}
  if(!r.ok||j.error){const e=new Error(j.error||('Error '+r.status));e.status=r.status;throw e}return j}

/* lock */
let lockMode='login';
function showLock(mode,msg){lockMode=mode;$('#lock').hidden=false;const p=$('#lockPass'),b=$('#lockBtn');p.hidden=b.hidden=mode==='offline';p.value='';
  $('#lockMsg').textContent=msg||(mode==='setup'?'Create a passcode for this app. You will use it to open the estimator on your phone and computer.':mode==='login'?'Enter your passcode.':'Could not reach the server.');b.textContent=mode==='setup'?'Create passcode':'Unlock';p.autocomplete=mode==='setup'?'new-password':'current-password';if(!p.hidden)setTimeout(()=>p.focus(),50)}
$('#lockForm').addEventListener('submit',async e=>{e.preventDefault();const v=$('#lockPass').value;if(!v)return;const b=$('#lockBtn');b.disabled=true;
  try{if(lockMode==='setup'){PASS=v;await api('settings.php','setup',{pass:v})}PASS=v;await afterLogin();ls.set('xp_pass',v)}catch(err){PASS='';showLock(lockMode,err.message==='Wrong passcode'?'Wrong passcode. Try again.':err.message)}b.disabled=false});
async function boot(){try{const s=await api('settings.php','status');if(!s.setup)return showLock('setup');if(PASS){try{await afterLogin();return}catch(e){}}showLock('login')}catch(e){showLock('offline','Could not reach the server. Check your connection and reload.')}}
async function afterLogin(){const s=await api('settings.php','check');hasKey=!!s.hasKey;CO={...CO,...(s.company||{})};await loadLogo();$('#lock').hidden=true;renderJob();loadJobs();if(!hasKey)toast('Add your Gemini API key in Settings to make the images.')}
async function loadLogo(){logoInfo=null;if(!CO.logo)return;try{const im=await loadImg(CO.logo);logoInfo={d:CO.logo,w:im.naturalWidth,h:im.naturalHeight};$('#logoSlot').innerHTML='';const i=document.createElement('img');i.src=CO.logo;i.alt='';$('#logoSlot').appendChild(i)}catch(e){}}

/* tabs */
function showTab(t){document.querySelectorAll('.tabs button').forEach(b=>b.setAttribute('aria-selected',b.dataset.tab===t));document.querySelectorAll('.panel').forEach(p=>p.hidden=p.id!=='tab-'+t);({job:renderJob,photos:renderPhotos,colors:renderColors,scope:renderScope,est:renderEst,send:renderSend,set:renderSet})[t]();scrollTo({top:0})}
const onTab=t=>!$('#tab-'+t).hidden;

/* job */
const ST=[['new','Not sent yet','#7a746b'],['sent','Quote sent','#2b6cb0'],['talked','Spoke with client','#b7791f'],['won','Won','#1f8a4c'],['lost','Lost','#9b2c2c']];
const stInfo=v=>ST.find(x=>x[0]===v)||ST[0];
const badge=v=>{const[,l,c]=stInfo(v);return`<span class="stb" style="background:${c}">${l}</span>`};
const shortDate=s=>{if(!s)return'';const[y,m,d]=s.split('-').map(Number);return new Date(y,m-1,d).toLocaleDateString('en-US',{month:'short',day:'numeric'})};
let JOBS=[],jobFilter='all';
function renderJob(){document.querySelectorAll('[data-c]').forEach(i=>i.value=J.client[i.dataset.c]||'');$('#jdate').value=J.date||'';$('#curGo').hidden=!J.updated;$('#curHint').hidden=!!J.updated;renderTrack();renderJobList()}
function renderTrack(){const t=J.track;$('#stSeg').innerHTML=ST.map(([v,l])=>`<button data-trk="${v}" aria-pressed="${t.status===v}">${l}</button>`).join('');$('#curStatus').innerHTML=badge(t.status);
  $('#trackLog').innerHTML=t.log.length?t.log.map((e,i)=>`<li><span><b>${esc(prettyDate(e.d))}</b> · ${e.type==='sent'?'Quote sent':e.type==='talked'?'Spoke with client':esc(e.type)}${e.note?': '+esc(e.note):''}</span><button class="x" data-lgd="${i}" aria-label="Remove note">×</button></li>`).join(''):'<li class="mute">Nothing logged yet.</li>'}
function addLog(type,note){const t=J.track;t.log.unshift({d:today(),type,note:note||''});if(type==='sent'){t.sentAt=today();if(t.status==='new')t.status='sent'}if(type==='talked'){t.spokeAt=today();if(t.status==='new'||t.status==='sent')t.status='talked'}markDirty();renderTrack()}
function renderJobList(){const box=$('#jobs');if(!box)return;const q=($('#jobQ').value||'').trim().toLowerCase();
  const cnt=v=>JOBS.filter(j=>v==='all'||j.status===v).length;
  $('#jobFilter').innerHTML=[['all','All']].concat(ST.map(x=>[x[0],x[1]])).map(([v,l])=>`<button data-jf="${v}" aria-pressed="${jobFilter===v}">${l} (${cnt(v)})</button>`).join('');
  const list=JOBS.filter(j=>(jobFilter==='all'||j.status===jobFilter)&&(!q||[j.business,j.contact,j.address].join(' ').toLowerCase().includes(q)));
  box.innerHTML=!JOBS.length?'<p class="mute">No saved jobs yet. Fill in a job and tap Save.</p>':!list.length?'<p class="mute">No jobs match.</p>':list.map(j=>{const last=j.status==='talked'&&j.spokeAt?'Spoke '+shortDate(j.spokeAt):j.sentAt?'Sent '+shortDate(j.sentAt):'';
    return`<div class="jcard ${j.id===J.id?'cur':''}"><button class="jopen" data-open="${esc(j.id)}">${/^data:image\/(jpeg|png);base64,[A-Za-z0-9+/=]+$/.test(j.thumb||'')?`<img src="${j.thumb}" alt="">`:'<span class="noimg"></span>'}<span class="jt"><b>${esc(j.business||'Untitled job')}</b><small>${esc([j.contact,j.address].filter(Boolean).join(' · ')||'No contact yet')}</small><small>${esc(prettyDate(j.date))}${j.total?' · '+money(j.total):''}${last?' · '+esc(last):''}</small>${j.lastNote?`<small>“${esc(j.lastNote)}”</small>`:''}</span></button>
      <div class="jside">${badge(j.status)}<select data-jst="${esc(j.id)}" aria-label="Change status">${ST.map(([v,l])=>`<option value="${v}" ${v===j.status?'selected':''}>${l}</option>`).join('')}</select></div></div>`}).join('')}
async function loadJobs(){try{const r=await api('jobs.php','list');JOBS=r.jobs||[];renderJobList()}catch(e){$('#jobs').innerHTML='<p class="mute">Could not load saved jobs.</p>'}}
async function setJobStatus(id,status){try{const r=await api('jobs.php','status',{id,status,today:today()});const m=JOBS.find(j=>j.id===id);if(m){m.status=status;m.sentAt=r.track.sentAt||'';m.spokeAt=r.track.spokeAt||''}if(J.id===id){J.track=r.track;renderTrack()}renderJobList();toast('Status updated')}catch(e){toast(e.message);loadJobs()}}
async function openJob(id){if(dirty&&pendingOpen!==id){pendingOpen=id;return toast('This job has unsaved changes. Tap the job again to open it anyway.')}pendingOpen=null;setStatus('Opening…');
  try{const r=await api('jobs.php','get',null,'&id='+encodeURIComponent(id));J=fixJob(Object.assign(newJob(),r.job));dirty=false;setStatus('Saved');renderJob();$('#curJob').scrollIntoView({behavior:'smooth',block:'start'});toast('Opened '+(J.client.business||'job')+'. Its images, estimate and PDF are ready.')}catch(e){setStatus('Not opened');toast(e.message)}}
async function makeThumb(){const ch=J.choice?J.palettes[LET.indexOf(J.choice)]:null,pick=p=>p&&p.sig===sig(p)&&J.photos.map(ph=>p.imgs?.[ph.id]).find(Boolean);const src=pick(ch)||J.palettes.map(pick).find(Boolean)||J.photos[0];if(!src)return'';try{return toJpeg(await loadImg(src.d),160,.6).d}catch(e){return''}}
async function save(){const b=$('#save');b.disabled=true;setStatus('Saving…');try{J.updated=Date.now();J.sum={total:totals().total};J.thumb=await makeThumb();await api('jobs.php','save',{job:J});dirty=false;setStatus('Saved');toast('Job saved');$('#curGo').hidden=false;$('#curHint').hidden=true;loadJobs()}catch(e){setStatus('Not saved');toast('Save failed: '+e.message)}b.disabled=false}

/* photos */
function renderPhotos(){const has=J.photos.length>0;$('#noPhotos').hidden=has;$('#photos').innerHTML=J.photos.map((p,i)=>`<figure><img src="${p.d}" alt="Photo ${i+1}"><button class="x" data-rmph="${esc(p.id)}" aria-label="Remove photo ${i+1}">×</button></figure>`).join('')}
async function addFiles(files){for(const f of files){try{const u=URL.createObjectURL(f);const im=await loadImg(u);URL.revokeObjectURL(u);const r=toJpeg(im,1536,.9);J.photos.push({id:'p'+Math.random().toString(36).slice(2,10),...r})}catch(e){toast('Could not read one of the photos')}}markDirty();renderPhotos();if(J.photos.length)toast('Photos added. Next: pick colors on the Colors step.')}

