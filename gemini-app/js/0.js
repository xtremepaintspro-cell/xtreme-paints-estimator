const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money=n=>(+n||0).toLocaleString('en-US',{style:'currency',currency:'USD'});
const num=v=>{const n=parseFloat(v);return isFinite(n)?n:0};
const today=()=>{const d=new Date();return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0')};
const prettyDate=s=>{if(!s)return'';const[y,m,d]=s.split('-').map(Number);return new Date(y,m-1,d).toLocaleDateString('en-US',{month:'long',day:'numeric',year:'numeric'})};
const ls={get:k=>{try{return localStorage.getItem(k)||''}catch(e){return''}},set:(k,v)=>{try{v?localStorage.setItem(k,v):localStorage.removeItem(k)}catch(e){}}};
const SW=`7005|Pure White|EDECE6
7006|Extra White|EEEFEA
7008|Alabaster|EDEAE0
7004|Snowbound|EDEAE5
7757|High Reflective White|F2F3EE
7551|Greek Villa|F0ECE2
7012|Creamy|EFE8DB
6385|Dover White|F0EADC
7014|Eider White|E2DED8
6126|Navajo White|E9DCC6
7029|Agreeable Gray|D1CBC1
7015|Repose Gray|C2BFB8
7036|Accessible Beige|D1C7B8
7043|Worldly Gray|CECAC1
7044|Amazing Gray|BEB5A9
7647|Crushed Ice|D6D3CC
9165|Gossamer Veil|D3CEC4
7641|Colonnade Gray|C6C0B6
7064|Passive|CBCCC9
7071|Gray Screen|C6CAC4
7016|Mindful Gray|BCB7AD
7023|Requisite Gray|B9B2A9
7030|Anew Gray|BFB6AA
7037|Balanced Beige|C0B2A2
6106|Kilim Beige|D7C5AE
7031|Mega Greige|ADA296
7038|Tony Taupe|B1A290
7017|Dorian Gray|ACA79E
7065|Argos|BDBDB7
7066|Gray Matters|A7A8A2
7073|Network Gray|A0A5A7
7018|Dovetail|908A83
7067|Cityscape|7F817E
7019|Gauntlet Gray|78736E
7505|Manor House|665D57
7068|Grizzle Gray|636562
2848|Roycroft Pewter|616564
7075|Web Gray|616669
7674|Peppercorn|585858
7048|Urbane Bronze|54504A
7020|Black Fox|4F4842
9154|Perle Noir|4F4D51
7062|Rock Bottom|484746
7076|Cyberspace|44484D
7069|Iron Ore|434341
6990|Caviar|313031
6258|Tricorn Black|2F2F30
6204|Sea Salt|CDD2CA
6211|Rainwashed|C2CDC5
6218|Tradewind|B2C6C4
6478|Watery|B4CCC9
6178|Clary Sage|ACAD97
9130|Evergreen Fog|95978A
6186|Dried Thyme|7B8070
6187|Rosemary|64695C
6208|Pewter Green|5E6259
2847|Roycroft Bottle Green|324038
6250|Granite Peak|606B75
7604|SmokyBlue|596F7E
7602|Indigo Batik|3E5063
6244|Naval|2F3D4C
9177|Salty Dog|234058
6524|Commodore|25365A
6690|Gambol Gold|E1B047
6904|Gusto Gold|F8AC1D
6634|Copper Harbor|D57E52
6868|Real Red|BF2D32
6871|Positive Red|AD2C34
7588|Show Stopper|7D2C2C
6328|Fireweed|7B3730
2802|Rockwood Red|622F2D
7041|Van Dyke Brown|5C4E41`.split('\n').map(l=>{const[n,name,h]=l.split('|');return{n:'SW '+n,name,hex:'#'+h}});
const sw=n=>({...SW.find(c=>c.n==='SW '+n)});
const ZN=['Body','Trim','Accent'],LET='ABCD';
const PRESETS=[['blackred','Black & red',6258,7006,6871],['neutral','Modern neutral',7015,7005,7048],['classic','Classic warm',7036,7008,7069],['chargold','Charcoal & gold',7069,7006,6904],['crisp','Crisp white',7006,6258,7048],['navygold','Navy & gold',6244,7006,6904],['coastal','Coastal',6204,7005,6244],['greige','Greige & bronze',7029,7006,7048],['industrial','Industrial gray',7067,7005,7674],['redgray','Gray & red',7019,7006,6871],['slate','Slate & copper',7076,7006,6634],['florida','Florida bright',6478,7006,6634],['brick','Cream & brick',7012,7006,2802],['desert','Desert sand',6106,7012,7041],['sage','Sage garden',6178,7008,2847],['mono','All black modern',6258,6990,7006]].map(([key,name,a,b,c])=>({key,name,colors:[sw(a),sw(b),sw(c)]}));
const clone=o=>JSON.parse(JSON.stringify(o));
const DEF_SCOPE=['Pressure wash all exterior surfaces to remove dirt, mildew and chalking','Scrape and sand loose or peeling paint','Caulk gaps and cracks around windows, doors and joints','Patch stucco cracks and damaged areas','Spot prime bare and repaired areas','Paint body / main walls, 2 coats','Paint trim, fascia and soffits','Paint doors, railings and accents','Protect landscaping, walkways, signage and fixtures','Daily clean-up and final walk-through with owner'];
const QUICK=['Pressure washing','Surface prep & repairs','Caulking & sealing','Paint walls / body','Paint trim & fascia','Paint doors & accents','Materials (Sherwin-Williams)','Labor'];
const EXCL=['Roof','Interior surfaces','Wood rot or carpentry repair','Stucco or structural repair','Permits and fees','Signage and lettering','Window and glass cleaning','Landscaping repair or replacement','Lead paint testing or abatement'];
const UNITS=['sq ft','lin ft','each','hr','lump sum'];
const COST=0.067;
const CLAUSES=[
['Scope of work','Contractor will perform the work marked as included on the attached Scope of Work. Work marked as not included, and any work that is not listed, is outside this agreement.{exclusions}'],
['Paint, colors and materials','Contractor will use Sherwin-Williams coatings suited to each surface and apply them according to the manufacturer\'s instructions. Colors will be selected from the options in this proposal. The color images are digital concepts for illustration only. Colors can look different on screens and in print, so Client will confirm the final colors from Sherwin-Williams color samples before work begins.'],
['Price and payment','The contract price is {total}. {depositLine} The balance of {balanceAmt} is due within {balDays} days of completion. Balances not paid by the due date may be charged interest of 1.5% per month, or the highest rate allowed by law if that is lower.'],
['Schedule','Work will be scheduled once this signed agreement{depositWord} is received. Start and completion dates are estimates. Rain, high humidity, temperatures outside the coating manufacturer\'s limits and other conditions beyond Contractor\'s control may delay the work without penalty to either party. Night and weekend work can be arranged to avoid disrupting business hours.'],
['Changes to the work','Any change to the scope, colors or schedule must be agreed in writing, including its price, before the changed work begins. Approved change orders become part of this agreement.'],
['Site access and existing conditions','Client will provide reasonable access to the work areas and to water and electricity, and will notify tenants and move vehicles, signs and personal property as needed. Contractor is not responsible for conditions that existed before the work, such as hidden water damage, wood rot, failing previous coatings, structural cracks or efflorescence. If concealed damage is found, Contractor will stop and notify Client, and any repair will be handled as a written change order.'],
['Protection and clean-up','Contractor will protect landscaping, walkways, windows, fixtures and nearby surfaces with drop cloths and masking, remove its debris, and leave the work areas clean at the end of each day and at completion.'],
['Warranty','Contractor warrants its workmanship for {warranty} from completion against peeling, blistering and flaking caused by improper surface preparation or application. This warranty does not cover damage caused by others, moisture intrusion, structural movement, impact, misuse, normal wear, mildew, or fading and chalking from weather. Paint products carry the manufacturer\'s own warranty.'],
['Insurance and licensing','Contractor is licensed, carries general liability insurance and will provide a certificate of insurance on request. Contractor is responsible for the supervision and safety of its crew.'],
['Cancellation','Client may cancel within 3 business days of signing for a full refund of any deposit. After that, or once materials have been ordered or work has started, Client will pay for materials purchased and work completed up to the date of cancellation.'],
['Disputes','This agreement is governed by the laws of the State of Florida. The parties will first try to resolve any disagreement in good faith. Venue for any legal action is {county}, and the prevailing party is entitled to reasonable attorney\'s fees and costs.'],
['Entire agreement','This agreement, together with the attached Scope of Work, Estimate and color options, is the entire agreement between the parties and replaces any earlier discussions. It may only be changed in writing signed by both parties. This proposal is valid for {valid} days from its date.']].map(([t,x])=>({t,x}));
function newJob(){return{id:'j'+Date.now().toString(36)+Math.random().toString(36).slice(2,6),updated:0,client:{business:'',contact:'',email:'',phone:'',address:''},date:today(),photos:[],palettes:['blackred','neutral','classic'].map(k=>clone(PRESETS.find(p=>p.key===k))),sugg:[],notes:'',choice:'',pkg:'prop',track:{status:'new',log:[]},scope:{items:DEF_SCOPE.map(t=>({t,s:'off'})),notes:''},est:{mode:'lines',lines:[],total:'',totalDesc:'',walls:[{n:'',l:'',h:'',c:'1',m:''}],discount:'',tax:'',deposit:'50'}}}
function fixJob(j){j.scope.items=j.scope.items.map(i=>i.s?i:{t:i.t,s:i.on?'in':'off'});const E=j.est;E.mode=E.mode||'lines';E.lines=(E.lines||[]).map(l=>('amt' in l)?l:{d:l.d,amt:'',det:true,qty:l.qty,unit:l.unit||'sq ft',rate:l.rate});if(!j.pkg)j.pkg='prop';if(!j.track)j.track={status:'new',log:[]};delete j.incContract;return j}

let J=newJob(),dirty=false,PASS=ls.get('xp_pass'),hasKey=false,logoInfo=null,pendingOpen=null;
let CO={name:'Xtreme Paints',phone:'813-279-9168',email:'Xtremepaintspro@gmail.com',web:'www.Xtremepaints.com',tag:'Quality Painting, Lasting Results',lic:'Licensed & insured',logo:'',county:'Hillsborough County, Florida',warranty:'2 years',valid:'30',balDays:'7',clauses:null};
const RUN=new Set();

const toastEl=$('#toast');let tt;
function toast(m,ms){toastEl.textContent=m;toastEl.hidden=false;clearTimeout(tt);tt=setTimeout(()=>toastEl.hidden=true,ms||4200)}
function setStatus(s){$('#status').textContent=s}
function markDirty(){dirty=true;setStatus('Unsaved changes')}
function twoTap(b,label,fn){if(b.dataset.armed){delete b.dataset.armed;b.textContent=b.dataset.old;fn()}else{b.dataset.old=b.textContent;b.dataset.armed=1;b.textContent=label;setTimeout(()=>{if(b.dataset.armed){delete b.dataset.armed;b.textContent=b.dataset.old}},3500)}}
const loadImg=src=>new Promise((res,rej)=>{const i=new Image();i.onload=()=>res(i);i.onerror=rej;i.src=src});
function toJpeg(img,max,q){const s=Math.min(1,max/Math.max(img.naturalWidth,img.naturalHeight));const c=document.createElement('canvas');c.width=Math.round(img.naturalWidth*s);c.height=Math.round(img.naturalHeight*s);const x=c.getContext('2d');x.fillStyle='#fff';x.fillRect(0,0,c.width,c.height);x.drawImage(img,0,0,c.width,c.height);return{d:c.toDataURL('image/jpeg',q||.88),w:c.width,h:c.height}}
const hexRgb=h=>{const n=parseInt(String(h).slice(1),16);return[n>>16&255,n>>8&255,n&255]};
const sig=p=>p.colors.map(c=>c.hex+c.n).join('|')+'|'+J.notes;
const RATIOS=['1:1','2:3','3:2','3:4','4:3','4:5','5:4','9:16','16:9','21:9'];
const aspectOf=(w,h)=>RATIOS.reduce((b,r)=>{const[a,c]=r.split(':').map(Number);return Math.abs(Math.log(w/h)-Math.log(a/c))<Math.abs(Math.log(w/h)-Math.log(b[0]/b[1]))?[a,c]:b},[1,1]).join(':');

