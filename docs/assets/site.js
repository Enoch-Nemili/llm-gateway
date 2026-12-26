function bars(root){root.querySelectorAll('.t i[data-w]').forEach(i=>i.style.width=i.dataset.w)}

(function(){
const root=document.documentElement;
try{const t=localStorage.getItem('theme');if(t)root.dataset.theme=t}catch(e){}
const tb=document.querySelector('.theme');
if(tb)tb.addEventListener('click',()=>{const dark=root.dataset.theme?root.dataset.theme==='dark':matchMedia('(prefers-color-scheme: dark)').matches;
 root.dataset.theme=dark?'light':'dark';try{localStorage.setItem('theme',root.dataset.theme)}catch(e){}});
const reduce=matchMedia('(prefers-reduced-motion: reduce)').matches;
const io=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting){e.target.classList.add('in');bars(e.target);io.unobserve(e.target)}}),{threshold:.12});
document.querySelectorAll('.reveal').forEach(el=>io.observe(el));
/* count-up metrics */
document.querySelectorAll('.metrics b').forEach(b=>{const txt=b.textContent;const parts=txt.split(/(\d[\d,]*\.?\d*)/);
 if(reduce||parts.length<2)return;const nums=parts.map((p,i)=>i%2?parseFloat(p.replace(/,/g,'')):null);
 const dec=parts.map((p,i)=>i%2?((p.split('.')[1]||'').length):0);const t0=performance.now()+350,D=1100;
 function f(now){const k=Math.min(1,Math.max(0,(now-t0)/D)),e=1-Math.pow(1-k,3);
  b.textContent=parts.map((p,i)=>i%2?(nums[i]*e).toLocaleString('en-US',{minimumFractionDigits:dec[i],maximumFractionDigits:dec[i]}):p).join('');
  if(k<1)requestAnimationFrame(f);else b.textContent=txt}
 requestAnimationFrame(f)});
/* progress, active nav, to-top */
const bar=document.querySelector('.progress'),top=document.querySelector('.totop');
const links=[...document.querySelectorAll('nav.top .links a[href^="#"]')];
const secs=links.map(a=>document.querySelector(a.getAttribute('href'))).filter(Boolean);
function onScroll(){const h=document.documentElement;const p=h.scrollTop/(h.scrollHeight-h.clientHeight||1);
 if(bar)bar.style.transform='scaleX('+p+')';if(top)top.classList.toggle('on',h.scrollTop>700);
 let cur=null;secs.forEach(s=>{if(s.getBoundingClientRect().top<140)cur=s.id});
 links.forEach(a=>a.classList.toggle('active',a.getAttribute('href')==='#'+cur))}
addEventListener('scroll',onScroll,{passive:true});onScroll();
if(top)top.onclick=()=>scrollTo({top:0,behavior:reduce?'auto':'smooth'});
/* copy buttons */
document.querySelectorAll('pre').forEach(pre=>{const b=document.createElement('button');b.className='copy';b.type='button';b.textContent='Copy';
 b.onclick=()=>{const t=pre.querySelector('code').innerText.split('\n').filter(l=>!l.trim().startsWith('#')).join('\n').replace(/\s+#.*$/gm,'');
  navigator.clipboard.writeText(t).then(()=>{b.textContent='Copied';b.classList.add('done');setTimeout(()=>{b.textContent='Copy';b.classList.remove('done')},1500)})};pre.appendChild(b)});
/* bar tooltips */
const tip=document.createElement('div');tip.className='tip';document.body.appendChild(tip);
document.addEventListener('mousemove',e=>{const t=e.target.closest('.trk');if(!t){tip.classList.remove('on');return}
 const pair=t.closest('.pair');const lbl=pair?pair.querySelector('.lbl').childNodes[0].textContent.trim():'';
 const which=t.classList.contains('after')?(document.querySelector('.legend .a')?.parentNode.textContent||'After'):(document.querySelector('.legend span')?.textContent||'Before');
 tip.textContent=(lbl?lbl+' · ':'')+(pair&&pair.querySelectorAll('.trk').length>1?which+': ':'')+t.querySelector('span').textContent;
 tip.style.left=Math.min(e.clientX+14,innerWidth-tip.offsetWidth-8)+'px';tip.style.top=(e.clientY+16)+'px';tip.classList.add('on')});
})();
