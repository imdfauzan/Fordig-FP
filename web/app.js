'use strict';

const $ = selector => document.querySelector(selector);
const $$ = selector => [...document.querySelectorAll(selector)];
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const icons = {
  gear:'M10 3h4l.6 2.2 2 .9 2-1.1 2.5 3.6-1.7 1.7v3.4l1.7 1.7-2.5 3.6-2-1.1-2 .9L14 21h-4l-.6-2.2-2-.9-2 1.1-2.5-3.6 1.7-1.7v-3.4L2.9 8.6 5.4 5l2 1.1 2-.9z M15.4 12a3.4 3.4 0 1 1-6.8 0 3.4 3.4 0 1 1 6.8 0',
  disk:'M5 4h14l3 11v5H2v-5z M2 14h20M6 17h.1M10 17h.1',
  lock:'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3',
  upload:'M3 15v5h18v-5M12 15V3m-5 5 5-5 5 5',
  fileup:'M14 3H5v18h14V8l-5-5v5h5 M12 18v-7m-3 3 3-3 3 3',
  server:'M3 4h18v6H3zM3 14h18v6H3zM6 7h.1M6 17h.1M10 7h1M10 17h1',
  sliders:'M4 7h5m4 0h7M4 17h9m4 0h3M13 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  chevron:'M6 9l6 6 6-6', x:'M5 5l14 14M19 5 5 19', plus:'M5 12h14M12 5v14',
  arrow:'M3 12h17m-7-7 7 7-7 7', down:'M12 3v17m-6-6 6 6 6-6',
  scan:'M3 8V4h5m8 0h5v4M3 16v4h5m8 0h5v-4M2 12h20M8 9h8M8 15h8',
  focus:'M12 2v4M12 18v4M2 12h4m12 0h4M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0M12 12h.1',
  replay:'M4 10a8 8 0 1 1 1 7M4 4v6h6', folder:'M2 5h8l2 3h10v12H2zM2 11h20',
  clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 6v6l4 2',
  shield:'M12 2 4 5v6c0 5 4 9 8 11 4-2 8-6 8-11V5zM8 12l3 3 5-6'
};
for (const i of $$('i[data-icon]')) {
  i.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[i.dataset.icon] || ''}"/></svg>`;
}

// The drive is drawn in its own plane. The sector overlay stays fixed as the spindle turns.
const drive = $('#drive');
const repeat = (n, render) => Array.from({length:n}, (_, i) => render(i)).join('');
const polar = (r,a) => [158 + r*Math.cos(a), 159 + r*Math.sin(a)].map(x=>x.toFixed(3)).join(' ');
function drawDrive() {
  const bolts = [[15,16],[218,14],[424,16],[16,159],[15,302],[219,304],[425,302],[425,153]];
  const screws = bolts.map(([x,y])=>`<use href="#bolt" transform="translate(${x} ${y})"/>`).join('');
  const gradient = (name,colors,angle=0) => `<linearGradient id="${name}" gradientTransform="rotate(${angle} .5 .5)">${colors.split(' ').map((c,i,a)=>`<stop offset="${i/(a.length-1)}" stop-color="#${c}"/>`).join('')}</linearGradient>`;
  // Fine radial reflections on the machined platter.
  const shine = repeat(600, i=>{
    const t = i*Math.PI/300;
    const shine = Math.pow(Math.cos(t+.35),12)*.43 + Math.pow(Math.cos(t-1.08),6)*.82;
    const v = Math.round(34 + 16*Math.cos(t*2) + shine*214 + Math.sin(t*14)*6);
    return `<path d="M158 159L${polar(137,t)} ${polar(137,t+.014)}Z" fill="rgb(${v} ${v+5} ${v+12})"/>`;
  });
  drive.innerHTML = `<defs>
    ${gradient('steel','454b54 e8ebef 747d87 252930 a8b1bb f5f6f6 646d76 181a21 9097a4',26)}
    ${gradient('edge','16191f 858c93 282a2f 101217 414751 979fa8 32363c 191b1f',-24)}
    ${gradient('black','0a0c0e 31353a 141517 090a0c 25292f',30)}
    ${gradient('alloy','626c78 c1c6cc e0e4e9 959ea8 747f8a 434c59 a9b0bc',65)}
    ${gradient('copper','754424 e79b47 fbc172 a96023 e5953b 6e3613',60)}
    <linearGradient id="glass" x2=".5" y2="1"><stop stop-color="#abbdd4" stop-opacity=".23"/><stop offset=".49" stop-color="#ddebff" stop-opacity=".035"/><stop offset=".492" stop-color="#101519" stop-opacity=".07"/><stop offset="1" stop-color="#060910" stop-opacity=".25"/></linearGradient>
    <g id="bolt">
      <circle r="9.5" fill="#050609" stroke="#838891"/><circle r="7" fill="url(#steel)"/>
      <path fill="#171a1f" d="M-4 0l2-3.5h4L4 0 2 3.5h-4z"/>
    </g>
    <rect id="case" width="440" height="318" rx="17"/>
    <path id="cavity" d="M9 54Q9 32 33 32H50L75 11H191L217 25H311L334 11H398Q428 12 428 49V129L410 151V175L428 194V272Q428 300 395 300H284L255 282H234L204 306H65L40 284Q9 284 9 252V189L27 168V147L9 127Z"/>
  </defs>
  <g class="scale" fill="none" stroke="#545c65" opacity=".6">
    <circle cx="330" cy="232" r="222" stroke-dasharray="2 6"/>
    <circle cx="330" cy="232" r="209" stroke-width=".6"/>
    ${repeat(144,i=>`<path d="M330 12v${i%6?4:11}" transform="rotate(${2.5*i} 330 232)"/>`)}
    <path d="M12 232H662M330 1V469" stroke-dasharray="8 6" stroke-width=".6"/>
  </g>
  <g transform="translate(22 206)">
    <g transform="translate(0 38) matrix(.91 -.45 .735 .67 0 0)">
      <use href="#case" fill="#080a0d" stroke="#282d33" stroke-width="2"/>
    </g>
    ${repeat(5,i=>`<g transform="translate(0 ${34-i*7}) matrix(.91 -.45 .735 .67 0 0)"><use href="#case" fill="url(#black)" stroke="${i===4?'#697580':'#0a0b0f'}" stroke-width="${i===4?2:4}"/></g>`)}
    <g transform="matrix(.91 -.45 .735 .67 0 0)">
      <use href="#case" fill="url(#edge)" stroke="#a9b2be" stroke-width="1.6"/>
      <use href="#cavity" fill="url(#black)" stroke="#0c1014" stroke-width="4"/>
      <use href="#cavity" transform="translate(0 5)" fill="none" stroke="#737980" stroke-width=".8"/>
      <path d="M277 30h119l21 22v56l-20 24-69-17zM266 258l44-17 106 1v33l-17 15h-98z" fill="#111316" stroke="#464c52" stroke-width="3"/>
      <path d="M292 54h93q20 0 14 24l-16 64m-96-78h86q17 0 14 15l-17 60" stroke="url(#copper)" stroke-width="7" fill="none"/>
      ${repeat(14,i=>`<path d="M${302+i*4} 34v13" stroke="url(#copper)" stroke-width="2.8"/>`)}
      <circle cx="158" cy="159" r="144" fill="#05070b" stroke="url(#steel)" stroke-width="3"/>
      <circle cx="158" cy="159" r="139" fill="#8a95a0" stroke="#222630" stroke-width="2"/>
      ${shine}
      <g id="platter">
        ${repeat(105,i=>`<circle cx="158" cy="159" r="${31+i}" fill="none" stroke="${i%2?'#0a0c10':'#fff'}" opacity="${i%9?.14:.38}" stroke-width="${i%5?.38:.8}"/>`)}
        <circle cx="158" cy="159" r="136" fill="none" stroke="url(#steel)" stroke-width="2"/>
        <circle cx="158" cy="159" r="41" fill="#11151a" stroke="url(#alloy)" stroke-width="2"/>
        <circle cx="158" cy="159" r="36" fill="url(#steel)" stroke="#bfc6cf"/>
        <circle cx="158" cy="159" r="32" fill="url(#alloy)" stroke="#40454d"/>
        ${repeat(6,i=>`<use href="#bolt" transform="rotate(${i*60} 158 159) translate(158 133) scale(.52)"/>`)}
        <circle cx="158" cy="159" r="18" fill="#343a43" stroke="#f5f5f5"/>
        <circle cx="158" cy="159" r="15" fill="url(#steel)"/>
        <use href="#bolt" x="158" y="159"/>
      </g>
      <g id="tracks">
        ${repeat(6,i=>`<circle cx="158" cy="159" r="${52+15*i}" stroke-dasharray="${i+28} 3"/>`)}
        <path id="sweep" d="M158 109V25" stroke-width="3"/>
      </g>
      <g id="partitions"></g>
      <path d="M399 124Q442 195 401 263L348 231Q378 186 347 153Z" fill="#14161c" stroke="url(#steel)" stroke-width="4"/>
      <path d="M399 139Q427 193 399 249L361 225Q382 187 361 159Z" fill="url(#alloy)"/>
      <g id="arm">
        <g transform="translate(349 196) rotate(42)">
          <path d="M6-27L54-46Q69 0 54 46L6 27Z" fill="#202225" stroke="#121315" stroke-width="7"/>
          <path d="M12-24L51-39Q62 0 51 39L12 24" fill="none" stroke="url(#copper)" stroke-width="7"/>
          <path id="armShape" fill-rule="evenodd" d="M0-29Q-16-29-39-23L-157-6V6L-39 23Q-18 30 0 29Z M-40-12L-76-6V6L-40 12Z M-87-6L-129-2V2L-87 6Z"/>
          <use href="#armShape" y="7" fill="#090a0c" stroke="#0b0d11" stroke-width="4"/>
          <use href="#armShape" y="4" fill="url(#edge)" stroke="#1a1d22" stroke-width="3"/>
          <use href="#armShape" fill="url(#alloy)" stroke="#dde2e5" stroke-width="1.5"/>
          <path d="M-150-4L-190-2V2L-150 4" fill="#f3ce8d" stroke="#1c1c1c"/>
          <rect x="-193" y="-5" width="12" height="10" rx="1" fill="#e68a2e" stroke="#ffca81"/>
          <circle r="28" fill="url(#steel)" stroke="#121519" stroke-width="2"/>
          <circle r="23" fill="#292e36" stroke="#abb6bc" stroke-width="2"/>
          <circle r="17" fill="url(#alloy)" stroke="#11151a" stroke-width="3"/>
          <use href="#bolt"/>
        </g>
      </g>
      <path d="M291 264h84v20h-64z" fill="#0a0b0c" stroke="#555"/>
      ${repeat(18,i=>`<path d="M${311+i*3.4} 267v13" stroke="url(#copper)" stroke-width="2"/>`)}
      <use href="#bolt" x="397" y="275"/><use href="#bolt" x="399" y="40"/>
      <g id="lid">
        <use href="#case" fill="url(#glass)" stroke="url(#alloy)" stroke-width="4"/>
        <use href="#cavity" fill="none" stroke="url(#steel)" stroke-width="6"/>
        <use href="#cavity" fill="none" stroke="#e7edf6" opacity=".3"/>
        ${screws}
      </g>
      <g id="arcs"></g>
    </g>
    <g transform="matrix(.91 -.45 0 1 234 214)">
      <path d="M18 6H422V34H18Z" fill="url(#black)" stroke="#50535c"/>
      <rect x="105" y="11" width="219" height="16" fill="#080a0c" stroke="#525762"/>
      ${repeat(39,i=>`<rect x="${112+i*5.25}" y="14" width="${i%11===0?3:2}" height="8" fill="url(#copper)"/>`)}
      <use href="#bolt" x="40" y="20"/><use href="#bolt" x="398" y="20"/>
    </g>
    <g transform="matrix(.735 .67 0 1 0 0)">
      <path d="M14 6H300V36H14Z" fill="url(#edge)" stroke="#090a0c"/>
      <path d="M54 11H261V30H54Z" fill="#15181d" stroke="#53575b"/>
      <use href="#bolt" x="30" y="20"/><use href="#bolt" x="284" y="20"/>
      <path d="M72 20h85m14 0h62" stroke="#08090b" stroke-width="7"/>
    </g>
  </g>
  <g class="annotations" fill="none" stroke="#868e9a" stroke-width="1">
    <path d="M43 80h86l78 113"/><path d="M652 66h-81l-95 103"/><path d="M631 401h-79l-94-67"/>
    <g stroke="#101114" fill="#e68a2e"><circle cx="207" cy="193" r="4"/><circle cx="476" cy="169" r="4"/><circle cx="458" cy="334" r="4"/></g>
    <g stroke="none" fill="#adb5c2"><text x="43" y="70">PLATTER</text><text x="652" y="56" text-anchor="end">ACTUATOR</text><text x="631" y="391" text-anchor="end">SATA</text></g>
  </g>`;
}
drawDrive();

const node = (tag,text,cls) => {
  const el = document.createElement(tag);
  if (text != null) el.textContent = String(text);
  if (cls) el.className = cls;
  return el;
};
function action(text,fn,cls) {
  const b=node('button',text,cls);
  b.type='button';
  b.onclick=fn;
  return b;
}
function show(selector, visible=true) { $(selector).hidden=!visible; }
function setText(selector,value) { $(selector).textContent=value; }
function selectTab(tab) {
  for (const item of tab.parentElement.children) {
    const on = item === tab;
    item.tabIndex = on ? 0 : -1;
    item.setAttribute('aria-selected',on);
    show('#'+item.getAttribute('aria-controls'),on);
  }
}
for (const list of $$('[role="tablist"]')) {
  const tabs=[...list.children];
  selectTab(tabs[0]);
  tabs.forEach((t,i)=>{
    t.onclick=()=>selectTab(t);
    t.onkeydown=e=>{
      const index={ArrowLeft:i-1, ArrowRight:i+1, Home:0, End:tabs.length-1}[e.key];
      if(index==null)return;
      e.preventDefault();
      const next=tabs[(index+tabs.length)%tabs.length];
      next.click();
      next.focus();
    };
  });
}
function nav() {
  for (const a of $$('nav a')) a.classList.toggle('active',a.hash===(location.hash||'#triage'));
}
addEventListener('hashchange',nav);
nav();
const motionQuery=matchMedia('(prefers-reduced-motion: reduce)');
function setMotion() {
  const active=!motionQuery.matches && sessionStorage.motion!=='off';
  document.documentElement.classList.toggle('still',!active);
  $('#motion').setAttribute('aria-pressed',active);
  $('#motion').disabled=motionQuery.matches;
  $('#motion').title=motionQuery.matches?'Gerakan dikurangi oleh sistem':active?'Matikan animasi':'Aktifkan animasi';
  $('#motion').setAttribute('aria-label',$('#motion').title);
}
$('#motion').onclick=()=>{
  sessionStorage.motion=sessionStorage.motion==='off'?'on':'off';
  setMotion();
};
motionQuery.addEventListener('change',setMotion);
setMotion();

let base=sessionStorage.apiBase ?? window.DISKTRIAGE_CONFIG.API_BASE_URL;
let token=sessionStorage.apiToken || '';
let health, result, files=[], current='', busy=false, online=false;
let chosen=null, connectionId=0;
const sizes=n=>n>=1048576?(n/1048576).toLocaleString('id-ID',{maximumFractionDigits:2})+' MB':n.toLocaleString('id-ID')+' B';
const urlCase=id=>'/api/cases/'+encodeURIComponent(id);
const failureMessages={
  401:'API memerlukan token yang valid. Periksa Pengaturan.',
  403:'Origin halaman ini belum diizinkan oleh server.',
  404:'Data tidak ditemukan di server.',
  413:'Ukuran unggahan melebihi batas API.',
  422:'Format input belum sesuai. Periksa kembali pilihan file.'
};
async function request(path,options={},binary=false) {
  let response;
  try {
    response=await fetch(base+path,{redirect:'error',cache:'no-store',
      headers:token?{Authorization:'Bearer '+token}:{},
      signal:AbortSignal.timeout(options.body||binary?180000:30000),...options});
  } catch {
    apiState(false);
    throw new Error('Server tidak merespons. Periksa URL API, CORS, dan koneksi ke WSL.');
  }
  if (!response.ok) {
    const body=await response.json().catch(()=>({}));
    const detail=typeof body.detail==='string'?body.detail:'';
    if(response.status===409 && options.body)throw new Error('Case ID sudah terpakai. Pilih ID lain atau kosongkan untuk membuat ID otomatis.');
    throw new Error(failureMessages[response.status] || detail || 'Kesalahan API '+response.status);
  }
  if(binary)return response;
  if(!response.headers.get('Content-Type')?.includes('application/json'))throw new Error('Periksa API Base URL di Pengaturan.');
  return response.json();
}
function notice(error,retry) {
  show('#notice',!!error);
  if(!error)return;
  setText('#notice span',error.message);
  $('#retry').onclick=retry;
  $('#notice').scrollIntoView({block:'nearest'});
}
function apiState(ok) {
  online=ok;
  setText('#connection',ok?'API Online':'API Offline');
  $('#connection').className=ok?'online':'offline';
}
function fileLabel() {
  if(chosen) setText('#filename',chosen.name+' · '+sizes(chosen.size));
  else $('#filename').replaceChildren('Seret disk image atau ', node('b','pilih file'));
  setText('#formats','.img / .dd / .raw'+(health?'  ·  Maks. '+health.max_upload_mb+' MB':''));
}
async function historyList() {
  const id=connectionId;
  const host=$('#history');
  host.textContent='Memuat riwayat kasus...';
  try {
    const cases=await request('/api/cases');
    if(id!==connectionId)return;
    cases.sort((a,b)=>String(b.generated_at_utc).localeCompare(String(a.generated_at_utc)));
    table(host,['Case ID','Dibuat (UTC)','Integritas','File pulihan','Laporan'],cases,
      c=>[action(c.case_id,()=>openCase(c.case_id)),c.generated_at_utc,
      c.integrity_ok==null?'Belum diperiksa':c.integrity_ok?'INTEGRITY OK':'INTEGRITY FAIL',
      c.recovered_count,c.has_report_pdf?'PDF tersedia':'Tidak tersedia'],
      'Belum ada kasus. Hasil triage akan tersimpan di server dan dapat dibuka kembali di sini.');
  } catch(err) {
    if(id===connectionId)host.replaceChildren(err.message,' ',action('Coba lagi',historyList));
  }
}
async function connect() {
  const id=++connectionId;
  notice();
  $('#engines').replaceChildren();
  $('#images').length=1;
  if(!base && location.hostname.endsWith('.vercel.app')){
    apiState(false);
    setText('#history','Hubungkan API untuk memuat kasus.');
    setText('#engines','Masukkan URL server WSL terlebih dahulu.');
    notice(new Error('Buka Pengaturan untuk menghubungkan server WSL.'),()=>$('#settings').click());
    setText('#retry','Pengaturan');
    return;
  }
  setText('#retry','Coba lagi');
  setText('#connection','Cek API');
  online=false;
  try {
    const data=await request('/api/health');
    if(id!==connectionId)return;
    health=data;
    apiState(true);
    fileLabel();
    for(const [name,present] of Object.entries(data.tools)){
      const line=node('div',name,'row');
      line.append(node('span',present?'Tersedia':'Tidak tersedia',present?'ok':''));
      $('#engines').append(line);
    }
    historyList();
    const choices=await request('/api/local-images');
    if(id!==connectionId)return;
    for(const item of choices)$('#images').add(new Option(item.name+' · '+sizes(item.size)+(item.primary?'':' (opsional)'),item.path));
    $('#images').options[0].textContent=choices.length?'Pilih disk image':'Tidak ada image di test_data/';
  } catch(err) {
    if(id!==connectionId)return;
    if(!online) {
      apiState(false);
      health=null;
      setText('#engines','Belum tersambung ke server.');
      setText('#history','Hubungkan API untuk memuat kasus.');
    }
    notice(err,connect);
  }
}
$('#connection').onclick=connect;
$('#refresh').onclick=historyList;
$('#settings').onclick=()=>{
  $('#api').value=base;
  $('#token').value=token;
  setText('#configError','');
  $('#prefs').showModal();
};
for(const b of $$('.close'))b.onclick=()=>b.closest('dialog').close();
$('#configure').onsubmit=e=>{
  e.preventDefault();
  let next=$('#api').value.trim();
  if(next) {
    try {
      const url=new URL(next);
      const loopback=['localhost','127.0.0.1','[::1]'].includes(url.hostname);
      if((url.protocol!=='https:' && !(loopback && url.protocol==='http:'))||url.username||url.password||url.pathname!=='/'||url.search||url.hash)throw new Error();
      next=url.origin;
    }catch {
      setText('#configError','Gunakan URL HTTPS tanpa path, atau HTTP localhost.');
      return;
    }
  }
  if(next!==base && token && $('#token').value===token){
    setText('#configError','Hapus token lama sebelum berpindah server, lalu masukkan token untuk server baru.');
    return;
  }
  $('#prefs').close();
  if(next!==base)resetCase();
  sessionStorage.apiBase=base=next;
  sessionStorage.apiToken=token=$('#token').value.trim();
  connect();
};
$('#images').onchange=()=>$('#localPath').value=$('#images').value;
$('#localPath').oninput=()=>$('#images').value=$('#localPath').value;
$('#image').onchange=e=>{ chosen=e.target.files[0]; fileLabel(); };
for(const name of ['dragover','dragleave','drop']) $('#drop').addEventListener(name,e=>{
  e.preventDefault();
  $('#drop').classList.toggle('over',name==='dragover');
  if(name==='drop' && e.dataTransfer.files.length){
    chosen=e.dataTransfer.files[0];
    fileLabel();
  }
});
function newPayload() {
  const data=new FormData();
  const id=$('#caseId').value.trim()||'case-'+crypto.getRandomValues(new Uint32Array(2)).join('-');
  if(!/^[A-Za-z0-9][\w-]{0,63}$/.test(id))throw new Error('Case ID harus diawali huruf atau angka, maksimal 64 karakter. Hanya huruf, angka, _ dan - yang diizinkan.');
  data.set('case_id',id);
  function addFile(key,file) {
    if(!file?.size)throw new Error('Pilih file yang tidak kosong.');
    if(file.size>health.max_upload_mb*1048576)throw new Error('Ukuran '+file.name+' melebihi batas '+health.max_upload_mb+' MB.');
    data.set(key,file);
  }
  if(!$('#upload').hidden){
    if(!chosen || !/\.(img|dd|raw|e01)$/i.test(chosen.name))throw new Error('Pilih disk image .img, .dd, .raw, atau .E01.');
    addFile('image_file',chosen);
  } else {
    const local=$('#localPath').value.trim();
    if(!local)throw new Error('Pilih image dari server atau masukkan path di test_data/.');
    data.set('local_image',local);
  }
  const hash=$('#expected').value.trim();
  if(hash){
    if(![32,40,64].includes(hash.length)||!/^[a-f0-9]+$/i.test(hash))throw new Error('Masukkan hash heksadesimal MD5, SHA-1, atau SHA-256.');
    data.set('expected_hash',hash);
  }
  const ref=$('#nsrl').files[0], path=$('#nsrlPath').value.trim();
  if(ref&&path)throw new Error('Pilih satu sumber NSRL saja.');
  if(ref)addFile('nsrl_file',ref);
  if(path)data.set('nsrl_path',path);
  return data;
}


const stageNames={collect:'Collect',extract:'Extract',detect:'Detect',protect:'Protect',verify:'Verify',report:'Report',done:'Selesai'};
const actNames=['','Collect + Protect','Extract','Detect','Dossier','Report'];
let visual=0, animation, version=0, queued=0;
const still=()=>document.documentElement.classList.contains('still');
function setBusy(value) {
  busy=value;
  $('#history').inert=value;
  for(const id of ['run','settings','newCase','replay','refresh','connection'])$('#'+id).disabled=value;
}
function resetCase() {
  version++;
  current='';
  result=null;
  files=[];
  queued=visual=0;
  animation=Promise.resolve();
  delete drive.dataset.act;
  $('#arcs').replaceChildren();
  $('#partitions').replaceChildren();
  for(const li of $$('#rail li')){ li.removeAttribute('aria-current'); li.className=''; }
  for(const id of ['session','folder','seal','flow','checks','finish','work'])show('#'+id,false);
  for(const id of ['intake','live','empty'])show('#'+id);
  for(const id of ['resultCase','running','log','fileSearch','search','recovered','folderFiles','audit','summary','activities']){
    const el=$('#'+id);
    if(el.tagName==='INPUT')el.value='';
    else el.replaceChildren();
  }
  $('#deleted').checked=false;
  $('#artifact').selectedIndex=$('#classify').selectedIndex=0;
  selectTab($('.tabs button'));
  setText('#stageText','Menunggu disk image');
  setText('#empty','Pilih disk image atau buka kasus dari riwayat untuk melihat hasil.');
  setBusy(false);
  notice();
}
$('#newCase').onclick=()=>{
  resetCase();
  $('#runForm').reset();
  chosen=null;
  fileLabel();
  $('#triage').scrollIntoView();
};
function begin(id,mode) {
  resetCase();
  current=id;
  setBusy(true);
  show('#intake',false);
  show('#session');
  setText('#caseName',id);
  setText('#caseMode',mode);
  setText('#running','Memuat kasus...');
  setText('#empty','Hasil tersedia setelah pipeline selesai.');
  $('#triage').scrollIntoView({block:'start'});
}
function frame(act) {
  visual=act;
  drive.dataset.act=act;
  $$('#rail li').forEach((li,i)=>{
    li.classList.toggle('past',i+1<act);
    if(i+1===act)li.setAttribute('aria-current','step');
    else li.removeAttribute('aria-current');
  });
  setText('#stageText','0'+act+' / '+actNames[act]);
  decorate();
}
function decorate() {
  show('#seal',!!result?.manifest.initial_hashes?.sha256 && (visual===1||visual===5));
  show('#flow',visual===2 || visual===3);
  const flow=$('#flow');
  flow.replaceChildren();
  let lines=[];
  if(visual===2) {
    const tl=result?.timeline;
    lines=tl?[tl.length+' event UTC',...tl.slice(0,3).map(x=>x.timestamp_utc.slice(11,19)+' '+x.path)]:['Membaca struktur folder','Timeline UTC'];
  }
  if(visual===3) {
    const ds=result?.detect_summary;
    lines=ds?[ds.metadata_engine,ds.carving_engine,files.length+' file pulihan']:['Pemulihan metadata','Pemindaian carving'];
    const mapped=files.find(f=>Number.isInteger(f.sector_info?.start_sector));
    if(mapped)lines.push('SEC '+mapped.sector_info.start_sector+'-'+mapped.sector_info.end_sector);
  }
  lines.forEach((line,i)=>{
    const n=node('div',line || 'Tidak tersedia');
    if(visual===2 && i) n.prepend($('#folder .flap i').cloneNode(true));
    n.style.animationDelay=(i*.18)+'s';
    flow.append(n);
  });
  if(visual>=4&&result) {
    show('#live',false);
    show('#folder');
  }
}
function queueAct(target) {
  const key=version;
  while(queued<target) {
    const act=++queued;
    animation=animation.then(async()=>{
      if(key!==version)return;
      frame(act);
      if(!still())await wait([0,1250,1400,2400,1150,0][act]);
    });
  }
}
function status(event) {
  const {stage,step,ts_utc}=event;
  if(stage==='error')throw new Error(event.error==='Expected hash mismatch'?'Hash awal berbeda dari hash yang diharapkan. Periksa image dan hash sebelum mencoba lagi.':'Triage gagal pada langkah '+step+'. Periksa log server dan format image.');
  if(!stageNames[stage])return;
  const label=stage==='done'?'Pemrosesan selesai':`[${step}/6] ${stageNames[stage]}`;
  setText('#running',label);
  if(!$('#log [data-stage="'+stage+'"]')){
    const line=node('li');
    line.dataset.stage=stage;
    line.append(node('time',ts_utc?ts_utc.slice(11,19)+' UTC':''),label);
    $('#log').append(line);
  }
  if(step)queueAct(Math.min(step,3));
}
async function poll(job) {
  setText('#caseMode','Kasus aktif / Polling');
  for(;;){
    const state=await request(urlCase(job.case_id)+'/status');
    if(state.status==='completed'||state.status==='failed'){
      const history=await request('/api/jobs/'+encodeURIComponent(job.job_id));
      history.events.forEach(status);
      if(state.status==='failed')status(state);
      return;
    }
    status(state);
    await wait(500);
  }
}
function monitor(job) {
  if(token||base.endsWith('.trycloudflare.com')||!window.EventSource)return poll(job);
  setText('#caseMode','Kasus aktif / SSE');
  return new Promise((resolve,reject)=>{
    const source=new EventSource(base+'/api/jobs/'+encodeURIComponent(job.job_id)+'/events');
    let timeout;
    function stop(){
      source.close();
      clearTimeout(timeout);
      source.onmessage=source.onerror=null;
    }
    function fallback(){ stop(); resolve(poll(job)); }
    function arm(){ clearTimeout(timeout); timeout=setTimeout(fallback,2500); }
    arm();
    source.onerror=fallback;
    source.onmessage=e=>{
      arm();
      let event;
      try { event=JSON.parse(e.data); } catch { fallback(); return; }
      try { status(event); } catch(err){ stop(); reject(err); return; }
      if(event.stage==='done'){ stop(); resolve(); }
    };
  });
}
async function present(data) {
  result=data;
  if($('#caseMode').textContent.startsWith('Kasus aktif'))setText('#running','Pemrosesan selesai. Menampilkan hasil.');
  const groups=new Set((data.nsrl?.known_good||[]).map(g=>g.sha256.toLowerCase()));
  files=(data.detect_summary.recovered_files||[]).map((f,index)=>({
    ...f,index,name:f.path.split(/[\\/]/).pop(),
    classification:groups.has(f.sha256.toLowerCase())?'known_good':'evidence'
  }));
  drawSectors();
  folderList();
  decorate();
  queueAct(3);
  await animation;
  if(!still()&&visual===3)await wait(450);
  queueAct(5);
  await animation;
  renderResults();
  setText('#caseMode','Hasil kasus');
  setText('#stageText',files.length+' file pulihan');
  show('#finish');
  setBusy(false);
}
async function openCase(id,job=null) {
  if(busy)return;
  begin(id,job?'Kasus aktif':'Riwayat kasus');
  try{
    if(job)await monitor(job);
    else {
      const state=await request(urlCase(id)+'/status');
      if(state.status!=='completed')throw new Error('Kasus ini belum selesai atau laporannya belum tersedia.');
    }
    setText('#running','Memuat hasil...');
    const data=await request(urlCase(id)+'/result');
    if(job)historyList();
    await present(data);
  }catch(err){
    const failed=err.message.startsWith('Triage gagal')||err.message.startsWith('Hash awal');
    resetCase();
    if(failed)$('#caseId').value='';
    notice(err,failed?()=>$('#runForm').requestSubmit():()=>openCase(id,job));
  }
}
$('#runForm').onsubmit=async e=>{
  e.preventDefault();
  if(busy)return;
  notice();
  try {
    if(!online){ await connect(); if(!online)return; }
    const body=newPayload();
    setBusy(true);
    setText('#stageText','Mengirim permintaan...');
    const job=await request('/api/triage/run',{method:'POST',body});
    setBusy(false);
    await openCase(job.case_id,job);
  } catch(err) {
    setBusy(false);
    setText('#stageText','Triage belum dimulai');
    notice(err,()=>$('#runForm').requestSubmit());
  }
};
$('#replay').onclick=async()=>{
  if(!result||busy)return;
  const data=result;
  begin(current,'Putar ulang / Hasil tersimpan');
  setText('#running','Memutar ulang tanpa memindai image.');
  await present(data);
};


const svg=(tag,attrs)=>{
  const n=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);
  return n;
};
function extent(r,start,end,total) {
  if(!(total>0 && start>=0 && end>start && end<=total))return '';
  const a=2*Math.PI*start/total-Math.PI/2;
  const b=2*Math.PI*end/total-Math.PI/2;
  return `M${polar(r,a)} A${r} ${r} 0 0 1 ${polar(r,(a+b)/2)} A${r} ${r} 0 0 1 ${polar(r,b)}`;
}
function drawSectors(){
  const {image_size,partitions}=result.manifest;
  const arcs=$('#arcs');
  arcs.replaceChildren();
  $('#partitions').replaceChildren();
  partitions.forEach((p,i)=>{
    const start=p.offset_bytes;
    const d=extent(134-i%4*3,start,start+(p.length_bytes??(image_size-start)),image_size);
    if(!d)return;
    const path=svg('path',{d,fill:'none',stroke:'#e68a2e','stroke-width':2});
    path.append(svg('title',{}));
    path.firstChild.textContent=p.desc+' / '+(p.fstype||'Tidak dikenal');
    $('#partitions').append(path);
  });
  for(const f of files){
    const s=f.sector_info;
    if(!s)continue;
    const ranges=[];
    if(Number.isInteger(s.start_sector)&&Number.isInteger(s.end_sector))ranges.push([s.start_sector,s.end_sector]);
    else if(/^\d+ extents: \d+-\d+(, \d+-\d+)*$/.test(s.display)){
      for(const match of s.display.matchAll(/(\d+)-(\d+)/g))ranges.push([Number(match[1]),Number(match[2])]);
    }
    const total=Math.ceil(image_size/s.sector_size);
    const r=127-(f.index%8)*10;
    const d=ranges.map(([a,b])=>extent(r,a,b+1,total)).join(' ');
    if(!d.trim())continue;
    const g=svg('g',{tabindex:0,role:'button','aria-label':f.name+' / '+s.display});
    g.append(svg('path',{d}),svg('path',{d,class:'hit'}));
    // An individual sector can occupy less than one screen pixel.
    for(const [a,b] of ranges){
      if(a<0||b<a||b>=total||(b-a+1)*2*Math.PI*r/total>5)continue;
      const [cx,cy]=polar(r,2*Math.PI*(a+b+1)/(2*total)-Math.PI/2).split(' ');
      g.append(svg('circle',{cx,cy,r:3.5}));
    }
    g.onkeydown=e=>{
      if(e.key==='Enter'||e.key===' '){e.preventDefault();openFile(f);}
    };
    linkFile(g,f,true);
    arcs.append(g);
  }
}
function sector(f){return f.sector_info?.display||'Sektor tidak tersedia';}
function kind(f){return f.classification==='known_good'?'Known-good':'Barang bukti';}
function linkFile(el,f,arc=false){
  el.dataset.file=f.index;
  function highlight(){
    for(const selected of $$('.selected[data-file]'))selected.classList.remove('selected');
    for(const match of $$('[data-file="'+f.index+'"]'))match.classList.add('selected');
    setText('#stageText',sector(f));
    if(arc){
      const host=$('#folderFiles');
      const row=host.querySelector('.selected');
      if(row)host.scrollTop+=row.getBoundingClientRect().top-host.getBoundingClientRect().top-40;
    }
  }
  el.onmouseenter=el.onfocus=highlight;
  el.onclick=()=>{highlight();openFile(f);};
}
function folderList(){
  setText('#fileCount',files.length+' file');
  const host=$('#folderFiles');
  host.replaceChildren();
  for(const key of ['evidence','known_good']) {
    const group=files.filter(f=>f.classification===key);
    if(group.length && result.nsrl.nsrl_loaded)host.append(node('h4',kind(group[0])+' ('+group.length+')'));
    for(const f of group) {
      const btn=node('button',f.name);
      btn.append(node('small',f.source_method+' · '+sector(f)));
      linkFile(btn,f);
      host.append(btn);
    }
  }
  if(!files.length)host.textContent='Tidak ada file yang dipulihkan. Periksa timeline dan laporan untuk temuan lain.';
}
function table(host,headers,rows,values,empty='Tidak ada data yang cocok. Ubah filter atau pilih kasus lain.') {
  host.replaceChildren();
  if(!rows.length){host.append(node('p',empty,'empty'));return;}
  const wrap=node('div',null,'scroll');
  wrap.tabIndex=0;
  const t=node('table');
  const header=t.createTHead().insertRow();
  for(const label of headers){
    const th=node('th',label);
    th.scope='col';
    header.append(th);
  }
  const body=t.createTBody();
  const next=action('Tampilkan lebih banyak',append,'more');
  let index=0;
  function append() {
    const end=Math.min(index+100,rows.length);
    while(index<end) {
      const row=rows[index++],tr=body.insertRow();
      for(const value of values(row))tr.insertCell().append(value??'-');
    }
    next.hidden=index===rows.length;
  }
  append();
  wrap.append(t);
  host.append(wrap,next);
}
function meta(entries) {
  const dl=node('dl',null,'meta');
  for(const [key,value,wide] of entries) {
    const item=node('div',null,wide?'wide':'');
    item.append(node('dt',key),node('dd',value??'-'));
    dl.append(item);
  }
  return dl;
}
function matches(row,value) {
  return Object.values(row).some(x=>String(x??'').toLowerCase().includes(value.toLowerCase()));
}
function recovered(){
  if(!result)return;
  const filter=$('#classify').value;
  const list=files.filter(f=>(filter==='all'||f.classification===filter)&&matches({...f,sector:sector(f)},$('#fileSearch').value));
  table($('#recovered'),['Nama file','Klasifikasi','Metode','Inode','Sektor','Ukuran','Keutuhan'],list,f=>{
    const btn=node('button',f.name);
    linkFile(btn,f);
    return [btn,kind(f),f.source_method,f.source_inode,sector(f),sizes(f.size),f.health?.status];
  });
}
function activities(){
  if(!result)return;
  const key=$('#artifact').value;
  const list=result[key].filter(row=>
    (!$('#deleted').checked||['1','true'].includes(String(row.deleted).toLowerCase()))&&matches(row,$('#search').value));
  const headers={
    timeline:['Waktu UTC','MACB','Sumber','Partisi','Inode','Path','Terhapus','Ukuran','Mode','Deskripsi'],
    browser_history:['Waktu UTC','Browser','Event','URL','Judul','Detail','Database','Partisi','Inode','Terhapus'],
    recent_files:['Waktu UTC','Sumber','Tujuan','Artefak','Detail','Partisi','Inode','Terhapus']
  };
  table($('#activities'),headers[key],list,row=>Object.values(row));
}
for(const id of ['#search','#deleted','#artifact'])$(id).oninput=activities;
for(const id of ['#classify','#fileSearch'])$(id).oninput=recovered;

function custodyLog(total) {
  const list=node('div',null,'records');
  let offset=0;
  const next=action('Lihat entri custody.jsonl',async()=>{
    next.disabled=true;
    next.textContent='Memuat entri...';
    try {
      const batch=await request(urlCase(current)+'/custody?offset='+offset);
      for(const record of batch){
        const details=node('details');
        details.append(node('summary',record.ts_utc+' / '+record.action),
          node('pre',JSON.stringify(record,null,2)));
        list.insertBefore(details,next);
      }
      offset+=batch.length;
      next.textContent='Muat entri berikutnya';
      next.hidden=!batch.length||offset>=total;
    } catch(err) {
      next.textContent=err.message+' Coba lagi';
    } finally {
      next.disabled=false;
    }
  });
  if(total)list.append(next);
  return list;
}

function renderResults(){
  const {manifest:m,integrity,custody,nsrl,detect_summary:ds}=result;
  const checks=$('#checks');
  const status=integrity?.status||'Integritas belum diperiksa';
  const chain=custody.chain_ok?'CUSTODY CHAIN VERIFIED':'CUSTODY CHAIN FAILED';
  checks.replaceChildren(node('span',status,integrity?.ok?'label ok':'label bad'),
    node('span',chain,custody.chain_ok?'label ok':'label bad'),
    action('Preview PDF',()=>reportPDF()),action('Unduh PDF',()=>reportPDF(true),'primary'));
  setText('#resultCase',current);
  show('#checks');
  show('#empty',false);
  show('#work');
  const partitionTable=node('div');
  table(partitionTable,['Indeks','Deskripsi','Filesystem','Sektor awal','Offset byte','Jumlah sektor','Byte / sektor','Blok (B)'],m.partitions,
    p=>[p.index,p.desc,p.fstype,p.start_sector,p.offset_bytes,p.length_sectors,p.sector_size,p.block_size],
    'Tidak ada partisi yang dikenali. Lihat hasil carving pada tab File Pulihan.');
  $('#summary').replaceChildren(meta([
    ['Disk image',m.image_path,true],['Ukuran image',sizes(m.image_size)],['Waktu UTC',m.created_at_utc],
    ['SHA-256 awal',m.initial_hashes.sha256,true],['SHA-256 akhir',integrity?.final_sha256,true],
    ['MD5',m.initial_hashes.md5],['SHA-1',m.initial_hashes.sha1],
    ['Recovery metadata',ds.metadata_engine],['Carving',ds.carving_engine],
    ['File pulihan',nsrl.total_recovered],['SHA-256 unik',nsrl.unique_sha256],
    ['Barang bukti unik',nsrl.evidence.length],['Known-good unik',nsrl.nsrl_loaded?nsrl.known_good.length:'NSRL tidak dimuat']
  ]),node('h3','Partisi disk'),partitionTable);
  const actions=node('div');
  table(actions,['Tindakan','Jumlah'],Object.entries(custody.actions),x=>x);
  $('#audit').replaceChildren(node('h3','Audit custody.jsonl'),meta([
    ['Verifikasi',custody.chain.message],['Jumlah entri',custody.total],['Awal UTC',custody.first_ts_utc],
    ['Akhir UTC',custody.last_ts_utc],['SHA-256 baris terakhir',custody.last_line_sha256,true]
  ]),actions,custodyLog(custody.total),node('h3','Laporan forensik'),action('Preview report.pdf',()=>reportPDF()),
    action('Unduh report.pdf',()=>reportPDF(true),'primary'));
  recovered();
  activities();
}


const sheet=$('#sheet');
let objectURL, mediaVersion=0;
function clearMedia(){
  mediaVersion++;
  $('#preview').replaceChildren();
  if(objectURL)URL.revokeObjectURL(objectURL);
  objectURL=null;
}
sheet.addEventListener('close',clearMedia);
function download(url,name){
  const a=node('a');
  a.download=name;
  a.href=url;
  a.click();
}
async function media(path,name,save=false) {
  clearMedia();
  const key=mediaVersion;
  const target=$('#preview');
  if(!save){
    target.textContent='Memuat pratinjau...';
    if(!sheet.open)sheet.showModal();
    sheet.scrollTop=0;
  }
  try {
    const response=await request(path,{},true);
    const blob=await response.blob();
    if(key!==mediaVersion)return;
    if(save){
      const link=URL.createObjectURL(blob);
      download(link,name);
      setTimeout(()=>URL.revokeObjectURL(link),1000);
      return;
    }
    const type=blob.type.split(';')[0];
    target.replaceChildren();
    if(type==='text/plain'){
      const text=await blob.text();
      if(key!==mediaVersion)return;
      target.append(node('small','Pratinjau teks UTF-8, maksimal 64 KiB'),node('pre',text));
      return;
    }
    objectURL=URL.createObjectURL(blob);
    const link=node('a','Unduh file','button');
    link.download=name;
    link.href=objectURL;
    target.append(link);
    if(type==='application/pdf'){
      if(navigator.pdfViewerEnabled===false){
        target.append(node('p','Browser ini tidak memiliki pembaca PDF. Unduh file untuk membukanya.'));
        return;
      }
      const frame=node('iframe');
      frame.title='Pratinjau PDF';
      frame.src=objectURL;
      target.append(frame);
    }else if(['image/png','image/jpeg','image/gif'].includes(type)){
      const image=node('img');
      image.alt='Pratinjau '+name;
      image.onerror=()=>image.replaceWith(node('p','Gambar tidak dapat dibaca. Gunakan unduhan untuk pemeriksaan.'));
      image.src=objectURL;
      target.append(image);
    } else target.append(node('p','Format atau ukuran file ini hanya tersedia untuk diunduh.'));
  }catch(err){
    if(key!==mediaVersion)return;
    const retry=()=>media(path,name,save);
    if(save)notice(err,retry);
    else target.replaceChildren(err.message,' ',action('Coba lagi',retry));
  }
}
function openFile(f) {
  setText('#sheetType','Dossier bukti / '+current);
  setText('#sheetTitle',f.name);
  const status=f.health?.status||'unknown';
  const intact=status==='intact', broken=/truncated|corrupted/.test(status);
  const stamp=node('span',intact?'INTACT':broken?'TRUNCATED / CORRUPTED':'BELUM TERVERIFIKASI',
    'stamp '+(intact?'ok':broken?'bad':''));
  $('#metadata').replaceChildren(stamp,meta([
    ['Path asal',f.source_path,true],['Klasifikasi',kind(f)],['Metode',f.source_method],
    ['Inode',f.source_inode],['Ukuran',f.size+' byte'],['Sektor',sector(f)],['Offset byte',f.sector_info?.byte_offset],
    ['Sumber koordinat',f.sector_info?.source],['Pemeriksaan',f.health?.detail],['SHA-256',f.sha256,true]
  ]));
  media(urlCase(current)+'/recovered/'+f.index+'/preview',f.name);
}
function reportPDF(save=false){
  setText('#sheetType','Laporan forensik / '+current);
  setText('#sheetTitle','report.pdf');
  $('#metadata').replaceChildren();
  media(urlCase(current)+'/report.pdf','report.pdf',save);
}
connect();
