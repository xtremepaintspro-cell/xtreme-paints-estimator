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
  const PK=J.pkg||'prop',withColors=PK!=='contract',withContract=PK!=='prop';
  mark(W/2,40,90,true);
  doc.setFillColor(...BLK);doc.rect(0,160,W,120,'F');font('bold',30,[255,255,255]);T({prop:'Color concepts & estimate',full:'Proposal & service agreement',contract:'Service agreement'}[PK],W/2,212,{align:'center'});font('normal',16,GOLD);T('Prepared for '+(c.business||'your property'),W/2,244,{align:'center'});
  doc.setFillColor(...RED);doc.rect(0,280,W,5,'F');
  const chosen=J.choice?J.palettes[LET.indexOf(J.choice)]:null,hero=(chosen&&imgsOf(chosen)[0])||J.palettes.map(imgsOf).find(a=>a.length)?.[0]||J.photos[0];if(hero)fit(hero.d,'JPEG',hero.w,hero.h,M,305,W-2*M,300);
  let y=640;font('bold',9,GRY);T('PREPARED FOR',M,y);T('PREPARED BY',W/2+10,y);
  font('normal',11,BLK);[c.contact,c.business,c.address,c.phone,c.email].filter(Boolean).forEach((s,i)=>T(s,M,y+16+i*14));
  [CO.name,CO.phone,CO.email,CO.web,prettyDate(J.date)].filter(Boolean).forEach((s,i)=>T(s,W/2+10,y+16+i*14));
  if(withColors){groups(J.photos).forEach((g,gi)=>{const yy=head(gi?'Your property today (cont.)':'Your property today');grid(g,M,yy,W-2*M,H-yy-70)});
  J.palettes.forEach((p,pi)=>{const ims=imgsOf(p);(ims.length?groups(ims):[[]]).forEach((g,gi)=>{let yy=head('Option '+LET[pi]+': '+p.name+(gi?' (cont.)':''));
    const bw=(W-2*M-24)/3;p.colors.forEach((col,zi)=>{const x=M+zi*(bw+12);doc.setFillColor(...hexRgb(col.hex));doc.setDrawColor(200,195,188);doc.rect(x,yy,bw,56,'FD');font('normal',9,GRY);T(ZN[zi].toUpperCase(),x,yy+72);font('bold',12,BLK);T(col.n,x,yy+87);font('normal',11,BLK);T(col.name,x,yy+101)});
    yy+=118;if(g.length)grid(g,M,yy,W-2*M,H-yy-82);
    font('italic',8,GRY);T('AI color concept. Actual color may vary by screen and printer; final colors are confirmed with Sherwin-Williams color chips.',M,H-58)})})}
  const wrap=(x,w,sz=10.5)=>{doc.setFont('helvetica','normal');doc.setFontSize(sz);return doc.splitTextToSize(pt2(x),w)},W2=W-2*M;
  const need=(h,title)=>{if(y+h>H-54)y=head(title+' (cont.)')};
  const inc=J.scope.items.filter(i=>i.s==='in'&&i.t.trim()),exc=J.scope.items.filter(i=>i.s==='out'&&i.t.trim());
  /* scope of work page */
  const COL=64,TX=M+COL+14,LINE=[208,203,196];
  const thead=(title,keep)=>{need(keep||58,'Scope of work');doc.setFillColor(243,241,237);doc.setDrawColor(...LINE);doc.setLineWidth(.6);doc.rect(M,y,W2,22,'FD');font('bold',10,BLK);T(title,M+12,y+15);y+=22};
  const rowH=ls=>Math.max(21,ls.length*12+9);
  const trow=(ls,sz,col,left)=>{const rh=rowH(ls);need(rh,'Scope of work');doc.setDrawColor(...LINE);doc.setLineWidth(.6);doc.rect(M,y,W2,rh);doc.line(M+COL,y,M+COL,y+rh);left&&left(M+COL/2,y+rh/2);font('normal',sz,col);doc.setLineHeightFactor(1.2);doc.text(ls,TX,y+(rh-ls.length*12)/2+9.5);y+=rh};
  const tick=(cx,cy)=>{doc.setDrawColor(...BLK);doc.setLineWidth(.9);doc.rect(cx-6,cy-6,12,12);doc.setLineWidth(1.4);doc.line(cx-3.5,cy,cx-0.5,cy+3.5);doc.line(cx-0.5,cy+3.5,cx+4,cy-3.5)};
  const cross=(cx,cy)=>{doc.setDrawColor(...BLK);doc.setLineWidth(.9);doc.rect(cx-6,cy-6,12,12);doc.setLineWidth(1.4);doc.line(cx-3,cy-3,cx+3,cy+3);doc.line(cx+3,cy-3,cx-3,cy+3)};
  y=head('Scope of work');
  {const cw=W2/3,info=[['PREPARED FOR',c.business||'-'],['PROPERTY',c.address||'-'],['DATE',prettyDate(J.date)]],vals=info.map(([,v])=>wrap(v,cw-24,10)),bh=Math.max(...vals.map(v=>v.length))*12+26;
   doc.setDrawColor(...LINE);doc.setLineWidth(.6);doc.rect(M,y,W2,bh);info.forEach(([l],i)=>{const x=M+i*cw;if(i)doc.line(x,y,x,y+bh);font('bold',8,GRY);T(l,x+12,y+14);font('normal',10,BLK);doc.setLineHeightFactor(1.2);doc.text(vals[i],x+12,y+26)});y+=bh+12}
  thead('Included in this proposal');(inc.length?inc:[{t:'To be confirmed with the owner.'}]).forEach(it=>trow(wrap(it.t,W2-COL-28,10),10,inc.length?BLK:GRY,inc.length?tick:null));y+=10;
  thead('Not included');(exc.length?exc:[{t:'No exclusions listed.'}]).forEach(it=>trow(wrap(it.t,W2-COL-28,10),10,exc.length?BLK:GRY,exc.length?cross:null));y+=6;
  need(22,'Scope of work');font('italic',9,GRY);T('Any work not listed as included is not part of this proposal. Additional work is handled as a written change order.',M,y+8);y+=20;
  const palTxt=J.palettes.map((p,i)=>wrap('Option '+LET[i]+', '+p.name+':  '+p.colors.map((x,z)=>ZN[z]+' '+x.n+' '+x.name).join('  |  '),W2-COL-28,9.5));
  thead('Paint and colors (Sherwin-Williams)',22+palTxt.reduce((a,l)=>a+rowH(l),0));
  J.palettes.forEach((p,i)=>trow(palTxt[i],9.5,BLK,(cx,cy)=>p.colors.forEach((col,z)=>{doc.setFillColor(...hexRgb(col.hex));doc.setDrawColor(160,155,148);doc.setLineWidth(.5);doc.rect(cx-25+z*18,cy-7,14,14,'FD')})));y+=10;
  if(J.scope.notes.trim()){const ls=wrap(J.scope.notes,W2-24,10),rh=ls.length*12+12;thead('Notes',22+rh);doc.setDrawColor(...LINE);doc.setLineWidth(.6);doc.rect(M,y,W2,rh);font('normal',10,BLK);doc.setLineHeightFactor(1.2);doc.text(ls,M+12,y+15);y+=rh+14}
  /* estimate page */
  y=head('Estimate');if(PK!=='contract'){doc.setDrawColor(...RED);doc.setLineWidth(1.4);doc.rect(W-M-128,86,128,28);font('bold',13,RED);T('FREE ESTIMATE',W-M-64,105,{align:'center'})}
  font('normal',10,GRY);T('Estimate no. '+J.id.slice(1,7).toUpperCase()+'   |   '+prettyDate(J.date),M,y);y+=14;T('Prepared for: '+[c.business,c.address].filter(Boolean).join(', '),M,y);y+=20;
  const th=()=>{doc.setFillColor(...BLK);doc.rect(M,y,W2,24,'F');font('bold',10.5,[255,255,255]);T('Description',M+10,y+16);T('Amount',W-M-10,y+16,{align:'right'});y+=24};th();
  const rows=J.est.mode==='total'?[{d:J.est.totalDesc||'Complete project per the attached Scope of Work',a:num(J.est.total)}]:J.est.lines.map(l=>({d:l.d||'Item',a:lineAmt(l),sub:l.det?(num(l.qty).toLocaleString()+' '+l.unit+' x '+money(l.rate)):''}));
  rows.forEach((r,i)=>{const ls=wrap(r.d,W2-150),rh=Math.max(26,ls.length*13+(r.sub?13:0)+13);if(y+rh>H-90){y=head('Estimate (cont.)');th()}doc.setDrawColor(215,210,203);doc.setLineWidth(.6);doc.rect(M,y,W2,rh);font('normal',10.5,BLK);doc.text(ls,M+10,y+17);if(r.sub){font('normal',9,GRY);T(r.sub,M+10,y+17+ls.length*13)}font('bold',10.5,BLK);T(money(r.a),W-M-10,y+17,{align:'right'});y+=rh});
  if(y>H-250)y=head('Estimate (cont.)');y+=18;const tx=W-M-230;
  const tl=(a,b,bold)=>{font(bold?'bold':'normal',bold?15:10.5,BLK);T(a,tx,y);T(b,W-M,y,{align:'right'});y+=bold?24:17};
  tl('Subtotal',money(t.sub));if(t.disc)tl('Discount','-'+money(t.disc));if(num(J.est.tax))tl('Sales tax ('+num(J.est.tax)+'%)',money(t.tax));doc.setDrawColor(...BLK);doc.setLineWidth(.8);doc.line(tx,y-10,W-M,y-10);y+=6;tl('Total',money(t.total),true);
  if(t.dep>0){tl('Deposit due at signing ('+num(J.est.deposit)+'%)',money(t.dep));tl('Balance due at completion',money(t.bal))}
  y+=14;const note=wrap(PK==='contract'?'Prices are based on the attached Scope of Work and are valid for '+(CO.valid||30)+' days from the date above.':'This is a free, no-obligation estimate, valid for '+(CO.valid||30)+' days from the date above. Prices are based on the Scope of Work in this proposal.',W2-24,10);doc.setDrawColor(208,203,196);doc.setLineWidth(.6);doc.rect(M,y,W2,note.length*13+16);font('normal',10,BLK);doc.text(note,M+12,y+16);y+=note.length*13+24;
  /* agreement */
  if(withContract){
    const V={company:CO.name,client:c.business||'Client',address:c.address||'the property',total:money(t.total),depositAmt:money(t.dep),depositPct:num(J.est.deposit)+'%',balanceAmt:money(t.bal),balDays:CO.balDays||'7',warranty:CO.warranty||'2 years',county:CO.county||'Hillsborough County, Florida',valid:CO.valid||'30',
      exclusions:exc.length?' Specifically not included: '+exc.map(i=>i.t.trim().replace(/\.$/,'')).join('; ')+'.':'',depositLine:t.dep>0?'A deposit of '+money(t.dep)+' ('+num(J.est.deposit)+'%) is due when this agreement is signed and reserves Client\'s place on the schedule.':'No deposit is required.',depositWord:t.dep>0?' and deposit':''};
    const fill=x=>String(x||'').replace(/\{(\w+)\}/g,(m,k)=>k in V?V[k]:m);
    y=head('Agreement');const intro=wrap('This agreement is made on '+prettyDate(J.date)+' between '+CO.name+' ("Contractor") and '+(c.business||'the client')+(c.contact?', represented by '+c.contact:'')+' ("Client"), for work at '+(c.address||'the property named in this proposal')+'.',W2);font('normal',10.5,BLK);doc.text(intro,M,y);y+=intro.length*14+12;
    (CO.clauses||CLAUSES).filter(k=>k.t||k.x).forEach((k,i)=>{const ls=wrap(fill(k.x),W2,10);need(ls.length*13.5+30,'Agreement');font('bold',11,BLK);T((i+1)+'. '+k.t,M,y);y+=15;font('normal',10,BLK);doc.text(ls,M,y);y+=ls.length*13.5+11});
    need(46,'Agreement');y+=4;font('bold',11,BLK);T('Color option chosen:',M,y);LET.slice(0,Math.max(1,J.palettes.length)).split('').forEach((o,i)=>{const x=M+140+i*80;doc.setDrawColor(...BLK);doc.setLineWidth(1);doc.rect(x,y-10,12,12);if(J.choice===o){doc.setLineWidth(1.4);doc.line(x+2.5,y-4,x+5.5,y-0.5);doc.line(x+5.5,y-0.5,x+10,y-7.5)}font('normal',11,BLK);T('Option '+o,x+18,y)});y+=30;
    need(200,'Agreement');font('bold',13,BLK);T('Acceptance',M,y);y+=16;const acc=wrap('By signing below, both parties agree to this agreement, the Scope of Work and the Estimate in this proposal.',W2,10);font('normal',10,BLK);doc.text(acc,M,y);y+=acc.length*13+12;
    const bw=(W2-16)/2,bh=164;[[c.business||'Client','CLIENT'],[CO.name,'CONTRACTOR']].forEach(([nm,lab],i)=>{const x=M+i*(bw+16);doc.setDrawColor(208,203,196);doc.setLineWidth(.6);doc.rect(x,y,bw,bh);font('bold',9,GRY);T(lab,x+12,y+18);font('bold',11,BLK);T(nm,x+12,y+34);
      doc.setDrawColor(...BLK);doc.setLineWidth(.7);[['Name and title',66],['Signature',106],['Date',140]].forEach(([l,ly])=>{doc.line(x+12,y+ly,x+bw-12,y+ly);font('normal',8.5,GRY);T(l,x+12,y+ly+10)})});y+=bh+10}
  const n=doc.getNumberOfPages();for(let i=1;i<=n;i++){doc.setPage(i);doc.setDrawColor(...GOLD);doc.setLineWidth(1);doc.line(M,H-40,W-M,H-40);font('normal',8.5,GRY);T([CO.name,CO.phone,CO.email,CO.web].filter(Boolean).join('   |   '),W/2,H-27,{align:'center'});if(CO.tag||CO.lic){font('italic',8.5,GRY);T([CO.tag,CO.lic].filter(Boolean).join('   |   '),W/2,H-15,{align:'center'})}font('normal',8.5,GRY);T(i+' / '+n,W-M,H-15,{align:'right'})}
  return doc.output('blob')}
async function pdfAction(kind){const b=$({share:'#sharePdf',print:'#printPdf',dl:'#dlPdf'}[kind]);let win=null;if(kind==='print'&&matchMedia('(pointer:coarse)').matches){win=window.open('','_blank');if(win)win.document.write('<p style="font:18px sans-serif;padding:20px">Building your PDF…</p>')}
  b.disabled=true;$('#pdfMsg').textContent='Building PDF…';
  try{const blob=await buildPdf();$('#pdfMsg').textContent='';const name=pdfName();
    if(kind==='share'){const f=new File([blob],name,{type:'application/pdf'});let ok=true;try{await navigator.share({files:[f],title:mailSubject(),text:$('#mailTxt').value||mailBody()})}catch(e){ok=false;if(e.name!=='AbortError')throw e}if(ok&&J.updated){addLog('sent',J.pkg==='contract'?'Service agreement shared':'Proposal shared');save()}}
    else if(kind==='print'){const u=URL.createObjectURL(blob);if(win){win.location.href=u}else{const f=document.createElement('iframe');f.style.cssText='position:fixed;right:0;bottom:0;width:1px;height:1px;border:0;opacity:0';f.src=u;document.body.appendChild(f);f.onload=()=>{try{f.contentWindow.focus();f.contentWindow.print()}catch(e){window.open(u,'_blank')}};setTimeout(()=>{f.remove();URL.revokeObjectURL(u)},300000)}}
    else{const u=URL.createObjectURL(blob);const a=document.createElement('a');a.href=u;a.download=name;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),60000)}}
  catch(e){if(win)win.close();$('#pdfMsg').textContent='';toast('Could not make the PDF: '+e.message)}b.disabled=false}

/* settings */
const clauses=()=>CO.clauses||(CO.clauses=clone(CLAUSES));
function renderClauses(){$('#clauses').innerHTML=clauses().map((k,i)=>`<div class="cl"><div class="row"><input data-cl="${i}" data-f="t" value="${esc(k.t)}" aria-label="Clause title"><button class="x" data-cld="${i}" aria-label="Remove clause">×</button></div><textarea data-cl="${i}" data-f="x" rows="5">${esc(k.x)}</textarea></div>`).join('')}
function renderSet(){renderClauses();$('#keyState').textContent=hasKey?'✓ A key is saved. Paste a new one below to replace it.':'No key yet. Paste it below and tap Save key.';document.querySelectorAll('[data-co]').forEach(i=>i.value=CO[i.dataset.co]||'');$('#logoPrev').textContent=logoInfo?'Logo ready.':'No logo uploaded yet.'}

/* events */
document.addEventListener('input',e=>{const t=e.target,d=t.dataset,v=t.value;
  if(d.cl!=null){clauses()[+d.cl][d.f]=v;return}
  if(t.id==='choice'){J.choice=v;markDirty();return}
  if(t.name==='pkg'){J.pkg=v;markDirty();return renderSend()}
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
  else if(t.id==='jobQ'){renderJobList();return}
  else if(t.id==='logNote')return;
  else return;
  markDirty()});
document.addEventListener('change',async e=>{const t=e.target;
  if(t.dataset.jst){if(t.dataset.jst===J.id&&dirty){J.track.status=t.value;markDirty();renderTrack();renderJobList();return toast('Status changed. Tap Save to keep it.')}return setJobStatus(t.dataset.jst,t.value)}
  if(t.id==='photoIn'){await addFiles([...t.files]);t.value=''}
  else if(t.id==='logoIn'&&t.files[0]){try{const u=URL.createObjectURL(t.files[0]);const im=await loadImg(u);URL.revokeObjectURL(u);const s=Math.min(1,800/im.naturalWidth);const c=document.createElement('canvas');c.width=Math.round(im.naturalWidth*s);c.height=Math.round(im.naturalHeight*s);c.getContext('2d').drawImage(im,0,0,c.width,c.height);CO.logo=c.toDataURL('image/png');await loadLogo();renderSet();await api('settings.php','company',{company:CO});toast('Logo saved')}catch(_){toast('Could not save that logo')}t.value=''}});
const beforeOn=(img,k)=>{const[key,phId]=k.split('|');const ph=J.photos.find(x=>x.id===phId);if(ph&&img){img.dataset.after=img.src;img.src=ph.d}},beforeOff=img=>{if(img&&img.dataset.after){img.src=img.dataset.after;delete img.dataset.after}};
document.addEventListener('pointerdown',e=>{const b=e.target.closest('[data-before]');if(!b)return;const img=b.closest('figure').querySelector('img');beforeOn(img,b.dataset.before);const up=()=>{beforeOff(img);removeEventListener('pointerup',up);removeEventListener('pointercancel',up)};addEventListener('pointerup',up);addEventListener('pointercancel',up)});
document.addEventListener('click',async e=>{const b=e.target.closest('button,a');if(!b)return;const d=b.dataset;
  if(d.tab)return showTab(d.tab);
  if(d.open)return openJob(d.open);
  if(d.jf){jobFilter=d.jf;return renderJobList()}
  if(d.trk){const t=J.track;if(d.trk==='sent'&&!t.sentAt)addLog('sent');else if(d.trk==='talked'&&!t.spokeAt)addLog('talked');t.status=d.trk;markDirty();renderTrack();return}
  if(d.lgd!=null){J.track.log.splice(+d.lgd,1);markDirty();return renderTrack()}
  if(d.pk)return togglePal(d.pk);
  if(d.rmp!=null){J.palettes.splice(+d.rmp,1);markDirty();return renderColors()}
  if(d.pi!=null)return openPick(+d.pi,+d.zi);
  if(d.sw)return setColor(SW.find(c=>c.n===d.sw));
  if(d.gen){if(!hasKey){toast('Add your Gemini API key in Settings first.');return showTab('set')}return genOne(d.gen)}
  if(d.before)return;
  if(d.rmph){const id=d.rmph;return twoTap(b,'✓',()=>{J.photos=J.photos.filter(p=>p.id!==id);J.palettes.forEach(p=>{if(p.imgs)delete p.imgs[id]});markDirty();renderPhotos()})}
  if(d.ss!=null){J.scope.items[+d.ss].s=d.v;markDirty();return renderScope()}
  if(d.ex){J.scope.items.push({t:d.ex,s:'out'});markDirty();return renderScope()}
  if(d.mode){J.est.mode=d.mode;markDirty();return renderEst()}
  if(d.det!=null){const l=J.est.lines[+d.det];if(l.det){l.amt=String(lineAmt(l)||l.amt||'')}l.det=!l.det;markDirty();renderEst();return}
  if(d.usesq!=null){const l=J.est.lines[+d.usesq];l.qty=String(wallTotal());l.unit='sq ft';markDirty();renderEst();return}
  if(d.cld!=null){clauses().splice(+d.cld,1);return renderClauses()}
  if(d.sd!=null){J.scope.items.splice(+d.sd,1);markDirty();return renderScope()}
  if(d.wd!=null){J.est.walls.splice(+d.wd,1);markDirty();return renderEst()}
  if(d.ld!=null){J.est.lines.splice(+d.ld,1);markDirty();return renderEst()}
  if(d.q!=null){J.est.lines.push({d:QUICK[+d.q],amt:'',det:false,qty:'',unit:'sq ft',rate:''});markDirty();renderEst();document.getElementById('la'+(J.est.lines.length-1))?.focus();return}
  switch(b.id){
    case 'save':return save();
    case 'newJob':if(dirty&&!b.dataset.armed)return twoTap(b,'Unsaved changes. Tap again for a new job',()=>{J=newJob();dirty=false;setStatus('New job');renderJob();toast('New job started')});if(!dirty){J=newJob();setStatus('New job');renderJob();toast('New job started')}return;
    case 'delJob':return twoTap(b,'Tap again to delete this job',async()=>{try{if(J.updated)await api('jobs.php','delete',{id:J.id})}catch(_){return toast('Could not delete')}J=newJob();dirty=false;setStatus('New job');renderJob();loadJobs();toast('Job deleted')});
    case 'markSent':addLog('sent');return toast('Marked as sent today. Tap Save to keep it.');
    case 'logTalk':{const v=$('#logNote').value.trim();addLog('talked',v);$('#logNote').value='';return toast('Conversation logged. Tap Save to keep it.')}
    case 'genAll':return genAll();
    case 'aiPal':return aiPalettes(b);
    case 'aiScope':return aiScope(b);
    case 'addScope':case 'addExcl':{const v=$('#newScope').value.trim();if(v){J.scope.items.push({t:v,s:b.id==='addExcl'?'out':'in'});$('#newScope').value='';markDirty();renderScope()}return}
    case 'addWall':J.est.walls.push({n:'',l:'',h:'',c:'1',m:''});markDirty();return renderEst();
    case 'addLine':J.est.lines.push({d:'',amt:'',det:false,qty:'',unit:'sq ft',rate:''});markDirty();renderEst();$('#lines').lastElementChild?.querySelector('input')?.focus();return;
    case 'pickX':$('#pick').hidden=true;return;
    case 'cUse':{const n=$('#cNum').value.trim(),nm=$('#cName').value.trim();if(!n||!nm)return toast('Enter the SW number and color name');return setColor({n:/^sw/i.test(n)?n.toUpperCase().replace(/^SW\s*/,'SW '):'SW '+n,name:nm,hex:$('#cHex').value})}
    case 'copyMail':try{await navigator.clipboard.writeText($('#mailTxt').value);toast('Message copied')}catch(_){$('#mailTxt').select();toast('Select all and copy the text')}return;
    case 'copySubj':try{await navigator.clipboard.writeText(mailSubject());toast('Subject copied')}catch(_){toast('Could not copy')}return;
    case 'sharePdf':return pdfAction('share');
    case 'printPdf':return pdfAction('print');
    case 'dlPdf':return pdfAction('dl');
    case 'addClause':clauses().push({t:'New clause',x:''});renderClauses();return;
    case 'resetCl':return twoTap(b,'Tap again to reset',()=>{CO.clauses=clone(CLAUSES);renderClauses();toast('Standard wording restored. Tap Save contract terms to keep it.')});
    case 'saveKey':{const k=$('#keyIn').value.trim();if(!k)return toast('Paste your key first');b.disabled=true;try{const r=await api('settings.php','key',{key:k});hasKey=r.hasKey;$('#keyIn').value='';renderSet();toast('Key saved. You can make images now.')}catch(err){toast(err.message)}b.disabled=false;return}
    case 'clearKey':return twoTap(b,'Tap again to remove',async()=>{try{await api('settings.php','key',{key:''});hasKey=false;renderSet();toast('Key removed')}catch(err){toast(err.message)}});
    case 'saveCo':case 'saveCo2':try{await api('settings.php','company',{company:CO});toast('Company details saved')}catch(err){toast(err.message)}return;
    case 'savePass':{const v=$('#newPass').value;if(v.length<4)return toast('Use at least 4 characters');try{await api('settings.php','pass',{pass:v});PASS=v;ls.set('xp_pass',v);$('#newPass').value='';toast('Passcode changed')}catch(err){toast(err.message)}return}
    case 'lockNow':ls.set('xp_pass','');PASS='';return showLock('login');
  }});
document.addEventListener('keydown',e=>{if(e.key==='Escape')$('#pick').hidden=true});
$('#pick').addEventListener('click',e=>{if(e.target.id==='pick')$('#pick').hidden=true});
addEventListener('beforeunload',e=>{if(dirty||RUN.size){e.preventDefault();e.returnValue=''}});
boot();