const S=[[0.8, 10, 5], [0.85, 9, 3], [0.88, 9, 1], [0.9, 8, 1], [0.92, 8, 0], [0.94, 7, 0], [0.96, 5, 0]];
const r=document.getElementById('thr');
r.addEventListener('input',()=>{const [t,p,l]=S[r.value];document.getElementById('thrv').textContent=t.toFixed(2);
document.getElementById('pp').style.width=p*10+'%';document.getElementById('ppv').textContent=p+'/10';
document.getElementById('la').style.width=l/8*100+'%';document.getElementById('lav').textContent=l+'/8';
document.getElementById('thrnote').textContent=t===0.92?"The gateway's setting, fixed before the sweep ran.":(l>0?l+' wrong answer'+(l>1?'s':'')+' would be served from the cache.':'Safe, but fewer paraphrases hit the cache.');});
