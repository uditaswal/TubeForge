/* Original code-drawn art. p5.brush 3.3.2 standalone, pinned in provenance.json.
 * These are illustrative style studies bound to the accepted Hanuman ji story, not
 * approved production assets. Geometry is separated from pigment and composition.
 */
'use strict';
const options=new URLSearchParams(location.search);
const W=Number(options.get('width')||720),H=W*16/9;
if(![540,720,1080].includes(W))throw new Error('Choose a 540, 720 or 1080 pixel still width');
const P={paper:'#f1eadb',ink:'#3a3932',blue:'#344f63',mist:'#a6b9b5',
  green:'#405f48',leaf:'#87975a',gold:'#d8af62',saffron:'#d9822b',
  copper:'#a46743',light:'#d8a172',shadow:'#79513d',red:'#9e4438',cream:'#e6d4aa'};
const scene=options.get('scene')||'flight';
let rngState=scene==='choice'?431:scene==='lift'?827:1193;
const rand=()=>{let n=rngState+=0x6d2b79f5;n=Math.imul(n^n>>>15,n|1);n^=n+Math.imul(n^n>>>7,n|61);return((n^n>>>14)>>>0)/4294967296;};
const between=(a,b)=>a+(b-a)*rand();

function wash(points,color,alpha=165,outline=false){
  brush.noStroke();brush.noHatch();brush.fill(color,alpha);
  const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
  const small=(Math.max(...xs)-Math.min(...xs))*(Math.max(...ys)-Math.min(...ys))<160;
  brush.fillBleed(small?0:.025,'out');brush.fillTexture(small?.02:.30,small?.15:.55,!small,.04);
  brush.polygon(points);
  if(outline)ink([...points,points[0]],P.ink,.68);
}
function ink(points,color=P.ink,weight=.45){
  brush.noFill();brush.noHatch();brush.set('rotring',color,weight);
  brush.spline(points,.65);
}
function ellipse(x,y,rx,ry,color,alpha=205,outline=false){
  const pts=[];for(let i=0;i<20;i++){const a=i/20*Math.PI*2,j=between(.97,1.03);pts.push([x+Math.cos(a)*rx*j,y+Math.sin(a)*ry*j]);}
  wash(pts,color,alpha,outline);
}
function ribbon(points,widths,color,alpha=220){
  const left=[],right=[];
  for(let i=0;i<points.length;i++){
    const a=points[Math.max(0,i-1)],b=points[Math.min(points.length-1,i+1)];
    const d=Math.hypot(b[0]-a[0],b[1]-a[1])||1,n=[-(b[1]-a[1])/d,(b[0]-a[0])/d];
    left.push([points[i][0]+n[0]*widths[i],points[i][1]+n[1]*widths[i]]);
    right.push([points[i][0]-n[0]*widths[i],points[i][1]-n[1]*widths[i]]);
  }
  wash([...left,...right.reverse()],color,alpha,true);
}
function hatch(points,color=P.shadow,weight=.24){for(const p of points)ink(p,color,weight);}

function cloud(x,y,s=1,alpha=45){
  brush.push();brush.translate(x,y);brush.scale(s);
  wash([[-100,15],[-78,4],[-65,-9],[-38,-11],[-21,-29],[0,-24],[19,-12],[45,-16],[67,-3],[99,5],[83,20],[20,24],[-35,20]],P.mist,alpha);
  ink([[-78,5],[-40,8],[0,3],[45,5],[82,8]],P.blue,.15);
  brush.pop();
}
function terrain(){
  // Painterly atmosphere, not a full-frame gradient or an image-model plate.
  wash([[14,305],[65,274],[130,284],[192,249],[230,275],[296,229],[352,250],[417,216],[514,271],[523,449],[19,452]],P.mist,48);
  wash([[16,467],[74,400],[119,430],[170,333],[211,380],[268,298],[318,370],[364,330],[425,393],[510,348],[526,608],[14,610]],P.blue,44);
  wash([[0,588],[69,513],[104,544],[167,474],[210,518],[277,430],[347,487],[400,470],[464,518],[540,495],[540,722],[0,735]],P.green,44);
  for(let i=0;i<12;i++){
    const x=between(30,510),y=between(765,900);
    wash([[x-30,y+12],[x-18,y-2],[x+8,y-9],[x+34,y+6],[x+20,y+22],[x-17,y+27]],i%2?P.mist:P.gold,between(18,38));
  }
  // Paper and mountain contour remain quiet toward the future caption area.
  for(let i=0;i<18;i++){const x=between(25,470),y=between(500,710);ink([[x,y],[x+15,y-7],[x+36,y-3]],P.blue,.12);}
}
function sprig(x,y,s=1,color=P.green){
  brush.push();brush.translate(x,y);brush.scale(s);
  const lean=between(-10,10);ink([[0,0],[lean*.3,-22],[lean,-52]],color,.42);
  for(let k=0;k<4;k++){
    const yy=-10-k*10,dir=k%2?1:-1,end=lean*.3+dir*between(11,20);
    wash([[lean*.3,yy],[end*.6,yy-14],[end,yy-13],[end*.8,yy-3],[lean*.3,yy+2]],k%2?P.leaf:color,155);
    ink([[lean*.3,yy],[end*.82,yy-9]],P.green,.16);
  }
  if(rand()>.65){ellipse(lean,-54,2,3,P.cream,230);ellipse(lean+3,-52,2,2,P.gold,210);}
  brush.pop();
}
function pine(x,y,s=1,color=P.green){
  brush.push();brush.translate(x,y);brush.scale(s);
  wash([[-9,0],[-3,-5],[-8,-7],[-2,-11],[-5,-13],[0,-27],[5,-13],[2,-11],[8,-7],[3,-5],[10,0]],color,180);
  ink([[0,4],[0,-22]],P.ink,.25);brush.pop();
}
function peak(x,y,s=1){
  brush.push();brush.translate(x,y);brush.scale(s);
  const ridge=[[-96,0],[-76,-31],[-61,-46],[-46,-81],[-24,-99],[-9,-90],[12,-120],[26,-102],[46,-104],[63,-73],[69,-47],[95,-19],[96,1],[76,24],[58,33],[39,50],[14,42],[-5,53],[-32,36],[-59,34],[-72,18]];
  wash(ridge,P.shadow,220,true);
  wash([[-96,0],[-76,-31],[-61,-46],[-46,-81],[-24,-99],[-9,-90],[12,-120],[26,-102],[46,-104],[63,-73],[69,-47],[95,-19],[76,-6],[42,-11],[15,2],[-15,-10],[-51,3]],P.green,210);
  wash([[-60,-47],[-45,-78],[-24,-99],[-9,-90],[-24,-36],[-42,-2],[-52,11]],P.leaf,155);
  wash([[12,-120],[26,-102],[46,-104],[63,-73],[32,-55],[17,-35],[-2,-4],[-15,-10]],P.gold,115);
  wash([[-52,14],[-22,3],[10,16],[41,9],[73,0],[76,24],[58,33],[39,50],[14,42],[-5,53],[-32,36]],P.blue,65);
  hatch([[[-71,-20],[-61,-11],[-53,8],[-42,26]],[[-35,-28],[-23,-10],[-25,19],[-13,37]],[[10,-33],[4,-9],[18,8],[15,32]],[[53,-29],[40,-11],[48,11],[39,35]],[[75,-6],[63,7],[62,25]]],P.ink,.35);
  for(let i=0;i<9;i++){
    const xx=between(-71,71),yy=-7-Math.max(0,75-Math.abs(xx))*between(.25,.8);
    pine(xx,yy,between(.42,.85),i%3?P.green:P.blue);
  }
  for(let i=0;i<12;i++){const xx=between(-60,70),yy=between(-28,2);sprig(xx,yy,between(.18,.33),P.leaf);}
  for(let i=0;i<7;i++){const xx=between(-55,59),yy=25+between(-2,8);ink([[xx,yy],[xx-5,yy+16],[xx+3,yy+29],[xx,yy+38]],P.shadow,.36);}
  brush.pop();
}

function hand(x,y,turn=0){
  brush.push();brush.translate(x,y);brush.rotate(turn);
  wash([[-7,4],[-8,-5],[-5,-9],[-1,-10],[6,-8],[11,-4],[11,0],[7,1],[5,8],[-3,9]],P.light,240,true);
  hatch([[[0,-7],[0,-2]],[[3,-7],[3,-2]],[[6,-6],[6,-2]],[[8,-4],[9,-1]],[[-5,2],[-1,0],[3,2]]],P.shadow,.24);
  brush.pop();
}
function carryingPalm(x,y){
  brush.push();brush.translate(x,y);
  wash([[-7,5],[-10,-1],[-6,-5],[7,-5],[13,-8],[20,-7],[24,-3],[20,1],[7,3],[5,8],[-3,8]],P.light,245,true);
  hatch([[[2,-3],[13,-3],[20,-4]],[[3,0],[14,0],[20,-2]],[[-6,1],[0,3],[5,2]]],P.shadow,.38);
  brush.pop();
}
function face(mode){
  // Vanara identity: projecting muzzle, brow/ears, topknot, tilak; no generic human head.
  ellipse(-23,-103,8,11,P.copper,235,true);ellipse(24,-104,8,11,P.copper,235,true);
  wash([[-22,-113],[-15,-126],[0,-132],[15,-125],[24,-114],[23,-99],[18,-85],[9,-78],[-8,-79],[-19,-91]],P.copper,240,true);
  wash([[-20,-113],[-15,-123],[-3,-128],[10,-126],[20,-116],[14,-113],[9,-118],[1,-115],[-7,-118],[-13,-111]],P.ink,235);
  ellipse(-3,-132,7,5,P.ink,245,true);
  wash([[-18,-98],[-8,-104],[1,-99],[12,-103],[22,-96],[24,-85],[15,-77],[2,-76],[-12,-81],[-19,-88]],P.cream,230,true);
  wash([[-15,-106],[-11,-109],[-6,-108],[-2,-105],[-7,-103],[-12,-103]],P.paper,255);
  wash([[4,-106],[8,-110],[14,-110],[20,-107],[14,-104],[8,-104]],P.paper,255);
  const gaze=mode==='choice'?-2:1.2,down=mode==='choice'?1.2:0;
  ink([[-8+gaze,-107+down],[-8+gaze,-104+down]],P.ink,1.6);
  ink([[11+gaze,-108+down],[11+gaze,-105+down]],P.ink,1.6);
  ink([[-15,-110],[-8,-112],[-2,-109]],P.ink,1.15);ink([[5,-111],[12,-114],[19,-110]],P.ink,1.15);
  wash([[-3,-98],[1,-101],[7,-100],[10,-96],[5,-93],[0,-94]],P.shadow,245,true);
  ink([[-11,-86],[-3,-85],[6,-85],[16,-88]],P.shadow,.9);
  ink([[-6,-122],[-5,-115],[-2,-112],[2,-115],[3,-122]],P.cream,1.4);
  ink([[-1,-122],[-1,-115]],P.red,1.8);
  hatch([[[-20,-107],[-17,-110]],[[-20,-102],[-17,-105]],[[19,-92],[17,-89]],[[16,-82],[12,-80]],[[-13,-82],[-9,-79]]],P.shadow,.24);
  // A restrained mukut and sacred markings give this study a devotional identity.
  wash([[-23,-117],[-22,-129],[-15,-140],[-8,-146],[-3,-153],[3,-146],[12,-141],[20,-132],[23,-119],[12,-122],[-2,-124]],P.gold,245,true);
  wash([[-12,-137],[-6,-145],[-3,-153],[2,-145],[8,-138],[4,-129],[-7,-130]],P.cream,190);
  ink([[-20,-124],[-8,-128],[1,-127],[13,-125],[21,-123]],P.saffron,1.25);
  ellipse(-1,-130,2.3,3.5,P.red,250,true);
}
function hero(x,y,s=1,mode='flight'){
  brush.push();brush.translate(x,y);brush.scale(s);brush.rotate(mode==='flight'?.20:mode==='choice'?-.08:0);
  ellipse(0,-105,40,43,P.gold,30);
  // Distinct reusable part groups are intentional: tail, limbs, torso, cloth, head, palm.
  const tail=mode==='flight'?[[0,7],[-55,-12],[-103,-2],[-112,-51],[-82,-73],[-55,-58],[-61,-39]]:[[0,9],[-59,31],[-88,0],[-84,-57],[-54,-80],[-37,-61],[-47,-50]];
  ribbon(tail,[5,5,4,4,3,2,1],P.copper);ink(tail,P.gold,.6);
  const legs=mode==='flight'?
    [[[-13,5],[-57,52],[-113,47]],[[15,5],[22,60],[-24,103]]]:mode==='choice'?
    [[[-13,5],[-44,41],[-13,65]],[[16,5],[53,31],[61,69]]]:
    [[[-15,5],[-35,65],[-43,122]],[[15,5],[41,60],[60,112]]];
  ribbon(legs[0],[17,13,7],P.shadow);ribbon(legs[1],[17,12,7],P.copper);
  for(const leg of legs){const end=leg[2];ellipse(end[0]+2,end[1]+3,15,6,P.copper,235,true);ink([[end[0]-7,end[1]+2],[end[0]+10,end[1]+3]],P.shadow,.3);}
  if(mode==='choice'){
    ribbon([[25,-69],[46,-32],[57,-4]],[12,9,5],P.copper);
    ribbon([[-26,-67],[-48,-45],[-64,-25]],[12,9,5],P.shadow);
  }else{
    ribbon([[24,-72],[57,-99],[58,-147],[57,-174]],[12,11,8,5],P.copper);
    ribbon([[-27,-68],[-60,-30],[-87,-6]],[12,10,5],P.shadow);
  }
  wash([[-30,-74],[-17,-87],[0,-90],[16,-86],[30,-73],[27,-48],[19,-17],[25,5],[-24,8],[-18,-15],[-27,-43]],P.copper,245,true);
  wash([[-25,-70],[-9,-78],[1,-63],[-3,-45],[-18,-42]],P.light,115);
  wash([[4,-76],[23,-68],[21,-48],[6,-45],[-1,-58]],P.light,130);
  hatch([[[0,-63],[0,-36],[2,-14]],[[-18,-41],[-7,-38],[-2,-40]],[[4,-40],[11,-36],[19,-40]],[[-10,-28],[-2,-25],[8,-27]],[[-9,-14],[0,-11],[10,-15]],[[25,-64],[19,-53]]],P.shadow,.45);
  // A sacred thread and restrained jewellery, not decorative costume noise.
  ink([[-19,-80],[-8,-56],[8,-29],[22,-8]],P.cream,1.15);
  ink([[-15,-82],[-4,-87],[9,-84],[17,-75]],P.gold,1.4);ellipse(3,-77,3,4,P.gold,220,true);
  wash([[-25,-3],[26,-5],[31,10],[19,35],[6,54],[-10,45],[-23,20]],P.saffron,230,true);
  wash([[-22,0],[-4,4],[5,52],[-10,44],[-23,20]],P.red,80);
  ink([[-21,4],[-9,19],[-7,37]],P.gold,.7);ink([[16,1],[11,24],[4,43]],P.gold,.7);
  ink([[-24,-2],[1,0],[26,-4]],P.gold,2.4);
  wash([[16,1],[30,8],[65,17],[81,38],[57,25],[26,22],[12,12]],P.saffron,200,true);
  face(mode);
  if(mode==='choice'){sprig(-65,-27,.68,P.green);hand(57,-4,.35);hand(-64,-25,-.6);}
  else{carryingPalm(57,-174);hand(-87,-6,-.7);}
  for(const [cx,cy] of (mode==='choice'?[[51,-13],[-55,-34]]:[[58,-156],[-77,-16]])){
    ink([[cx-5,cy],[cx+5,cy+2]],P.gold,2.1);ink([[cx-5,cy-3],[cx+5,cy-1]],P.gold,.7);
  }
  brush.pop();
}

function choice(){
  terrain();console.log('p5phase:choice:terrain');cloud(111,205,1.05,40);cloud(415,287,.7,28);
  ellipse(427,162,24,24,P.cream,120);
  wash([[11,696],[74,627],[150,637],[208,695],[241,736],[8,794]],P.green,75);
  hero(306,603,2.18,'choice');console.log('p5phase:choice:hero');
  for(let i=0;i<18;i++){const x=between(39,494),y=between(725,819);sprig(x,y,between(.85,1.65),i%3?P.green:P.blue);}
  ink([[82,850],[146,842],[192,849],[236,847]],P.shadow,.2);
}
function lift(){
  terrain();cloud(85,199,.9,25);ellipse(432,179,19,19,P.cream,150);
  // Mass sits directly on the raised palm, with exposed roots making the action legible.
  brush.push();brush.translate(220,655);brush.scale(1.55);peak(57,-209,.78);brush.pop();
  for(let i=0;i<23;i++){
    const x=between(203,412),y=between(455,613),z=between(1.2,3.4);
    wash([[x-z,y],[x+z,y-z],[x+z*1.4,y+z],[x,y+z*1.5]],P.shadow,145);
  }
  hero(220,655,1.55,'lift');
  for(let i=0;i<11;i++)sprig(between(35,515),between(839,884),between(.6,1.1),P.green);
  for(let i=0;i<9;i++){const x=between(75,480),y=between(799,851);ink([[x,y],[x+13,y-7],[x+35,y-4]],P.shadow,.22);}
}
function flight(){
  wash([[9,95],[121,67],[232,86],[327,50],[454,92],[526,184],[534,602],[8,653]],P.blue,72);
  wash([[10,362],[126,257],[223,294],[303,237],[422,282],[531,218],[540,634],[0,682]],P.mist,66);
  ellipse(102,178,32,32,P.cream,190);
  cloud(90,399,.9,45);cloud(438,566,1.0,50);cloud(98,751,1.2,40);cloud(397,791,.85,24);
  wash([[0,770],[69,705],[117,748],[168,692],[244,753],[319,717],[391,764],[460,720],[540,766],[540,870],[0,883]],P.blue,45);
  brush.push();brush.translate(227,651);brush.scale(1.52);brush.rotate(.20);peak(57,-209,.78);brush.pop();
  hero(227,651,1.52,'flight');
  for(let i=0;i<12;i++){const y=590+i*11;ink([[25,y+20],[63,y],[108,y-11]],P.blue,.17);}
  for(let i=0;i<6;i++){const x=between(315,490),y=between(470,680);ink([[x,y],[x-5,y+7],[x+2,y+10]],P.leaf,.23);}
}

try{
  if(!['choice','lift','flight'].includes(scene))throw new Error('Unknown still composition');
  const started=performance.now();
  const canvas=brush.createCanvas(W,H,{pixelDensity:1,parent:'#paper',id:'painting'});
  brush.seed(20261201);brush.noiseSeed(527);brush.angleMode(brush.RADIANS);
  brush.clear(P.paper);brush.scaleBrushes(1);
  brush.push();brush.translate(-W/2,-H/2);brush.scale(W/540);
  ({choice,lift,flight})[scene]();
  console.log('p5phase:'+scene+':flush');brush.pop();brush.render();console.log('p5phase:'+scene+':painted');
  const gl=canvas.getContext('webgl2'),info=gl.getExtension('WEBGL_debug_renderer_info');
  window.__RESULT__={scene,width:W,height:H,seed:20261201,library:'p5.brush 3.3.2 standalone',
    elapsed_ms:Math.round(performance.now()-started),webgl2:!!gl,
    renderer:info?gl.getParameter(info.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER)};
  requestAnimationFrame(()=>requestAnimationFrame(()=>{window.__READY__=true;}));
}catch(error){window.__ERROR__=String(error.stack||error);console.error(error);}
