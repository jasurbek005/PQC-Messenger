import { progress, checkChunk } from "./progress.ts"
import assert from "node:assert/strict"
const id = new Uint8Array(32).fill(7)
const max = 104857600
for(const n of [1,16,17,120,200,400,800]) {
  const size = n * 131072
  const frame = progress(id,size,Array.from({length:n},(_,i)=>i))
  assert.equal(frame.length,42+Math.ceil(n/8))
  assert.equal(frame.at(-1),n%8 ? (1 << (n%8))-1 : 255)
}
for(const idx of [[-1],[800],[2,2],[0.5]]) assert.throws(()=>progress(id,max,idx))
for(const size of [0,1.5,max+1]) assert.throws(()=>progress(id,size,[]))
checkChunk(max,799,new Uint8Array(131088))
checkChunk(2097153,16,new Uint8Array(17))
assert.throws(()=>checkChunk(2097153,16,new Uint8Array(18)))
assert.throws(()=>checkChunk(max,800,new Uint8Array(17)))
console.log(Buffer.from(progress(id,max,[0,15,16,799])).toString("hex"))
