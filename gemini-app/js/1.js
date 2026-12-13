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
function renderJob(){document.querySelectorAll('[data-c]').forEach(i=>i.value=J.client[i.dataset.c]||'');$('#jdate').value=J.date||''}
async function loadJobs(){const box=$('#jobs');try{const r=await api('jobs.php','list');box.innerHTML=r.jobs.length?r.jobs.map(j=>`<button data-open="${esc(j.id)}"><b>${esc(j.business||'Untitled job')}</b><span class="mute">${esc(prettyDate(j.date))}</span></button>`).join(''):'<p class="mute">No saved jobs yet. Fill in a job and tap Save.</p>'}catch(e){box.innerHTML='<p class="mute">Could not load saved jobs.</p>'}}
async function openJob(id){if(dirty&&pendingOpen!==id){pendingOpen=id;return toast('This job has unsaved changes. Tap the job again to open it anyway.')}pendingOpen=null;setStatus('Opening…');
  try{const r=await api('jobs.php','get',null,'&id='+encodeURIComponent(id));J=fixJob(Object.assign(newJob(),r.job));dirty=false;setStatus('Saved');renderJob();toast('Opened '+(J.client.business||'job'))}catch(e){setStatus('Not opened');toast(e.message)}}
async function save(){const b=$('#save');b.disabled=true;setStatus('Saving…');try{J.updated=Date.now();await api('jobs.php','save',{job:J});dirty=false;setStatus('Saved');toast('Job saved');loadJobs()}catch(e){setStatus('Not saved');toast('Save failed: '+e.message)}b.disabled=false}

/* photos */
function renderPhotos(){const has=J.photos.length>0;$('#noPhotos').hidden=has;$('#photos').innerHTML=J.photos.map((p,i)=>`<figure><img src="${p.d}" alt="Photo ${i+1}"><button class="x" data-rmph="${esc(p.id)}" aria-label="Remove photo ${i+1}">×</button></figure>`).join('')}
async function addFiles(files){for(const f of files){try{const u=URL.createObjectURL(f);const im=await loadImg(u);URL.revokeObjectURL(u);const r=toJpeg(im,1536,.9);J.photos.push({id:'p'+Math.random().toString(36).slice(2,10),...r})}catch(e){toast('Could not read one of the photos')}}markDirty();renderPhotos();if(J.photos.length)toast('Photos added. Next: pick colors on the Colors step.')}

