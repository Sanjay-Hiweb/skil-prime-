/* Fixed, offline Three.js template. Input text is rendered as text, never JS. */
const path = require('node:path');
const fs = require('node:fs');
const http = require('node:http');
const { chromium } = require('playwright');
const specFile = path.resolve(process.argv[2]);
const spec = JSON.parse(fs.readFileSync(specFile, 'utf8'));
const out = path.dirname(specFile);
const entry = require.resolve('three');
const build = path.dirname(entry);
const pageHtml = `<!doctype html><meta charset=utf-8><style>
*{box-sizing:border-box}body{margin:0;background:#0a1020;overflow:hidden;color:#f5f7ff;font-family:system-ui,sans-serif}canvas{display:block}#copy{position:absolute;bottom:9%;left:8%;right:8%;font-weight:700;overflow-wrap:anywhere;text-shadow:0 3px 12px #000;line-height:1.1}#brand{position:absolute;top:5%;left:8%;font-weight:700;letter-spacing:.16em}#line{position:absolute;height:3px;left:8%;bottom:5%;max-width:84%}
</style><div id=brand></div><div id=copy></div><div id=line></div><script type=module>
import * as THREE from '/three.module.js';
let world, camera, renderer, ring, swarm, root, light, config;
window.setup = (s) => {
  config=s;
  world=new THREE.Scene();world.background=new THREE.Color(0x101929);
  world.fog=new THREE.FogExp2(0x101929,.035);
  camera=new THREE.PerspectiveCamera(45,s.width/s.height,.1,70);
  const r=Math.min(1,s.width/s.height);camera.position.set(0,0,7/r);camera.lookAt(0,0,0);
  renderer=new THREE.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});
  renderer.setSize(s.width,s.height,false);document.body.prepend(renderer.domElement);
  root=new THREE.Group();root.position.y=.5;world.add(root);
  const mat=new THREE.MeshStandardMaterial({color:s.accent,metalness:.42,roughness:.24});
  ring=new THREE.Mesh(new THREE.TorusKnotGeometry(1.2,.36,128,24),mat);root.add(ring);
  const shell=new THREE.Mesh(new THREE.IcosahedronGeometry(2.05,1),new THREE.MeshBasicMaterial({color:s.accent,wireframe:true,transparent:true,opacity:.29}));root.add(shell);
  swarm=new THREE.Group();world.add(swarm);
  const geo=new THREE.SphereGeometry(.02,8,8), dots=new THREE.MeshBasicMaterial({color:0x88b7ff});
  for(let i=0;i<110;i++){const a=i*2.399963,b=(i*1597%109)/109,z=1-2*b,r=Math.sqrt(1-z*z),m=new THREE.Mesh(geo,dots);m.position.set(Math.cos(a)*r*3.25,Math.sin(a)*r*3.25,z*3.25);swarm.add(m);}
  light=new THREE.DirectionalLight(0xffffff,3);light.position.set(4,4,7);world.add(light);
  const fill=new THREE.DirectionalLight(0x618dff,4);fill.position.set(-4,1,-3);world.add(fill,new THREE.AmbientLight(0xffffff,.45));
  document.querySelector('#brand').textContent=s.brand;document.querySelector('#brand').style.fontSize=Math.max(10,Math.min(s.width,s.height)*.035)+'px';
  const text=document.querySelector('#copy');text.textContent=s.text;let size=Math.round(Math.min(s.width,s.height)*.105);text.style.fontSize=size+'px';while(text.clientHeight>s.height*.32 && size>10)text.style.fontSize=--size+'px';
  document.querySelector('#line').style.background=s.accent;
};
window.frame = (i) => {const t=i/Math.max(1,config.frames-1);root.rotation.set(.1+t*.8,.2+t*1.8,-.3+t*.35);swarm.rotation.y=t*.4;ring.rotation.x=.25+t*.35;document.querySelector('#line').style.width=(84*t)+'%';renderer.render(world,camera);};
</script>`;
(async()=>{
 const server=http.createServer((req,res)=>{
   if(req.url==='/'){res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'});return res.end(pageHtml);}
   if(/^\/three\.(module|core)\.js$/.test(req.url)){res.writeHead(200,{'Content-Type':'text/javascript'});return fs.createReadStream(path.join(build,req.url.slice(1))).pipe(res);}
   res.writeHead(404);res.end();
 });
 await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve)});
 const host='http://127.0.0.1:'+server.address().port;
 let browser;
 try{
  const browserPath=process.env.REELWEAVE_CHROMIUM;
  browser=await chromium.launch({...(browserPath?{executablePath:browserPath}:{}),args:['--enable-webgl','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
  const page=await browser.newPage({viewport:{width:spec.width,height:spec.height},deviceScaleFactor:1});
  await page.route('**/*',route=>route.request().url().startsWith(host+'/')?route.continue():route.abort());
  await page.goto(host+'/');await page.waitForFunction(()=>typeof window.setup==='function');
  await page.evaluate(s=>window.setup(s),spec);
  for(let i=0;i<spec.frames;i++){
   await page.evaluate(i=>window.frame(i),i);
   await page.screenshot({path:path.join(out,'f'+String(i+1).padStart(4,'0')+'.png'),animations:'disabled'});
  }
 } finally {if(browser)await browser.close();await new Promise(r=>server.close(r));}
})().catch(err=>{console.error('Three.js renderer:',err.message);process.exitCode=1;});
