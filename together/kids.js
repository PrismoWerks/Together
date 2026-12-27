'use strict';
const $=id=>document.getElementById(id);
const state={data:null,day:'',csrf:'',drawing:false,hasPicture:false,photo:false};
const spanishDays={Monday:'lunes',Tuesday:'martes',Wednesday:'miércoles',Thursday:'jueves',
  Friday:'viernes',Saturday:'sábado',Sunday:'domingo'};
function date(day){return new Date(day+'T12:00:00Z')}
function shift(day,n){const d=date(day);d.setUTCDate(d.getUTCDate()+n);return d.toISOString().slice(0,10)}
function monday(day){return shift(day,-((date(day).getUTCDay()+6)%7))}
function label(day,options){return new Intl.DateTimeFormat('en-US',{timeZone:'UTC',...options}).format(date(day))}
function today(){const p=new Intl.DateTimeFormat('en-US',{year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());
  const part=k=>p.find(x=>x.type===k).value;return [part('year'),part('month'),part('day')].join('-')}
function node(tag,text='',className=''){const n=document.createElement(tag);n.textContent=text;if(className)n.className=className;return n}
async function request(path,method='GET',payload){
  const options={method,credentials:'same-origin',headers:{}};
  if(payload!==undefined){options.headers['Content-Type']='application/json';options.body=JSON.stringify(payload)}
  if(method!=='GET'&&path!=='/api/child/pair')options.headers['X-Together-CSRF']=state.csrf;
  const response=await fetch(path,options);const data=await response.json();
  if(!response.ok)throw Object.assign(new Error(data.error||'Please try again.'),{status:response.status});
  return data;
}
function calendar(){
  const start=monday(state.day),events=state.data.calendar||[];
  $('weekTitle').textContent=label(start,{month:'short',day:'numeric'})+' – '+label(shift(start,6),{month:'short',day:'numeric'});
  $('days').replaceChildren();
  for(let i=0;i<7;i++){
    const day=shift(start,i),count=events.filter(row=>row.date===day).length;
    const button=node('button','', 'day');button.type='button';
    button.setAttribute('aria-pressed',String(day===state.day));
    button.setAttribute('aria-label',label(day,{weekday:'long',month:'long',day:'numeric'})+`, ${count} plans`);
    button.append(node('span',label(day,{weekday:'short'})),node('strong',String(date(day).getUTCDate())));
    if(count)button.append(node('small','●'.repeat(Math.min(count,3))));
    button.onclick=()=>{state.day=day;calendar()};$('days').append(button);
  }
  const weekday=label(state.day,{weekday:'long'});
  $('agenda').replaceChildren(node('h2',label(state.day,{weekday:'long',month:'long',day:'numeric'})));
  const selected=events.filter(row=>row.date===state.day);
  if(!selected.length)$('agenda').append(node('p','Nothing planned / Nada planeado'));
  for(const row of selected){const item=node('div','', 'event');item.append(node('strong',row.title),
    node('small',[...(row.meals||[])].join(' · ')));$('agenda').append(item)}
  $('mission').textContent=`${weekday} / ${spanishDays[weekday]} · Count the dots / Cuenta los puntos · Find something blue / Busca algo azul 🔵`;
}
function posts(){
  $('posts').replaceChildren();
  const rows=state.data.posts||[];
  if(!rows.length)$('posts').append(node('p','No notes yet / Todavía no hay notas'));
  for(const post of rows){const card=node('article','', 'post');
    card.append(node('small',post.author===state.data.child?'From me / De mí':'From a parent / De un padre'));
    if(post.body)card.append(node('p',post.body));
    if(post.image){const image=node('img');image.src=post.image;image.alt='A family picture or drawing';card.append(image)}
    $('posts').append(card)}
}
function draw(){
  $('pair').hidden=true;$('app').hidden=false;$('error').textContent='';
  $('greeting').textContent=`Hi, ${state.data.child==='child_one'?'Child One':'Child Two'}! / ¡Hola!`;
  calendar();posts();
}
async function load(){try{state.data=await request('/api/child/state');state.csrf=state.data.csrf;
    if(!state.day)state.day=today();draw()}
  catch(error){if(error.status===401){$('pair').hidden=false;$('app').hidden=true}
    else $('error').textContent=error.message}}
$('pairForm').onsubmit=async event=>{event.preventDefault();const form=event.currentTarget,code=new FormData(form).get('code');
  try{await request('/api/child/pair','POST',{code:String(code).trim().toLowerCase()});
    parentSession.changed();form.reset();await load()}catch(error){$('error').textContent=error.message}};
$('previous').onclick=()=>{state.day=shift(state.day,-7);calendar()};
$('next').onclick=()=>{state.day=shift(state.day,7);calendar()};
const board=$('drawing'),ctx=board.getContext('2d');
function clearBoard(){ctx.fillStyle='white';ctx.fillRect(0,0,board.width,board.height);
  ctx.strokeStyle='#2869b7';ctx.lineWidth=7;ctx.lineCap='round';ctx.lineJoin='round';state.hasPicture=false;state.photo=false}
clearBoard();
function point(event){const box=board.getBoundingClientRect();return {x:(event.clientX-box.left)*board.width/box.width,
  y:(event.clientY-box.top)*board.height/box.height}}
board.onpointerdown=event=>{state.drawing=true;state.hasPicture=true;board.setPointerCapture(event.pointerId);
  const p=point(event);ctx.beginPath();ctx.moveTo(p.x,p.y);ctx.lineTo(p.x+.1,p.y+.1);ctx.stroke()};
board.onpointermove=event=>{if(!state.drawing)return;const p=point(event);ctx.lineTo(p.x,p.y);ctx.stroke()};
board.onpointerup=board.onpointercancel=()=>{state.drawing=false};
for(const [name,color] of [['Blue / azul','#2869b7'],['Red / rojo','#c64949'],
  ['Green / verde','#33875b'],['Black / negro','#222222']]){
  const b=node('button',name);b.type='button';b.onclick=()=>{ctx.strokeStyle=color};$('colors').append(b)}
$('photo').onchange=()=>{const file=$('photo').files?.[0];if(!file)return;
  if(file.size>12_000_000){$('saveStatus').textContent='Choose a smaller photo / Foto más pequeña';return}
  const reader=new FileReader();reader.onload=()=>{const image=new Image();image.onload=()=>{
    clearBoard();const scale=Math.min(board.width/image.width,board.height/image.height);
    const width=image.width*scale,height=image.height*scale;
    ctx.drawImage(image,(board.width-width)/2,(board.height-height)/2,width,height);
    state.hasPicture=true;state.photo=true;
  };image.src=reader.result};reader.readAsDataURL(file)};
$('save').onclick=async()=>{const body=$('words').value;
  if(!body.trim()&&!state.hasPicture){$('saveStatus').textContent='Draw or write first / Dibuja o escribe';return}
  const kind=state.hasPicture?(state.photo?'photo':'drawing'):'note';
  $('save').disabled=true;
  try{await request('/api/child/post','POST',{kind,body,image:state.hasPicture?board.toDataURL('image/png'):null});
    $('words').value='';$('photo').value='';clearBoard();$('saveStatus').textContent='Saved for both parents / Guardado para los dos padres 💌';
    await load()}catch(error){$('saveStatus').textContent=error.message}finally{$('save').disabled=false}};
load();
