// One-screen layout for the desktop app: moves story/Q&A/notes into a left column and
// sizes the 2D canvases to the height their panel has, instead of to their width.
(function(){
  const root=document.documentElement, wrap=document.querySelector('.wrap'), layout=document.querySelector('.layout'),
        main=document.querySelector('.main'), story=document.querySelector('.story'), qa=document.querySelector('.qa'),
        notes=document.querySelector('.notes');
  if(!wrap||!layout||!main)return;
  const left=document.createElement('div');left.className='fit-left';
  function enter(){if(root.classList.contains('fit'))return;root.classList.add('fit');
    wrap.insertBefore(left,layout);[story,qa,notes].forEach(el=>el&&left.appendChild(el));}
  function leave(){if(!root.classList.contains('fit'))return;root.classList.remove('fit');
    if(story)wrap.insertBefore(story,layout);if(qa)wrap.insertBefore(qa,layout);if(notes)main.appendChild(notes);left.remove();
    document.querySelectorAll('canvas').forEach(c=>{if(c.id!=='c3d')c.style.width='';});}
  function apply(){const was=root.classList.contains('fit');(innerWidth>=1100&&innerHeight>=600)?enter():leave();
    if(was!==root.classList.contains('fit')&&typeof render==='function')render();}
  const orig=window.setup;
  window.setup=function(cv,aspect){
    if(!root.classList.contains('fit'))return orig(cv,aspect);
    cv.style.width='100%';cv.style.height='0px';
    const p=cv.parentElement,cs=getComputedStyle(p);
    let avail=p.clientHeight-parseFloat(cs.paddingTop)-parseFloat(cs.paddingBottom);
    const gap=parseFloat(cs.rowGap)||0;
    for(const c of p.children){if(c===cv||getComputedStyle(c).display==='none')continue;avail-=c.offsetHeight+gap;}
    const W=cv.clientWidth;let w=W,h=Math.round(W*aspect);
    if(h>avail&&avail>40){h=Math.floor(avail);
      // time plot and sky plot can stretch; map and top view keep their aspect
      if(cv.id!=='cDop'&&cv.id!=='cSky')w=Math.floor(h/aspect);}
    const dpr=window.devicePixelRatio||1;
    cv.style.width=w+'px';cv.style.height=h+'px';cv.width=Math.round(w*dpr);cv.height=Math.round(h*dpr);
    const g=cv.getContext('2d');g.setTransform(dpr,0,0,dpr,0,0);g.clearRect(0,0,w,h);return[g,w,h];};
  apply();
  addEventListener('resize',apply);
  if(typeof render==='function')render();
  requestAnimationFrame(()=>{if(typeof render==='function')render();});
})();
