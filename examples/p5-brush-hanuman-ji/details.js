/* p5.brush ink finishing over the cached, original p5.brush underpainting.
 * Explicit line() calls make short sacred marks and pupils reliably visible.
 */
(async()=>{
  try{
    const params=new URLSearchParams(location.search),scene=params.get('scene')||'flight';
    const width=Number(params.get('width')||720),height=width*16/9;
    const poses={choice:{x:306,y:603,s:2.18,r:-.08},lift:{x:220,y:655,s:1.55,r:0},flight:{x:227,y:651,s:1.52,r:.20}};
    const pose=poses[scene];if(!pose||![540,720,1080].includes(width))throw new Error('Invalid still composition or width');
    const started=performance.now();
    const image=await new Promise((resolve,reject)=>{const img=new Image();img.onload=()=>resolve(img);img.onerror=()=>reject(new Error('Cached painting is missing'));img.src='painted-layers/'+scene+'.png';});
    const canvas=brush.createCanvas(width,height,{pixelDensity:1,parent:'#paper',id:'painting'});
    brush.seed(20261201);brush.noiseSeed(527);brush.angleMode(brush.RADIANS);
    brush.clear('#f1eadb');brush.push();brush.translate(-width/2,-height/2);
    brush.image(image,0,0,width,height);brush.scale(width/540);
    brush.translate(pose.x,pose.y);brush.scale(pose.s);brush.rotate(pose.r);
    brush.noFill();brush.noHatch();
    const line=(x1,y1,x2,y2,color,weight)=>{brush.set('rotring',color,weight);brush.line(x1,y1,x2,y2);};
    const gaze=scene==='choice'?-1:.6,down=scene==='choice'?.5:0;
    // Steady almond eyes, with the same identity and gaze in the painted face.
    const iris=(x,y)=>{
      brush.push();brush.noStroke();brush.fill('#312b25',255);
      brush.fillBleed(0);brush.fillTexture(0,0,false,0);
      brush.circle(x,y,1.75);brush.pop();
    };
    iris(-8+gaze,-106+down);iris(11+gaze,-107+down);
    brush.set('rotring','#64452f',.62);brush.spline([[-15,-106],[-10,-108],[-5,-107],[-2,-105]],.55);
    brush.spline([[4,-106],[9,-109],[14,-109],[20,-107]],.55);
    // White U with a vermilion centre: explicit short strokes, not a two-point spline.
    line(-6,-122,-5,-115,'#f6edd4',1.2);line(-5,-115,-2,-112,'#f6edd4',1.2);
    line(-2,-112,2,-115,'#f6edd4',1.2);line(2,-115,3,-122,'#f6edd4',1.2);
    line(-1,-122,-1,-115,'#a53d2c',1.65);
    // The open supporting hand retains its painted shape; these small lines clarify fingers.
    if(scene!=='choice'){
      line(59,-177,70,-177,'#805138',.35);
      line(60,-174,71,-175,'#805138',.35);
    }
    brush.pop();brush.render();
    const gl=canvas.getContext('webgl2'),info=gl.getExtension('WEBGL_debug_renderer_info');
    window.__RESULT__={scene,width,height,seed:20261201,pass:'cached-paint-plus-p5-brush-ink',
      library:'p5.brush 3.3.2 standalone',elapsed_ms:Math.round(performance.now()-started),webgl2:!!gl,
      renderer:info?gl.getParameter(info.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER)};
    requestAnimationFrame(()=>requestAnimationFrame(()=>{window.__READY__=true;}));
  }catch(error){window.__ERROR__=String(error.stack||error);console.error(error);}
})();
