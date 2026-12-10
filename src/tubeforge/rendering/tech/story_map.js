/* The running system diagram of a long-form video: one picture that grows chapter by chapter (docs/longform-reference-study.md).
   spec "story.map" = {nodes:[{id,t,x,y,tone}], edges:[[a,b]]} on a 1700x620 canvas, x/y in percent of it.
   draw(state,t): state.shown = lit parts, state.hot = the part being added (with state.pop 0..1), parts not shown stay as faint outlines
   so the viewer can see how far the system will grow. Dots flow along every lit connector, so the picture never freezes. */
window.StoryMap=(function(){
  const NS='http://www.w3.org/2000/svg',W=1700,H=620,BW=232,BH=92;
  const TONE={cy:'#2dd4bf',red:'#ff5b6e',grn:'#4ade80',amb:'#fbbf24',blu:'#6aa8ff',vio:'#b18cff'};
  const make=(parent,tag,attrs,text)=>{const n=document.createElementNS(NS,tag);for(const k in attrs)n.setAttribute(k,attrs[k]);if(text!=null)n.textContent=text;parent.append(n);return n};
  function build(map){
    const svg=document.createElementNS(NS,'svg');svg.setAttribute('viewBox',`0 0 ${W} ${H}`);svg.setAttribute('width',W);svg.setAttribute('height',H);svg.style.overflow='visible';
    const wires=make(svg,'g',{}),dots=make(svg,'g',{}),boxes=make(svg,'g',{});
    const nodes=new Map(map.nodes.map(n=>{const x=n.x*W/100,y=n.y*H/100,c=TONE[n.tone]||'#cfe3ff',g=make(boxes,'g',{});
      const rect=make(g,'rect',{x:x-BW/2,y:y-BH/2,width:BW,height:BH,rx:18,fill:'#0c1629',stroke:c,'stroke-width':4});
      const text=make(g,'text',{x,y,'text-anchor':'middle','dominant-baseline':'central',fill:'#f4f7ff','font-size':n.t.length>14?27:31,'font-weight':750,'font-family':'Inter'},n.t);
      return [n.id,{x,y,c,g,rect,text}]}));
    const edges=map.edges.map(([a,b,until],i)=>{const p=nodes.get(a),q=nodes.get(b);
      const dx=q.x-p.x,dy=q.y-p.y,s=Math.min(1,Math.min((BW/2+4)/Math.abs(dx||1e-9),(BH/2+4)/Math.abs(dy||1e-9)));
      const x1=p.x+dx*s,y1=p.y+dy*s,x2=q.x-dx*s,y2=q.y-dy*s;
      const line=make(wires,'line',{x1,y1,x2,y2,stroke:'#5b7aa6','stroke-width':3.5});
      const dd=[0,1].map(()=>make(dots,'circle',{r:7,fill:q.c}));
      return {a,b,until,line,dd,x1,y1,x2,y2,i}}); /* until: a direct wire that a later part (a balancer, a limiter) replaces */
    function draw(state,t){
      const shown=state.shown,hot=state.hot||new Set(),pop=state.pop==null?1:state.pop;
      for(const [id,n] of nodes){const on=shown.has(id),isHot=hot.has(id);
        /* the fill stays solid so wires pass behind parts that are still to come */
        const o=isHot?Math.max(.22,pop):on?1:.22;n.text.style.opacity=o;n.rect.style.strokeOpacity=o;
        n.rect.setAttribute('stroke-dasharray',on||isHot?'none':'10 9');
        n.rect.setAttribute('stroke-width',isHot?7:4);
        n.rect.setAttribute('fill',isHot?'#2a2410':'#0c1629');
        n.rect.setAttribute('stroke',isHot?'#fbbf24':n.c);
        const k=isHot?1+.10*Math.max(0,1-pop)+.015*Math.sin(t*5):1;
        n.g.setAttribute('transform',`translate(${n.x*(1-k)} ${n.y*(1-k)}) scale(${k})`)}
      for(const e of edges){const live=(shown.has(e.a)||hot.has(e.a))&&(shown.has(e.b)||hot.has(e.b)),grow=hot.has(e.a)||hot.has(e.b)?pop:1;
        if(e.until&&(shown.has(e.until)||hot.has(e.until))){e.line.style.opacity=0;e.dd.forEach(d=>d.style.opacity=0);continue}
        e.line.style.opacity=live?.9*grow:.07;
        e.dd.forEach((d,j)=>{const f=((t*.45+j*.5+e.i*.137)%1+1)%1;d.setAttribute('cx',e.x1+(e.x2-e.x1)*f);d.setAttribute('cy',e.y1+(e.y2-e.y1)*f);
          d.style.opacity=live&&grow>.9?.95:0})}
    }
    return {svg,draw,ids:[...nodes.keys()]};
  }
  /* parts lit before chapter `ch` starts: everything added by earlier chapters, in the order of story.chapters */
  function before(chapters,ch){const set=new Set();for(const [id,c] of Object.entries(chapters)){if(id===ch)break;(c.add||[]).forEach(x=>set.add(x))}return set}
  return {build,before,W,H};
})();
