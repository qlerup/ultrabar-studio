'use strict';
// Preview the same normalized tracks that Core plays. Detached cards release their timers and images.
window.sequencePreview=(()=>{
  const players=new Map();
  let timer;
  function animate(image,track,effect){
    if(!track)return;
    const easing=effect.easing==='smooth'?'cubic-bezier(.333333,0,.666667,1)':'linear';
    image.animate(track.map(([offset,opacity,scale,x,y])=>({
      offset,opacity,easing,transform:'translate('+(x*100)+'%,'+(y*100)+'%) scale('+scale+')'
    })),{duration:effect.durationMs,fill:'forwards'});
  }
  async function advance(box,p){
    p.busy=true;
    const image=new Image();
    image.alt='';image.draggable=false;
    image.style.objectFit=p.fit;
    try{
      image.src=await p.load(p.photos[p.index]);
      await image.decode();
      if(!box.isConnected||players.get(box)!==p)return;
      const old=box.lastElementChild;
      box.append(image);
      p.index=(p.index+1)%p.photos.length;
      p.next=performance.now()+p.interval;
      if(old){
        if(p.effect && !matchMedia('(prefers-reduced-motion: reduce)').matches){
          animate(old,p.effect.outgoing,p.effect);
          animate(image,p.effect.incoming,p.effect);
          setTimeout(()=>old.remove(),p.effect.durationMs);
        }else old.remove();
      }
      if(p.photos.length===1)players.delete(box);
    }catch(_){
      // Keep the last decoded photo while the next file is unavailable.
      p.next=performance.now()+2000;
    }finally{p.busy=false;}
  }
  function tick(){
    const now=performance.now();
    for(const [box,p] of players){
      if(!box.isConnected){players.delete(box);continue;}
      if(!document.hidden&&!p.busy&&now>=p.next&&box.getClientRects().length)advance(box,p);
    }
    if(!players.size){clearInterval(timer);timer=null;}
  }
  return (card,descriptor,settings,load)=>{
    const album=descriptor.program.pc.album,seq=descriptor.program.core.sequence;
    const values=Object.fromEntries(descriptor.settings.fields.map(f=>[f.key,settings[f.key]??f.default]));
    const resolve=v=>typeof v==='string'&&v.startsWith('$')?values[v.slice(1)]:v;
    const photos=values.photos.split(',').filter(h=>/^[a-f0-9]{64}$/.test(h));
    if(!photos.length)return;
    if(resolve(album.order)==='reverse')photos.reverse();
    const box=document.createElement('span');
    box.className='sequence-preview';card.replaceChildren(box);
    players.set(box,{photos,load,index:0,next:0,fit:resolve(album.fit),
      interval:1000*resolve(seq.intervalSeconds),effect:seq.effects[resolve(seq.effect)]});
    if(!timer)timer=setInterval(tick,100);
    queueMicrotask(tick);
  };
})();
