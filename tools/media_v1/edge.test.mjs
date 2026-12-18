import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {spawnSync} from 'node:child_process';
import {handler,hex} from '../../supabase/media-local/edge/handler.ts';
const path='https://fixture.invalid/functions/v1/pqc-media/v1';
const fill=(n,v=0)=>Buffer.alloc(n,v);
const sha=v=>createHash('sha256').update(v).digest('hex');
const token='a'.repeat(64), id=fill(32,7), zero=fill(32), proof=fill(82,8);
const hdr={'content-type':'application/octet-stream',authorization:'Bearer '+token};
function frame(op,p=fill(0),k=[2,14].includes(op)?zero:id,reverse=[2,3,14,15,16,17].includes(op)){
 return Buffer.concat([Buffer.from('PQMT'),Buffer.from([1,op]),fill(32,reverse?2:1),fill(32,reverse?4:5),k,p]);
}
const request=(body,headers=hdr,url=path)=>new Request(url,{method:'POST',headers,body,duplex:'half'});
const reserve=Buffer.concat([id,Buffer.from('0000000100010042','hex'),fill(66,3)]);
const run=(result={code:200})=>handler({admit:async()=>true,dispatch:async()=>result});
const reject=handler({admit:async()=>true,dispatch:async()=>{throw Error('must not reach backend')}},40);
for(const [name,body,status,headers=hdr,url=path] of [
 ['bad magic',fill(102),400],['short',fill(101),400],['unknown',frame(8),400],
 ['wrong id',frame(13,fill(0),zero),400],['trailing',frame(13,fill(1)),400],
 ['huge',fill(143361),413],['declared',fill(1),413,{...hdr,'content-length':'143361'}],
 ['mismatch',frame(13),400,{...hdr,'content-length':'1'}],
 ['query',frame(13),400,hdr,path+'?q=x'],['cookie',frame(13),400,{...hdr,cookie:'x'}],
 ['origin',frame(13),400,{...hdr,origin:'https://fixture.invalid'}],
 ['auth',frame(13),401,{...hdr,authorization:'Bearer '+token+', Bearer '+token}],
 ['encoding',frame(13),415,{...hdr,'content-encoding':'gzip'}],
 ['wrong type',frame(13),415,{...hdr,'content-type':'text/plain'}],
 ['bad reserve',frame(10,fill(106)),400],['bad index',frame(15,Buffer.from([0,16])),400],
 ['bad proof',frame(16,fill(81)),400]
]) test(name,async()=>{
 const r=await reject(request(body,headers,url));assert.equal(r.status,status);assert.equal(await r.text(),'');
});
test('body timeout',async()=>{
 const stream=new ReadableStream({start(c){c.enqueue(fill(2))}});
 assert.equal((await reject(request(stream))).status,400);
});
test('method',async()=>assert.equal((await reject(new Request(path))).status,405));
test('rate before parsing',async()=>{
 const r=await handler({admit:async()=>false})(new Request(path));
 assert.equal(r.status,429);assert.equal(r.headers.get('retry-after'),'60');
});
test('credential hashes and header',async()=>{
 let values;
 const h=handler({admit:async()=>true,dispatch:async(...a)=>{values=a;return {code:200}}});
 const r=await h(request(frame(3,fill(32,55))));
 assert.equal(r.status,200);assert.deepEqual(values.slice(0,4),[sha(token),sha(fill(32,2)),sha(fill(32,4)),3]);
 assert.equal(hex(values[4]),hex(id));assert.equal(hex(values[5]),hex(fill(32,55)));
 assert.equal(r.headers.get('cache-control'),'no-store');
 assert.equal(hex(new Uint8Array(await r.arrayBuffer())),'50514d520103'+hex(id));
});
test('opaque error',async()=>{
 const r=await reject(request(frame(13)));assert.equal(r.status,503);assert.equal(await r.text(),'');
});
test('invalid proof from backend fails closed',async()=>{
 const r=await run({code:200,state:4,deadline:500,mask:0,proof:null})(request(frame(13)));
 assert.equal(r.status,503);
});
test('largest chunk',async()=>{
 const r=await run({code:200,index:0,chunk:'ab'.repeat(131088)})(request(frame(15,fill(2))));
 assert.equal((await r.arrayBuffer()).byteLength,131128);
});
test('status proof layout',async()=>{
 const r=await run({code:200,state:4,deadline:123,mask:0,proof:hex(proof)})(request(frame(13)));
 const b=Buffer.from(await r.arrayBuffer());assert.equal(b[38],4);assert.equal(b.readBigUInt64BE(39),123n);
 assert.deepEqual(b.subarray(49),proof);
});
test('list record encoding',async()=>{
 const r=await run({code:200,items:[{id:hex(id),expiry:400,size:1,n:1,manifest:'aa'.repeat(66)}]})(request(frame(14)));
 const b=Buffer.from(await r.arrayBuffer());assert.equal(b.length,153);assert.equal(b[38],1);assert.equal(b.readUInt16BE(85),66);
});

// Test fixture only. All dynamic SQL components below are generated hex or numeric opcodes.
if(process.env.PQCM_FIXTURE_SOCKET) test('isolated SQL via role and Fetch',async()=>{
 const socket=process.env.PQCM_FIXTURE_SOCKET;
 assert.match(socket,/^\/tmp\/pqcm14\.[a-zA-Z0-9]{8}$/);
 function query(q){
  const x=spawnSync('psql',['-XAtq','-h',socket,'-U','fixture','-d','postgres','-v','ON_ERROR_STOP=1'],
    {input:'set role pqcm14_edge; select '+q+';',encoding:'utf8'});
  assert.equal(x.status,0,x.stderr);return x.stdout.trim();
 }
 const h=handler({
  admit:async src=>query("pqcm14.admit('"+src+"')")==='t',
  dispatch:async(g,r,w,op,k,p)=>JSON.parse(query(
   "pqcm14.dispatch('"+g+"','"+r+"','"+w+"',"+op+",decode('"+hex(k)+"','hex'),decode('"+hex(p)+"','hex'))"))
 });
 async function call(op,p,expected=200){
  const r=await h(request(frame(op,p)));assert.equal(r.status,expected,'operation '+op);
  return Buffer.from(await r.arrayBuffer()).subarray(38);
 }
 const c=fill(40);c.writeBigUInt64BE(BigInt(Math.floor(Date.now()/1000)+500));
 await call(1,c);assert.equal((await call(2))[0],1);await call(3,id);assert.deepEqual((await call(4)).subarray(1),id);
 assert.equal((await call(10,reserve))[0],1);
 await call(12,undefined,409);
 const chunk=fill(19);await call(11,chunk);await call(12);assert.equal((await call(14))[0],1);
 assert.deepEqual(await call(15,fill(2)),chunk);await call(16,proof);
 assert.deepEqual((await call(13)).subarray(11),proof);await call(18,undefined,409);
});

test('streamed overflow without content-length',async()=>{
 const stream=new ReadableStream({start(c){ c.enqueue(fill(143360)); c.enqueue(fill(1)); c.close(); }});
 assert.equal((await reject(request(stream))).status,413);
});
test('fragmented header accepted',async()=>{
 const data=frame(3,fill(32,1));
 const stream=new ReadableStream({start(c){
  for(let i=0;i<data.length;i+=7) c.enqueue(data.subarray(i,i+7));
  c.close();
 }});
 assert.equal((await run()(request(stream))).status,200);
});
test('combined duplicate content length rejected',async()=>{
 const headers=new Headers(hdr);
 headers.append('content-length','102');headers.append('content-length','102');
 assert.equal((await reject(request(frame(13),headers))).status,400);
});
test('duplicate bearer values rejected',async()=>{
 const headers=new Headers(hdr); headers.append('Authorization',hdr.authorization);
 assert.equal((await reject(request(frame(13),headers))).status,401);
});
test('invalid committed mask fails closed',async()=>{
 const r=await run({code:200,state:3,mask:5,deadline:123,proof:null})(request(frame(13)));
 assert.equal(r.status,503);
});
test('chunk index must match request',async()=>{
 const r=await run({code:200,index:1,chunk:'00'.repeat(17)})(request(frame(15,fill(2))));
 assert.equal(r.status,503);
});
test('no database message in error response',async()=>{
 const h=handler({admit:async()=>true,dispatch:async()=>{throw Error('synthetic-private-text')}});
 const r=await h(request(frame(13)));
 assert.equal(r.status,503);assert.equal(await r.text(),'');assert.equal(r.headers.get('cache-control'),'no-store');
});
