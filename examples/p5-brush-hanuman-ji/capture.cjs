/* Still-image acceptance only. No frame loop, audio, video encoder or model call. */
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const crypto=require('node:crypto');
const http=require('node:http');
const puppeteer=require('/usr/local/lib/node_modules/hyperframes/node_modules/puppeteer-core');

async function main(){
  const output=process.env.STILL_OUTPUT||'/app/output';
  const software=process.argv.includes('--allow-software-gl');
  const timeout=Number(process.env.STILL_TIMEOUT_MS||180000);
  const width=Number(process.env.STILL_WIDTH||720),height=width*16/9;
  const pass=process.env.STILL_PASS||'compose';
  if(!['paint','compose'].includes(pass))throw new Error('STILL_PASS must be paint or compose');
  if(![540,720,1080].includes(width))throw new Error('STILL_WIDTH must be 540, 720 or 1080');
  if(!Number.isFinite(timeout)||timeout<30000||timeout>600000)throw new Error('STILL_TIMEOUT_MS must be 30000–600000');
  const tmp=process.env.TMPDIR||os.tmpdir();
  fs.mkdirSync(output,{recursive:true});fs.mkdirSync(tmp,{recursive:true});
  const profile=fs.mkdtempSync(path.join(tmp,'p5-hanuman-browser-'));
  for(const name of ['config','cache'])fs.mkdirSync(path.join(profile,name));
  let browser,server;
  const manifest={format:1,medium:'three static PNG illustrations',paid_generation_calls:0,video_generated:false,
    library_sha256:crypto.createHash('sha256').update(fs.readFileSync(path.join(__dirname,'vendor/brush.js'))).digest('hex'),
    sketch_sha256:crypto.createHash('sha256').update(fs.readFileSync(path.join(__dirname,'sketch.js'))).digest('hex'),images:[]};
  manifest.pass=pass;
  manifest.details_sha256=crypto.createHash('sha256').update(fs.readFileSync(path.join(__dirname,'details.js'))).digest('hex');
  try{
    // A transient loopback origin allows local PNGs to become WebGL textures.
    // The container has no external network and no host port is published.
    server=http.createServer((request,response)=>{
      const relative=decodeURIComponent(new URL(request.url,'http://localhost').pathname);
      const file=path.resolve(__dirname,'.'+relative);
      if(!file.startsWith(__dirname+path.sep)){response.writeHead(403);response.end();return;}
      fs.readFile(file,(error,bytes)=>{
        if(error){response.writeHead(404);response.end();return;}
        response.setHeader('Content-Type',({'.js':'application/javascript','.html':'text/html','.png':'image/png'})[path.extname(file)]||'application/octet-stream');
        response.end(bytes);
      });
    });
    await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
    const origin='http://127.0.0.1:'+server.address().port;
    browser=await puppeteer.launch({executablePath:'/usr/bin/chromium',headless:true,userDataDir:profile,timeout,dumpio:process.env.STILL_BROWSER_LOG==='1',
      env:{...process.env,XDG_CONFIG_HOME:path.join(profile,'config'),XDG_CACHE_HOME:path.join(profile,'cache')},
      args:['--no-sandbox','--disable-dev-shm-usage','--disable-background-networking',
        ...(software?['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']:['--disable-software-rasterizer'])]});
    const compositions=[['choice','01-hanuman-ji-the-herbs.png'],['lift','02-hanuman-ji-the-lift.png'],['flight','03-hanuman-ji-the-flight.png']];
    for(const [scene,filename] of compositions){
      const page=await browser.newPage();
      const errors=[];
      try{
        page.on('pageerror',error=>errors.push(String(error)));
        page.on('console',message=>{if(message.text().startsWith('p5phase:'))console.log(message.text());});
        await page.setViewport({width,height,deviceScaleFactor:1});
        await page.setRequestInterception(true);
        page.on('request',request=>request.url().startsWith(origin+'/')||/^(data:|blob:)/.test(request.url())?request.continue():request.abort());
        await page.goto(origin+'/index.html?scene='+scene+'&width='+width+'&pass='+pass,{waitUntil:'load',timeout});
        await page.waitForFunction('window.__READY__ || window.__ERROR__',{timeout});
        const status=await page.evaluate(()=>({error:window.__ERROR__,result:window.__RESULT__}));
        if(status.error||errors.length)throw new Error(status.error||errors.join('\n'));
        const data=status.result;
        if(!data.webgl2)throw new Error('p5.brush needs a WebGL2 context');
        if(!software&&/swiftshader|llvmpipe|software/i.test(data.renderer))throw new Error('Software GL is not authorized');
        await page.screenshot({path:path.join(output,filename),type:'png',captureBeyondViewport:false});
        const hash=crypto.createHash('sha256').update(fs.readFileSync(path.join(output,filename))).digest('hex');
        const base=path.join(__dirname,'painted-layers',scene+'.png');
        manifest.images.push({...data,file:filename,sha256:hash,base_sha256:pass==='compose'?crypto.createHash('sha256').update(fs.readFileSync(base)).digest('hex'):null});
        fs.writeFileSync(path.join(output,'manifest.json'),JSON.stringify(manifest,null,2)+'\n');
        console.log(JSON.stringify({scene,file:filename,elapsed_ms:data.elapsed_ms,renderer:data.renderer}));
      }finally{await page.close();}
    }
  }finally{
    if(browser){
      await Promise.race([browser.close().catch(()=>{}),new Promise(resolve=>setTimeout(resolve,10000))]);
      const child=browser.process();if(child&&child.exitCode===null)child.kill('SIGKILL');
    }
    if(server){server.closeAllConnections();server.close();}
    fs.rmSync(profile,{recursive:true,force:true});
  }
}
// A failed launch has no Browser handle to close; ending PID 1 also ends its
// disposable container, so an orphaned Chrome cannot hold the task open.
main().then(()=>process.exit(0)).catch(error=>{console.error(error);process.exit(1);});
