/* PDF */
const loadScript=src=>new Promise((res,rej)=>{const s=document.createElement('script');s.src=src;s.onload=res;s.onerror=rej;document.head.appendChild(s)});
const pt2=s=>String(s??'').replace(/[\u2018\u2019]/g,"'").replace(/[\u201C\u201D]/g,'"').replace(/[\u2013\u2014]/g,'-').replace(/\u2026/g,'...').replace(/[^\x0A\x20-\x7E\xA0-\xFF]/g,'');
async function buildPdf(){
  if(!window.jspdf)await loadScript('https://cdnjs.cloudflare.com/ajax/libs/jspdf/2.5.1/jspdf.umd.min.js');
  const doc=new window.jspdf.jsPDF({unit:'pt',format:'letter'});const W=612,H=792,M=40;
  const RED=[215,25,32],GOLD=[201,162,39],BLK=[14,14,14],GRY=[105,100,94];
  const T=(s,x,y,o)=>doc.text(pt2(s),x,y,o);const font=(st,sz,col)=>{doc.setFont('helvetica',st);doc.setFontSize(sz);doc.setTextColor(...col)};
  const fit=(d,fmt,iw,ih,x,y,w,h)=>{const s=Math.min(w/iw,h/ih),dw=iw*s,dh=ih*s;doc.addImage(d,fmt,x+(w-dw)/2,y+(h-dh)/2,dw,dh)};
  let logo=null;if(logoInfo){const im=await loadImg(logoInfo.d);const c=document.createElement('canvas');const s=Math.min(1,600/im.naturalWidth);c.width=Math.round(im.naturalWidth*s);c.height=Math.round(im.naturalHeight*s);c.getContext('2d').drawImage(im,0,0,c.width,c.height);logo={d:c.toDataURL('image/png'),w:c.width,h:c.height}}
  const mark=(x,y,sz,center)=>{if(logo){fit(logo.d,'PNG',logo.w,logo.h,center?x-sz*2:x,y,sz*4,sz);return}font('bold',sz*.6,RED);const nm=pt2(CO.name||'Xtreme Paints').toUpperCase();const w=doc.getTextWidth(nm);const sx=center?x-w/2:x;T(nm.charAt(0),sx,y+sz*.7);const w1=doc.getTextWidth(nm.charAt(0));doc.setTextColor(...BLK);T(nm.slice(1),sx+w1,y+sz*.7)};
  const head=title=>{doc.addPage();mark(M,22,40,false);font('bold',9,GRY);T(CO.name,W-M,34,{align:'right'});T(J.client.business,W-M,46,{align:'right'});doc.setFillColor(...RED);doc.rect(M,72,W-2*M,2.5,'F');font('bold',24,BLK);T(title,M,108);return 126};
  const grid=(ims,x,y,w,h)=>{const n=ims.length,cols=n<=2?1:2,rows=Math.ceil(n/cols),g=10,cw=(w-(cols-1)*g)/cols,ch=(h-(rows-1)*g)/rows;ims.forEach((m,i)=>fit(m.d,'JPEG',m.w,m.h,x+(i%cols)*(cw+g),y+Math.floor(i/cols)*(ch+g),cw,ch))};
  const groups=a=>{const g=[];for(let i=0;i<a.length;i+=4)g.push(a.slice(i,i+4));return g};
  const c=J.client,t=totals(),imgsOf=p=>p.sig===sig(p)?J.photos.map(ph=>p.imgs?.[ph.id]).filter(Boolean):[];
  mark(W/2,40,90,true);
  doc.setFillColor(...BLK);doc.rect(0,160,W,120,'F');font('bold',30,[255,255,255]);T('Color concepts & estimate',W/2,212,{align:'center'});font('normal',16,GOLD);T('Prepared for '+(c.business||'your property'),W/2,244,{align:'center'});
  doc.setFillColor(...RED);doc.rect(0,280,W,5,'F');
  const hero=J.palettes.map(imgsOf).find(a=>a.length)?.[0]||J.photos[0];if(hero)fit(hero.d,'JPEG',hero.w,hero.h,M,305,W-2*M,300);
  let y=640;font('bold',9,GRY);T('PREPARED FOR',M,y);T('PREPARED BY',W/2+10,y);
  font('normal',11,BLK);[c.contact,c.business,c.address,c.phone,c.email].filter(Boolean).forEach((s,i)=>T(s,M,y+16+i*14));
  [CO.name,CO.phone,CO.email,CO.web,prettyDate(J.date)].filter(Boolean).forEach((s,i)=>T(s,W/2+10,y+16+i*14));
  groups(J.photos).forEach((g,gi)=>{const yy=head(gi?'Your property today (cont.)':'Your property today');grid(g,M,yy,W-2*M,H-yy-70)});
  J.palettes.forEach((p,pi)=>{const ims=imgsOf(p);(ims.length?groups(ims):[[]]).forEach((g,gi)=>{let yy=head('Option '+LET[pi]+': '+p.name+(gi?' (cont.)':''));
    const bw=(W-2*M-24)/3;p.colors.forEach((col,zi)=>{const x=M+zi*(bw+12);doc.setFillColor(...hexRgb(col.hex));doc.setDrawColor(200,195,188);doc.rect(x,yy,bw,56,'FD');font('normal',9,GRY);T(ZN[zi].toUpperCase(),x,yy+72);font('bold',12,BLK);T(col.n,x,yy+87);font('normal',11,BLK);T(col.name,x,yy+101)});
    yy+=118;if(g.length)grid(g,M,yy,W-2*M,H-yy-82);
    font('italic',8,GRY);T('AI color concept. Actual color may vary by screen and printer; final colors are confirmed with Sherwin-Williams color chips.',M,H-58)})});
  y=head('Scope of work');const ensure=need=>{if(y+need>H-70)y=head('Scope of work (cont.)')};
  if(c.address){font('normal',11,GRY);T('Property: '+c.address,M,y);y+=22}
  const on=J.scope.items.filter(i=>i.on&&i.t.trim());
  (on.length?on:[{t:'Scope to be confirmed with owner.'}]).forEach(it=>{const ls=doc.splitTextToSize(pt2(it.t),W-2*M-22);ensure(ls.length*15+8);doc.setDrawColor(...RED);doc.setLineWidth(1.2);doc.rect(M,y-9,10,10);font('normal',11,BLK);doc.text(ls,M+20,y);y+=ls.length*15+8});
  y+=8;ensure(80);font('bold',13,BLK);T('Paint: Sherwin-Williams',M,y);y+=18;font('normal',11,BLK);
  J.palettes.forEach((p,i)=>{const ls=doc.splitTextToSize(pt2('Option '+LET[i]+' ('+p.name+'): '+p.colors.map((x,z)=>ZN[z]+' '+x.n+' '+x.name).join(', ')),W-2*M);ensure(ls.length*15+4);doc.text(ls,M,y);y+=ls.length*15+4});
  if(J.scope.notes.trim()){y+=10;ensure(40);font('bold',13,BLK);T('Notes',M,y);y+=18;font('normal',11,BLK);const ls=doc.splitTextToSize(pt2(J.scope.notes),W-2*M);ensure(ls.length*15);doc.text(ls,M,y);y+=ls.length*15}
  y=head('Estimate');font('normal',10,GRY);T('Estimate no. '+J.id.slice(1,7).toUpperCase()+'   |   '+prettyDate(J.date)+'   |   '+(c.business||''),M,y);y+=20;
  const cols=[M,M+270,M+330,M+400,W-M];const th=()=>{doc.setFillColor(...BLK);doc.rect(M,y,W-2*M,22,'F');font('bold',10,[255,255,255]);T('Description',M+8,y+15);T('Qty',cols[2]-8,y+15,{align:'right'});T('Unit',cols[2]+6,y+15);T('Rate',cols[4]-90,y+15,{align:'right'});T('Amount',W-M-8,y+15,{align:'right'});y+=22};th();
  J.est.lines.forEach((l,i)=>{const ls=doc.splitTextToSize(pt2(l.d||'-'),258),rh=Math.max(22,ls.length*13+9);if(y+rh>H-90){y=head('Estimate (cont.)');th()}if(i%2){doc.setFillColor(246,243,238);doc.rect(M,y,W-2*M,rh,'F')}font('normal',10,BLK);doc.text(ls,M+8,y+15);T(String(num(l.qty).toLocaleString()),cols[2]-8,y+15,{align:'right'});T(l.unit,cols[2]+6,y+15);T(money(l.rate),cols[4]-90,y+15,{align:'right'});T(money(num(l.qty)*num(l.rate)),W-M-8,y+15,{align:'right'});y+=rh});
  if(y>H-260)y=head('Estimate (cont.)');y+=16;const tx=W-M-200;
  const tl=(a,b,bold)=>{font(bold?'bold':'normal',bold?14:11,BLK);T(a,tx,y);T(b,W-M,y,{align:'right'});y+=bold?22:17};
  tl('Subtotal',money(t.sub));if(t.disc)tl('Discount','-'+money(t.disc));if(num(J.est.tax))tl('Sales tax ('+num(J.est.tax)+'%)',money(t.tax));doc.setDrawColor(...BLK);doc.setLineWidth(.8);doc.line(tx,y-10,W-M,y-10);y+=4;tl('Total',money(t.total),true);if(num(J.est.deposit))tl('Deposit due ('+num(J.est.deposit)+'%)',money(t.dep));
  y+=14;font('bold',11,BLK);T('Color option chosen:',M,y);[...LET.slice(0,Math.max(1,J.palettes.length))].forEach((o,i)=>{doc.setDrawColor(...BLK);doc.setLineWidth(1);doc.rect(M+130+i*60,y-10,12,12);font('normal',11,BLK);T('Option '+o,M+147+i*60,y)});y+=24;
  if(J.est.terms.trim()){font('normal',9.5,GRY);const ls=doc.splitTextToSize(pt2(J.est.terms),W-2*M);doc.text(ls,M,y);y+=ls.length*12+18}
  if(y>H-120)y=head('Approval');y=Math.max(y+20,H-130);doc.setDrawColor(...BLK);doc.setLineWidth(.8);doc.line(M,y,M+230,y);doc.line(M+260,y,M+380,y);doc.line(M+410,y,W-M,y);font('normal',9,GRY);T('Client signature',M,y+12);T('Date',M+260,y+12);T(CO.name+' representative',M+410,y+12);
  const n=doc.getNumberOfPages();for(let i=1;i<=n;i++){doc.setPage(i);doc.setDrawColor(...GOLD);doc.setLineWidth(1);doc.line(M,H-40,W-M,H-40);font('normal',8.5,GRY);T([CO.name,CO.phone,CO.email,CO.web].filter(Boolean).join('  |  '),M,H-26);T('Page '+i+' of '+n,W-M,H-26,{align:'right'});if(CO.tag||CO.lic){font('italic',8.5,GRY);T([CO.tag,CO.lic].filter(Boolean).join('  |  '),M,H-14)}}
  return doc.output('blob')}
async function pdfAction(share){const b=share?$('#sharePdf'):$('#dlPdf');b.disabled=true;$('#pdfMsg').textContent='Building PDF…';
  try{const blob=await buildPdf();$('#pdfMsg').textContent='';const name=pdfName();
    if(share){const f=new File([blob],name,{type:'application/pdf'});try{await navigator.share({files:[f],title:name,text:'Color concepts & estimate for '+(J.client.business||'your property')})}catch(e){if(e.name!=='AbortError')throw e}}
    else{const u=URL.createObjectURL(blob);const a=document.createElement('a');a.href=u;a.download=name;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),60000)}}
  catch(e){$('#pdfMsg').textContent='';toast('Could not make the PDF: '+e.message)}b.disabled=false}

/* settings */
function renderSet(){$('#keyState').textContent=hasKey?'✓ A key is saved. Paste a new one below to replace it.':'No key yet. Paste it below and tap Save key.';document.querySelectorAll('[data-co]').forEach(i=>i.value=CO[i.dataset.co]||'');$('#logoPrev').textContent=logoInfo?'Logo ready.':'No logo uploaded yet.'}

/* events */
document.addEventListener('input',e=>{const t=e.target,d=t.dataset,v=t.value;
  if(d.si!=null)J.scope.items[+d.si].on=t.checked;
  else if(d.c)J.client[d.c]=v;
  else if(t.id==='jdate')J.date=v;
  else if(d.pn!=null)J.palettes[+d.pn].name=v;
  else if(d.st!=null)J.scope.items[+d.st].t=v;
  else if(t.id==='scopeNotes')J.scope.notes=v;
  else if(t.id==='notes'){J.notes=v;markDirty();clearTimeout(window._nt);window._nt=setTimeout(()=>{if(onTab('colors')){const a=document.activeElement;renderColors();a&&a.id==='notes'&&a.focus()}},900);return}
  else if(d.w!=null){J.est.walls[+d.w][d.f]=v;updWalls()}
  else if(d.l!=null){J.est.lines[+d.l][d.f]=v;updTotals()}
  else if(d.e){J.est[d.e]=v;updTotals()}
  else if(d.co){CO[d.co]=v;return}
  else if(t.id==='pq'){renderPick();return}
  else return;
  markDirty()});
document.addEventListener('change',async e=>{const t=e.target;
  if(t.id==='photoIn'){await addFiles([...t.files]);t.value=''}
  else if(t.id==='logoIn'&&t.files[0]){try{const u=URL.createObjectURL(t.files[0]);const im=await loadImg(u);URL.revokeObjectURL(u);const s=Math.min(1,800/im.naturalWidth);const c=document.createElement('canvas');c.width=Math.round(im.naturalWidth*s);c.height=Math.round(im.naturalHeight*s);c.getContext('2d').drawImage(im,0,0,c.width,c.height);CO.logo=c.toDataURL('image/png');await loadLogo();renderSet();await api('settings.php','company',{company:CO});toast('Logo saved')}catch(_){toast('Could not save that logo')}t.value=''}});
const beforeOn=(img,k)=>{const[key,phId]=k.split('|');const ph=J.photos.find(x=>x.id===phId);if(ph&&img){img.dataset.after=img.src;img.src=ph.d}},beforeOff=img=>{if(img&&img.dataset.after){img.src=img.dataset.after;delete img.dataset.after}};
document.addEventListener('pointerdown',e=>{const b=e.target.closest('[data-before]');if(!b)return;const img=b.closest('figure').querySelector('img');beforeOn(img,b.dataset.before);const up=()=>{beforeOff(img);removeEventListener('pointerup',up);removeEventListener('pointercancel',up)};addEventListener('pointerup',up);addEventListener('pointercancel',up)});
document.addEventListener('click',async e=>{const b=e.target.closest('button,a');if(!b)return;const d=b.dataset;
  if(d.tab)return showTab(d.tab);
  if(d.open)return openJob(d.open);
  if(d.pk)return togglePal(d.pk);
  if(d.rmp!=null){J.palettes.splice(+d.rmp,1);markDirty();return renderColors()}
  if(d.pi!=null)return openPick(+d.pi,+d.zi);
  if(d.sw)return setColor(SW.find(c=>c.n===d.sw));
  if(d.gen){if(!hasKey){toast('Add your Gemini API key in Settings first.');return showTab('set')}return genOne(d.gen)}
  if(d.before)return;
  if(d.rmph){const id=d.rmph;return twoTap(b,'✓',()=>{J.photos=J.photos.filter(p=>p.id!==id);J.palettes.forEach(p=>{if(p.imgs)delete p.imgs[id]});markDirty();renderPhotos()})}
  if(d.sd!=null){J.scope.items.splice(+d.sd,1);markDirty();return renderScope()}
  if(d.wd!=null){J.est.walls.splice(+d.wd,1);markDirty();return renderEst()}
  if(d.ld!=null){J.est.lines.splice(+d.ld,1);markDirty();return renderEst()}
  if(d.q!=null){const q=QUICK[+d.q];J.est.lines.push({d:q[0],unit:q[1],qty:q[2]?String(wallTotal()||''):'',rate:''});markDirty();renderEst();$('#lines').lastElementChild?.querySelector('[data-f=rate]')?.focus();return}
  switch(b.id){
    case 'save':return save();
    case 'newJob':if(dirty&&!b.dataset.armed)return twoTap(b,'Unsaved changes. Tap again for a new job',()=>{J=newJob();dirty=false;setStatus('New job');renderJob();toast('New job started')});if(!dirty){J=newJob();setStatus('New job');renderJob();toast('New job started')}return;
    case 'delJob':return twoTap(b,'Tap again to delete this job',async()=>{try{if(J.updated)await api('jobs.php','delete',{id:J.id})}catch(_){return toast('Could not delete')}J=newJob();dirty=false;setStatus('New job');renderJob();loadJobs();toast('Job deleted')});
    case 'genAll':return genAll();
    case 'aiPal':return aiPalettes(b);
    case 'aiScope':return aiScope(b);
    case 'addScope':{const v=$('#newScope').value.trim();if(v){J.scope.items.push({t:v,on:true});$('#newScope').value='';markDirty();renderScope()}return}
    case 'addWall':J.est.walls.push({n:'',l:'',h:'',c:'1',m:''});markDirty();return renderEst();
    case 'addLine':J.est.lines.push({d:'',unit:'sq ft',qty:'',rate:''});markDirty();renderEst();$('#lines').lastElementChild?.querySelector('.ld')?.focus();return;
    case 'pickX':$('#pick').hidden=true;return;
    case 'cUse':{const n=$('#cNum').value.trim(),nm=$('#cName').value.trim();if(!n||!nm)return toast('Enter the SW number and color name');return setColor({n:/^sw/i.test(n)?n.toUpperCase().replace(/^SW\s*/,'SW '):'SW '+n,name:nm,hex:$('#cHex').value})}
    case 'copyMail':try{await navigator.clipboard.writeText($('#mailTxt').value);toast('Message copied')}catch(_){$('#mailTxt').select();toast('Select all and copy the text')}return;
    case 'sharePdf':return pdfAction(true);
    case 'dlPdf':return pdfAction(false);
    case 'saveKey':{const k=$('#keyIn').value.trim();if(!k)return toast('Paste your key first');b.disabled=true;try{const r=await api('settings.php','key',{key:k});hasKey=r.hasKey;$('#keyIn').value='';renderSet();toast('Key saved. You can make images now.')}catch(err){toast(err.message)}b.disabled=false;return}
    case 'clearKey':return twoTap(b,'Tap again to remove',async()=>{try{await api('settings.php','key',{key:''});hasKey=false;renderSet();toast('Key removed')}catch(err){toast(err.message)}});
    case 'saveCo':try{await api('settings.php','company',{company:CO});toast('Company details saved')}catch(err){toast(err.message)}return;
    case 'savePass':{const v=$('#newPass').value;if(v.length<4)return toast('Use at least 4 characters');try{await api('settings.php','pass',{pass:v});PASS=v;ls.set('xp_pass',v);$('#newPass').value='';toast('Passcode changed')}catch(err){toast(err.message)}return}
    case 'lockNow':ls.set('xp_pass','');PASS='';return showLock('login');
  }});
document.addEventListener('keydown',e=>{if(e.key==='Escape')$('#pick').hidden=true});
$('#pick').addEventListener('click',e=>{if(e.target.id==='pick')$('#pick').hidden=true});
addEventListener('beforeunload',e=>{if(dirty||RUN.size){e.preventDefault();e.returnValue=''}});
boot();