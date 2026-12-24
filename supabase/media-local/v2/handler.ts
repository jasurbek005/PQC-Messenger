import { progress, checkChunk } from "./progress.ts";
// Pure Fetch adapter. The gateway owns TLS and trusted source attribution.
const cap = 143360;
const binary = "application/octet-stream";
const encoder = new TextEncoder();
type Result = Record<string, unknown>;
export interface Backend {
  admit(source: string): Promise<boolean>;
  dispatch(g: string, r: string, w: string, op: number, id: Uint8Array, body: Uint8Array): Promise<Result>;
}
function check(ok: unknown): asserts ok {
  if (!ok) throw new Error("invalid result");
}
export function hex(bytes: Uint8Array): string {
  let out = "";
  for (const v of bytes) out += v.toString(16).padStart(2, "0");
  return out;
}
async function digest(value: Uint8Array) {
  return hex(new Uint8Array(await crypto.subtle.digest("SHA-256", new Uint8Array(value))));
}
function unhex(v: unknown, min: number, max = min) {
  check(typeof v === "string" && v.length >= min*2 && v.length <= max*2 &&
    v.length % 2 === 0 && /^[0-9a-f]+$/.test(v));
  const b = new Uint8Array(v.length/2);
  for (let i=0; i<b.length; i++) b[i] = parseInt(v.slice(i*2,i*2+2),16);
  return b;
}
function response(code: number, data?: Uint8Array) {
  const headers = new Headers({"cache-control":"no-store","x-content-type-options":"nosniff"});
  if (code === 429) headers.set("retry-after","60");
  if (code === 405) headers.set("allow","POST");
  if (data) headers.set("content-type",binary);
  return new Response(data ? new Uint8Array(data) : null, {status:code,headers});
}
function number(v: unknown, min: number, max: number): number {
  check(typeof v==="number" && Number.isSafeInteger(v) && v>=min && v<=max);
  return v;
}
function pack(op: number, id: Uint8Array, result: Result) {
  const code = number(result.code,200,599);
  if (code!==200) {
    check([400,401,404,405,409,410,413,415,429,503].includes(code));
    return response(code);
  }
  const out = new Uint8Array(cap);
  const view = new DataView(out.buffer);
  let at=0;
  const add = (b: Uint8Array) => { out.set(b,at); at+=b.length; };
  const short = (v: number) => { view.setUint16(at,v); at+=2; };
  const time = (v: unknown) => { view.setBigUint64(at,BigInt(number(v,1,Number.MAX_SAFE_INTEGER))); at+=8; };
  add(encoder.encode("PQMR")); out[at++]=2; out[at++]=op; add(id);
  if (op===2 || op===14) {
    const items=result.items;
    check(Array.isArray(items) && items.length<=(op===2?1:2));
    out[at++]=items.length;
    for (const item of items) {
      const key=unhex(item.id,32);
      check(key.some(Boolean)); add(key); time(item.expiry);
      if (op===2) add(unhex(item.tag,32));
      else {
        const size=number(item.size,1,104857600);
        check(item.n===Math.ceil(size/131072));
        view.setUint32(at,size); at+=4; short(item.n);
        const m=unhex(item.manifest,66,444); short(m.length); add(m);
      }
    }
  } else if (op===4) {
    out[at++]=result.reply===null?0:1;
    if (result.reply!==null) add(unhex(result.reply,32));
  } else if (op===15) {
    const index=number(result.index,0,799);
    const chunk=unhex(result.chunk,17,131088);
    checkChunk(number(result.size,1,104857600),index,chunk);
    short(index); add(chunk);
  } else if ([10,11,12,13,18].includes(op)) {
    const state=number(result.state,1,7);
    const size=number(result.size,1,104857600);
    const stored=result.stored;
    check(Array.isArray(stored) && stored.length<=800);
    const bits=progress(id,size,stored);
    check((state===2||state===3)===(stored.length>0));
    check(state!==3 || stored.length===Math.ceil(size/131072));
    out[at++]=state; time(result.deadline); add(bits);
    if (state===4) add(unhex(result.proof,82));
    else check(result.proof===null);
  }
  return response(200,out.slice(0,at));
}
class Invalid extends Error {
  status: number;
  constructor(status: number) { super(); this.status=status; }
}
async function read(req: Request, ms: number) {
  const length=req.headers.get("content-length");
  if (length!==null && !/^(0|[1-9][0-9]*)$/.test(length)) throw new Invalid(400);
  if (length!==null && Number(length)>cap) throw new Invalid(413);
  if (!req.body) throw new Invalid(400);
  const reader=req.body.getReader();
  const out=new Uint8Array(cap);
  let at=0, done=false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const deadline=new Promise<never>((_,reject)=>{
    timer=setTimeout(()=>reject(new Invalid(400)),ms);
  });
  try {
    while (true) {
      const part=await Promise.race([reader.read(),deadline]);
      if (part.done) { done=true; break; }
      if (!part.value.length) throw new Invalid(400);
      if (at+part.value.length>cap) throw new Invalid(413);
      out.set(part.value,at); at+=part.value.length;
    }
    if (length!==null && Number(length)!==at) throw new Invalid(400);
    return out.subarray(0,at);
  } finally {
    clearTimeout(timer);
    if (!done) void reader.cancel().catch(()=>{});
    reader.releaseLock();
    if (!done) out.fill(0);
  }
}
function valid(op: number, id: Uint8Array, b: Uint8Array) {
  if (id.some(Boolean)===(op===2||op===14)) return false;
  if ([2,4,12,13,14,17,18].includes(op)) return b.length===0;
  if (op===1) return b.length===40;
  if (op===3) return b.length===32;
  if (op===16) return b.length===82;
  const view=new DataView(b.buffer,b.byteOffset,b.length);
  if (op===15) return b.length===2 && view.getUint16(0)<800;
  if (op===11) return b.length>=19 && b.length<=131090 && view.getUint16(0)<800;
  if (op!==10 || b.length<106 || b.length>484 || !b.subarray(0,32).some(Boolean)) return false;
  const size=view.getUint32(32);
  return size>0 && size<=104857600 && view.getUint16(36)===Math.ceil(size/131072)
    && view.getUint16(38)===b.length-40;
}
export function handler(db: Backend, bodyTimeout=15000) {
  return async (req: Request, trustedSource="unknown"): Promise<Response> => {
    let frame: Uint8Array | undefined;
    try {
      if (!await db.admit(await digest(encoder.encode(trustedSource)))) return response(429);
      if (req.method!=="POST") return response(405);
      const url=new URL(req.url), h=req.headers;
      if (!["/functions/v1/pqc-media-v2/v2","/pqc-media-v2/v2"].includes(url.pathname) ||
          url.href.includes("?") || url.hash || ["cookie","origin","range"].some(k=>h.has(k))) return response(400);
      if (h.get("content-type")?.toLowerCase()!==binary || h.has("content-encoding")) return response(415);
      const auth=h.get("authorization")??"";
      if (!/^Bearer [a-f0-9]{64}$/.test(auth)) return response(401);
      frame=await read(req,bodyTimeout);
      if (frame.length<102 || hex(frame.subarray(0,5))!=="50514d5402") return response(400);
      const op=frame[5], id=frame.slice(70,102), body=frame.slice(102);
      if (!valid(op,id,body)) return response(400);
      const [g,r,w]=await Promise.all([digest(encoder.encode(auth.slice(7))),
        digest(frame.subarray(6,38)),digest(frame.subarray(38,70))]);
      frame.fill(0);
      const result=await db.dispatch(g,r,w,op,id,body);
      if (op===15 && result.code===200) check(result.index===body[0]*256+body[1]);
      return pack(op,id,result);
    } catch(e) {
      return response(e instanceof Invalid?e.status:503);
    } finally {
      frame?.fill(0);
      if (req.body && !req.body.locked && !req.bodyUsed) void req.body.cancel().catch(()=>{});
    }
  };
}
