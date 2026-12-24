import { handler } from "./handler.ts"
import assert from "node:assert/strict"
const size=104857600
const id=Buffer.alloc(32,7)
let result:Record<string,unknown>={}
let requests=0
const serve=handler({async admit(){return true},async dispatch(){requests++;return result}})
async function request(op:number,b=Buffer.alloc(0),version=2) {
  const f=Buffer.alloc(102+b.length,1)
  f.write("PQMT"); f[4]=version; f[5]=op; id.copy(f,70); b.copy(f,102)
  return await serve(new Request("https://local.invalid/pqc-media-v2/v2",{
    method:"POST",headers:{"content-type":"application/octet-stream",authorization:"Bearer "+"a".repeat(64)},body:f}))
}
const reserve=Buffer.alloc(106,1)
reserve.writeUInt32BE(size,32); reserve.writeUInt16BE(800,36);reserve.writeUInt16BE(66,38)
result={code:200,state:1,size,stored:[],deadline:1234,proof:null}
assert.equal((await request(10,reserve)).status,200)
reserve.writeUInt32BE(size+1,32)
assert.equal((await request(10,reserve)).status,400)
assert.equal((await request(13,Buffer.alloc(0),1)).status,400)
assert.equal((await request(15,Buffer.from([3,32]))).status,400)
assert.equal(requests,1)
result={...result,state:2,stored:[0,15,16,799]}
const status=Buffer.from(await (await request(13)).arrayBuffer())
assert.equal(status[4],2)
assert.equal(status.subarray(47).toString("hex"),"504d5302070707070707070707070707070707070707070707070707070707070707070706400000032001800100000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000080")
result={...result,state:3}
assert.equal((await request(12)).status,503)
result={...result,stored:Array.from({length:800},(_,i)=>i)}
assert.equal((await request(12)).status,200)
result={...result,state:2,stored:[1,1]}
assert.equal((await request(13)).status,503)
result={code:200,size,index:799,chunk:"ab".repeat(131088)}
const last=Buffer.from([3,31])
const res=await request(15,last)
assert.equal(res.status,200)
assert.equal(Buffer.from(await res.arrayBuffer()).readUInt16BE(38),799)
result={...result,index:31}
assert.equal((await request(15,last)).status,503)
result={...result,index:799,chunk:"ab".repeat(17)}
assert.equal((await request(15,last)).status,503)
console.log("V2 EDGE LOCAL | MOCK BACKEND PASS")
