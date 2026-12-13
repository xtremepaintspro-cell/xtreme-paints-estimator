/* colors */
const galList=()=>[...(J.sugg||[]),...PRESETS];
function renderGallery(){$('#gal').innerHTML=galList().map(p=>{const si=J.palettes.findIndex(x=>x.key===p.key);return`<button class="gcard" data-pk="${esc(p.key)}" aria-pressed="${si>=0}"><div class="gstripe">${p.colors.map(c=>`<i style="background:${esc(c.hex)}"></i>`).join('')}</div><div class="gt"><b>${esc(p.name)}</b><small>${p.colors.map((c,z)=>ZN[z]+': '+esc(c.n)+' '+esc(c.name)).join('<br>')}</small></div>${si>=0?`<span class="gsel">${LET[si]}</span>`:''}${String(p.key).startsWith('ai')?'<span class="badge gai">Gemini pick</span>':''}</button>`}).join('')}
function togglePal(k){const i=J.palettes.findIndex(x=>x.key===k);if(i>=0)J.palettes.splice(i,1);else{if(J.palettes.length>=4)return toast('You can pick up to 4. Tap a picked one to remove it first.');const p=galList().find(x=>x.key===k);if(!p)return;J.palettes.push(clone(p))}markDirty();renderColors()}
function missing(){let n=0;J.palettes.forEach(p=>{const fresh=p.sig===sig(p);J.photos.forEach(ph=>{if(!fresh||!p.imgs?.[ph.id])n++})});return n}
function renderColors(){renderGallery();$('#notes').value=J.notes||'';const m=missing();
  $('#genInfo').textContent=!J.photos.length?'Add photos first (Photos step).':!J.palettes.length?'Pick at least one palette above.':m?m+' image'+(m>1?'s':'')+' to make, about '+money(m*COST)+' on your Google account.':'All images are made. Use Redo on any you want to try again.';
  $('#genAll').disabled=!m||!J.photos.length||RUN.size>0;$('#genAll').textContent=RUN.size?'Painting… '+RUN.size+' left':'Generate images';
  const box=$('#pals');if(!J.palettes.length){box.innerHTML='';return}
  box.innerHTML=J.palettes.map((p,pi)=>{const fresh=p.sig===sig(p);return`<section class="pal"><div class="palhead"><span class="optl">Option ${LET[pi]}</span><input data-pn="${pi}" value="${esc(p.name)}" aria-label="Option ${LET[pi]} name"><button class="x" data-rmp="${pi}" aria-label="Remove option ${LET[pi]}">×</button></div>
    <div class="slots">${p.colors.map((c,zi)=>`<button class="slot" data-pi="${pi}" data-zi="${zi}" aria-label="Change ${ZN[zi]} color"><i style="background:${esc(c.hex)}"></i><span><small>${ZN[zi]}</small><b>${esc(c.n)}</b>${esc(c.name)}</span></button>`).join('')}</div>
    <div class="res">${J.photos.map((ph,n)=>{const k=p.key+'|'+ph.id,img=fresh&&p.imgs?.[ph.id];return`<figure>${RUN.has(k)?`<div class="ph"><div><div class="spin"></div>Gemini is painting photo ${n+1}…</div></div>`:img?`<img src="${img.d}" alt="Option ${LET[pi]}, photo ${n+1}" data-k="${esc(k)}">`:`<div class="ph">Photo ${n+1}: not made yet</div>`}<figcaption>${img&&!RUN.has(k)?`<button data-before="${esc(k)}">Hold to see before</button>`:''}<button data-gen="${esc(k)}" ${RUN.has(k)?'disabled':''}>${img?'Redo':'Make this one'}</button></figcaption></figure>`}).join('')||'<p class="mute">Add photos to see this option.</p>'}</div></section>`}).join('')}
function paintPrompt(p){const c=p.colors,f=x=>`${x.n} ${x.name} (hex ${x.hex})`;return`Edit this photo of a commercial property to show it freshly repainted with Sherwin-Williams paint. Repaint only the painted exterior surfaces of the building:
- Main walls / body: ${f(c[0])}
- Trim (fascia, cornices, parapet caps, bands, window and door frames): ${f(c[1])}
- Accents (doors, awnings, columns, railings): ${f(c[2])}
Match these paint colors as closely as possible. Keep everything else exactly as it is: the camera angle and framing, the building's shape and details, windows and glass, signs and logos, roof, landscaping, pavement, vehicles, sky and lighting. Keep the real surface texture and natural shadows so it looks like a real photo taken right after a professional paint job. Do not add any text, watermark, people or objects.${J.notes.trim()?'\nAlso: '+J.notes.trim():''}`}
async function genOne(k){if(RUN.has(k))return;const[key,phId]=k.split('|');const p=J.palettes.find(x=>x.key===key),ph=J.photos.find(x=>x.id===phId);if(!p||!ph)return;
  if(p.sig!==sig(p)){p.imgs={};p.sig=sig(p)}RUN.add(k);if(onTab('colors'))renderColors();
  try{const r=await api('gemini.php','image',{image:ph.d.split(',')[1],prompt:paintPrompt(p),aspect:aspectOf(ph.w,ph.h)});const im=await loadImg('data:'+r.mime+';base64,'+r.image);const out=toJpeg(im,1536,.88);
    const cur=J.palettes.find(x=>x.key===key);if(cur&&cur.sig===sig(cur)){cur.imgs=cur.imgs||{};cur.imgs[phId]=out;markDirty()}}
  catch(e){toast('Option '+(LET[J.palettes.indexOf(p)]||'')+': '+e.message,7000);if(e.status===401)showLock('login')}
  finally{RUN.delete(k);if(onTab('colors'))renderColors()}}
async function genAll(){if(!hasKey){toast('Add your Gemini API key in Settings first.');return showTab('set')}const todo=[];J.palettes.forEach(p=>{if(p.sig!==sig(p)){p.imgs={};p.sig=sig(p)}J.photos.forEach(ph=>{if(!p.imgs?.[ph.id])todo.push(p.key+'|'+ph.id)})});
  todo.forEach(k=>RUN.add('q:'+k));const worker=async()=>{while(todo.length){const k=todo.shift();RUN.delete('q:'+k);await genOne(k)}};renderColors();await Promise.all([worker(),worker()]);[...RUN].filter(k=>k.startsWith('q:')).forEach(k=>RUN.delete(k));if(onTab('colors'))renderColors();if(!missing())toast('All images are ready. Next: Scope and Estimate.')}
let pickAt=null;
function openPick(pi,zi){pickAt=[pi,zi];$('#pq').value='';renderPick();$('#pick').hidden=false;$('#pq').focus()}
function renderPick(){const q=$('#pq').value.trim().toLowerCase();$('#swgrid').innerHTML=SW.filter(c=>!q||(c.n+' '+c.name).toLowerCase().includes(q)).map(c=>`<button class="swb" data-sw="${esc(c.n)}"><i style="background:${c.hex}"></i><span><b>${esc(c.n)}</b><br>${esc(c.name)}</span></button>`).join('')||'<p class="mute">No match. Add it below with its number and name.</p>'}
function setColor(c){const[pi,zi]=pickAt;J.palettes[pi].colors[zi]={n:c.n,name:c.name,hex:c.hex};$('#pick').hidden=true;markDirty();renderColors()}

/* gemini text */
async function askJson(prompt,nImg){const images=J.photos.slice(0,nImg).map(p=>toJpegFrom(p).split(',')[1]);const r=await api('gemini.php','text',{prompt,images});const m=String(r.text).match(/[\[{][\s\S]*[\]}]/);return m?JSON.parse(m[0]):null}
const toJpegFrom=p=>p.d;
async function aiPalettes(b){if(!hasKey){toast('Add your Gemini API key in Settings first.');return showTab('set')}const lbl=b.textContent;b.disabled=true;b.textContent='Gemini is picking palettes…';
  try{const r=await askJson(`You are a commercial exterior color consultant for a painting contractor in Tampa Bay, Florida. ${J.photos.length?'Look at the attached photo(s) of the property and suggest colors that suit its architecture, roof, signage and surroundings.':''} Business: ${J.client.business||'a commercial property'}.
Propose 3 distinct exterior palettes. Each has exactly three Sherwin-Williams colors: body (main walls), trim, accent (doors, awnings, columns). Choose ONLY numbers from this list:
${SW.map(c=>c.n+' '+c.name).join('\n')}
Reply with JSON only: {"palettes":[{"name":"2-3 word name","body":"SW 0000","trim":"SW 0000","accent":"SW 0000"}]}`,2);
    const out=[];(r?.palettes||[]).slice(0,3).forEach(p=>{const cs=[p.body,p.trim,p.accent].map(x=>SW.find(c=>c.n===String(x).trim()));if(cs.every(Boolean))out.push({key:'ai'+Date.now().toString(36)+out.length,name:String(p.name||'Gemini pick').slice(0,40),colors:cs.map(c=>({...c}))})});
    if(!out.length)throw new Error('Gemini did not return usable palettes. Try again.');J.sugg=out;markDirty();renderColors();toast('Gemini added '+out.length+' palettes at the top. Tap the ones you like.')}catch(e){toast(e.message,6000)}b.disabled=false;b.textContent=lbl}
async function aiScope(b){if(!hasKey){toast('Add your Gemini API key in Settings first.');return showTab('set')}const lbl=b.textContent;b.disabled=true;b.textContent='Gemini is writing…';
  try{const r=await askJson(`You write scopes of work for a commercial painting and pressure washing contractor in Tampa Bay, Florida. ${J.photos.length?'Look at the attached photos of the property and note its visible condition (dirt, mildew, peeling, cracks, rust, faded areas).':''} Business: ${J.client.business||'a commercial property'}.
Write 6 to 10 short, specific scope-of-work lines for repainting this property's exterior, in plain contractor language, in the order the work is done. Reply with JSON only: {"items":["..."]}`,3);
    const it=(r?.items||[]).filter(x=>typeof x==='string'&&x.trim()).slice(0,12);if(!it.length)throw new Error('Gemini did not return a scope. Try again.');J.scope.items=it.map(t=>({t:t.trim(),s:'in'})).concat(J.scope.items.filter(x=>x.s==='out'),J.scope.items.filter(x=>x.s!=='out').map(x=>({...x,s:'off'})));markDirty();renderScope();toast('Draft added at the top. Untick anything that does not apply.')}catch(e){toast(e.message,6000)}b.disabled=false;b.textContent=lbl}

/* scope */
const SS=[['in','Included'],['out','Not included'],['off','Skip']];
function renderScope(){$('#scopeList').innerHTML=J.scope.items.map((it,i)=>`<li class="sitem ${it.s}"><div class="seg sm" role="group" aria-label="Item ${i+1}">${SS.map(([v,l])=>`<button data-ss="${i}" data-v="${v}" aria-pressed="${it.s===v}">${l}</button>`).join('')}</div><textarea data-st="${i}" rows="2">${esc(it.t)}</textarea><button class="x" data-sd="${i}" aria-label="Remove item">×</button></li>`).join('');
  $('#exclQuick').innerHTML=EXCL.filter(x=>!J.scope.items.some(i=>i.t===x)).map(x=>`<button data-ex="${esc(x)}">+ ${esc(x)}</button>`).join('');$('#scopeNotes').value=J.scope.notes||''}

/* estimate */
const sq=w=>Math.max(0,num(w.l)*num(w.h)*(num(w.c)||1)-num(w.m));
const wallTotal=()=>Math.round(J.est.walls.reduce((s,w)=>s+sq(w),0));
const lineAmt=l=>l.det?num(l.qty)*num(l.rate):num(l.amt);
function totals(){const E=J.est,sub=E.mode==='total'?num(E.total):E.lines.reduce((s,l)=>s+lineAmt(l),0),disc=num(E.discount),base=Math.max(0,sub-disc),tax=base*num(E.tax)/100,total=base+tax,dep=total*num(E.deposit)/100;return{sub,disc,tax,total,dep,bal:total-dep}}
function lineRow(l,i){return`<div class="erow"><input data-l="${i}" data-f="d" value="${esc(l.d)}" placeholder="What's the work?" aria-label="Item description"><div class="amt">$<input data-l="${i}" data-f="amt" id="la${i}" type="number" inputmode="decimal" value="${l.det?esc(lineAmt(l)||''):esc(l.amt)}" ${l.det?'readonly':''} placeholder="0" aria-label="Price"></div><button class="x" data-ld="${i}" aria-label="Remove item">×</button>
  <button class="link" data-det="${i}">${l.det?'Just type a price instead':'Use qty × rate'}</button>${l.det?`<div class="det"><input data-l="${i}" data-f="qty" type="number" inputmode="decimal" value="${esc(l.qty)}" placeholder="Qty" aria-label="Quantity"><select data-l="${i}" data-f="unit" aria-label="Unit">${UNITS.map(u=>`<option ${u===l.unit?'selected':''}>${u}</option>`).join('')}</select><input data-l="${i}" data-f="rate" type="number" inputmode="decimal" value="${esc(l.rate)}" placeholder="$ rate" aria-label="Rate">${wallTotal()?`<button data-usesq="${i}">Use ${wallTotal().toLocaleString()} sq ft from measurements</button>`:''}</div>`:''}</div>`}
function renderEst(){const E=J.est;document.querySelectorAll('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.mode===E.mode));$('#estLines').hidden=E.mode!=='lines';$('#estTotal').hidden=E.mode!=='total';
  $('#walls').innerHTML=E.walls.map((w,i)=>`<div class="wrow"><input class="ld" data-w="${i}" data-f="n" value="${esc(w.n)}" placeholder="Wall or area, e.g. Front elevation"><input data-w="${i}" data-f="l" type="number" inputmode="decimal" value="${esc(w.l)}" aria-label="Length"><input data-w="${i}" data-f="h" type="number" inputmode="decimal" value="${esc(w.h)}" aria-label="Height"><input data-w="${i}" data-f="c" type="number" inputmode="numeric" value="${esc(w.c)}" aria-label="Count"><input data-w="${i}" data-f="m" type="number" inputmode="decimal" value="${esc(w.m)}" aria-label="Minus square feet"><output id="wo${i}">${sq(w).toLocaleString()}</output><button class="x" data-wd="${i}" aria-label="Remove wall">×</button></div>`).join('');
  $('#wallTot').textContent=wallTotal().toLocaleString()+' sq ft total';
  $('#quick').innerHTML=QUICK.map((q,i)=>`<button data-q="${i}">+ ${esc(q)}</button>`).join('');
  $('#lines').innerHTML=E.lines.length?E.lines.map(lineRow).join(''):'<p class="mute" style="padding:10px 0">No items yet. Tap a button above or “Add item”, then type the price.</p>';
  document.querySelectorAll('[data-e]').forEach(i=>i.value=E[i.dataset.e]??'');updTotals()}
function updTotals(){const t=totals();$('#tSub').textContent=money(t.sub);$('#tTax').textContent=money(t.tax);$('#tTot').textContent=money(t.total);$('#tDep').textContent=money(t.dep);$('#tBal').textContent=money(t.bal);J.est.lines.forEach((l,i)=>{if(l.det){const o=$('#la'+i);if(o)o.value=lineAmt(l)||''}})}
function updWalls(){J.est.walls.forEach((w,i)=>{const o=$('#wo'+i);if(o)o.textContent=sq(w).toLocaleString()});$('#wallTot').textContent=wallTotal().toLocaleString()+' sq ft total';document.querySelectorAll('[data-usesq]').forEach(b=>b.textContent='Use '+wallTotal().toLocaleString()+' sq ft from measurements')}

/* send */
const mailSubject=()=>(J.pkg==='contract'?'Your Service Agreement – Xtreme Paints':'A Fresh Look for Your Property – Complimentary Painting Estimate');
const SIG=`Best regards,
Harold Calzada
Owner | Xtreme Paints LLC
www.xtremepaints.com
Quality Painting. Lasting Results.`;
function mailBody(){const c=J.client,n=J.palettes.length,t=totals();
  if(J.pkg==='contract')return`Hi ${c.contact||'there'},

Thank you for choosing Xtreme Paints${c.business?' for '+c.business:''}! Attached is your service agreement, along with the scope of work and estimate we discussed.

To get on the schedule:

• Review the scope of work and estimate.
• Tick the color option you chose and sign the agreement.
• Send the signed copy back to us${t.dep>0?', along with the deposit of '+money(t.dep):''}.

If you have any questions or would like to make changes before signing, just reply to this email or give us a call.

We look forward to working with you.

${SIG}`;
  return`Hi ${c.contact||'there'},

At Xtreme Paints, we believe that a well-maintained exterior creates a lasting first impression and helps protect the value of your investment.

We took the initiative to prepare a complimentary, no-obligation exterior painting proposal for your property to showcase its potential and give you an idea of what a professional transformation could look like.

Your personalized proposal includes:

• ${n} Custom Color Option${n===1?'':'s'} – Visual renderings of your property's potential new look.
• Detailed Scope of Work – Recommended preparation, repairs, and painting services.
• Complimentary Estimate – A transparent breakdown of your investment.${J.pkg==='full'?`
• Service Agreement – Ready whenever you decide to move forward.`:''}

Whether you're considering improvements now or planning for the future, we hope this proposal provides inspiration and valuable information.

We would love the opportunity to discuss your vision, explore additional color options, or schedule a complimentary on-site consultation at your convenience.

Let's give your property the attention it deserves.

${SIG}`}
const pdfName=()=>('Xtreme Paints '+(J.client.business||'Proposal')).replace(/[^A-Za-z0-9 ._-]/g,'').replace(/\s+/g,' ').trim()+(J.pkg==='contract'?' Service Agreement.pdf':' Proposal.pdf');
function renderSend(){const t=totals(),c=J.client,n=J.photos.length,made=J.palettes.reduce((s,p)=>s+(p.sig===sig(p)?J.photos.filter(ph=>p.imgs?.[ph.id]).length:0),0),need=n*J.palettes.length,si=J.scope.items.filter(i=>i.s==='in').length,so=J.scope.items.filter(i=>i.s==='out').length;
  const items=[[!!c.business,c.business?'Client: '+c.business:'Add the business name (Job step)'],[n>0,n?n+' photo'+(n>1?'s':''):'Add at least one photo'],...(J.pkg==='contract'?[]:[[need>0&&made===need,made+' of '+need+' color images made']]),[si>0,si?si+' items included, '+so+' not included':'Mark scope items as included (Scope step)'],[t.total>0,t.total?'Estimate total '+money(t.total):'Add prices (Estimate step)'],[!!logoInfo,logoInfo?'Logo ready':'No logo yet (Settings). A text logo will be used.']];
  $('#check').innerHTML=items.map(([ok,txt])=>`<div><span class="ok ${ok?'y':''}">${ok?'✓':'!'}</span><span>${esc(txt)}</span></div>`).join('');
  $('#choice').innerHTML='<option value="">Not chosen yet (client ticks a box)</option>'+J.palettes.map((p,i)=>`<option value="${LET[i]}" ${J.choice===LET[i]?'selected':''}>Option ${LET[i]}: ${esc(p.name)}</option>`).join('');
  document.querySelectorAll('[name=pkg]').forEach(r=>r.checked=r.value===(J.pkg||'prop'));
  $('#mailTo').textContent=c.email||'no client email yet';$('#mailSubj').textContent=mailSubject();$('#mailTxt').value=mailBody();
  $('#mailLink').href='mailto:'+encodeURIComponent(c.email||'')+'?subject='+encodeURIComponent(mailSubject())+'&body='+encodeURIComponent(mailBody());
  $('#sharePdf').hidden=!(navigator.canShare&&navigator.canShare({files:[new File(['x'],'t.pdf',{type:'application/pdf'})]}))}
