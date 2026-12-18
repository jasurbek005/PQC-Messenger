// Authenticated binary WSS relay. Only the function connects to private SQL.
import postgres from "npm:postgres@3.4.7";
const sql = postgres(Deno.env.get("SUPABASE_DB_URL")!, {
  prepare:false, max:2, idle_timeout:10, connect_timeout:6, onnotice:()=>{},
});
const encoder = new TextEncoder();
const hex = (b: Uint8Array) => Array.from(b,x=>x.toString(16).padStart(2,"0")).join("");
const bytes = (s:string) => Uint8Array.from(s.match(/../g) ?? [], x=>parseInt(x,16));
const hash = async (v:string|Uint8Array) => hex(new Uint8Array(await crypto.subtle.digest(
  "SHA-256",typeof v==="string" ? encoder.encode(v) : new Uint8Array(v))));
const ticket = () => hex(crypto.getRandomValues(new Uint8Array(32)));
function valid(ok:unknown): asserts ok { if(!ok) throw new Error("invalid"); }
const sleep = (ms:number) => new Promise<void>(resolve=>setTimeout(resolve,ms));
async function allow(key:string, limit:number) {
  const [row] = await sql`select pqc13.allow_request(${key},${limit}) as ok`;
  return row.ok;
}

async function lookup(ws:WebSocket, data:Uint8Array) {
  valid(data.length===1984 || data.length===1996);
  const pub=data.slice(-1984), key=hex(pub), id=(await hash(pub)).slice(0,12);
  if(data.length===1984) {
    const owner=crypto.randomUUID();
    const rows=await sql`insert into pqc13.waiting as w(id,owner,pub,expires)
      values(${id},${owner},${key},now()+interval '95 seconds')
      on conflict(id) do update set owner=excluded.owner,pub=excluded.pub,
      reply=null,expires=excluded.expires where w.expires<=now() returning id`;
    if(!rows.length){ws.send("BUSY");return;}
    try {
      ws.send("WAIT");
      for(let i=0;i<120 && ws.readyState===1;i++) {
        await sleep(750);
        const [host]=await sql`select reply from pqc13.waiting where id=${id}
          and owner=${owner} and expires>now()`;
        if(!host) return;
        if(host.reply){ws.send(bytes(host.reply));return;}
      }
    } finally {
      await sql`delete from pqc13.waiting where id=${id} and owner=${owner}`;
    }
  } else {
    const target=new TextDecoder().decode(data.slice(0,12));
    valid(/^[0-9a-f]{12}$/.test(target) && id!==target);
    const a=ticket(), b=ticket(), ha=await hash(a), hb=await hash(b);
    const result=await sql.begin(async tx=>{
      const [host]=await tx`update pqc13.waiting set reply=${a+key} where id=${target}
        and expires>now() and reply is null returning pub`;
      if(!host) return null;
      await tx`insert into pqc13.rooms(id,a,b,expires)
        values(${crypto.randomUUID()},${ha},${hb},now()+interval '240 seconds')`;
      return b+host.pub;
    });
    if(result) ws.send(bytes(result)); else ws.send("OFFLINE");
  }
}

async function join(token:string) {
  const [seat]=await sql`update pqc13.rooms set
    joined_a=joined_a or a=${token},joined_b=joined_b or b=${token}
    where expires>now() and ((a=${token} and not joined_a) or (b=${token} and not joined_b))
    returning id,case when a=${token} then 0 else 1 end as side`;
  return seat;
}
async function room(ws:WebSocket,seat:postgres.Row, state:{ready:boolean}) {
  const id=seat.id, other=1-seat.side;
  ws.send("WAIT");
  let seq=1;
  while(ws.readyState===1) {
    if(!state.ready) {
      const [r]=await sql`select joined_a and joined_b as ok from pqc13.rooms
        where id=${id} and expires>now()`;
      valid(r);
      if(r.ok){state.ready=true;ws.send("READY");}
    }
    if(state.ready && seq<=4) {
      const [row]=await sql`select data from pqc13.frames where room=${id}
        and side=${other} and seq=${seq}`;
      if(row){ws.send(bytes(row.data));seq++;}
    }
    if(seq>4) return;
    await sleep(state.ready?280:650);
  }
}

async function mail(data:Uint8Array,state:{reader:string}) {
  const op=data[0], n=data.length, part=(a:number,b?:number)=>hex(data.slice(a,b));
  if(!state.reader) {
    valid(op===1 && n===65);
    const reader=await hash(data.slice(1,33)), writer=part(33);
    valid(reader!==writer);
    await sql.begin(async tx=>{
      await tx`select pg_advisory_xact_lock(131312)`;
      const [prior]=await tx`select writer from pqc13.boxes where reader=${reader}`;
      if(prior){valid(prior.writer===writer);return;}
      const [count]=await tx`select count(*) as n from pqc13.boxes`;
      valid(Number(count.n)<256);
      await tx`insert into pqc13.boxes values(${reader},${writer})`;
    });
    state.reader=reader;
    return "00";
  }
  const reader=state.reader;
  valid(await allow("r"+reader,600));
  if(op===2 && n>=78 && n<=4173) {
    const writer=await hash(data.slice(1,33)), mid=part(33,49), body=part(49);
    const digest=await hash(data.slice(49));
    if(!await allow("w"+writer,120))return "01";
    return await sql.begin(async tx=>{
      const [box]=await tx`select reader from pqc13.boxes where writer=${writer} for update`;
      if(!box)return "02";
      const [prior]=await tx`select digest from pqc13.queue where box=${box.reader} and mid=${mid}`;
      if(prior)return prior.digest===digest?"00":"02";
      const [counts]=await tx`select count(*) filter(where payload is not null) as pending,
        count(*) filter(where created>now()-interval '1 day') as daily
        from pqc13.queue where box=${box.reader}`;
      if(Number(counts.pending)>=100 || Number(counts.daily)>=200)return "01";
      await tx`insert into pqc13.queue(box,mid,payload,digest)
        values(${box.reader},${mid},${body},${digest})`;
      return "00";
    });
  }
  if(op===3 && n===1) {
    const [row]=await sql`select mid,payload from pqc13.queue where box=${reader}
      and payload is not null and created>now()-interval '7 days' order by slot limit 1`;
    return row?"03"+row.mid+row.payload:"00";
  }
  if((op===4 || op===5) && n===78) {
    await sql`update pqc13.queue set payload=null,proof=${part(49)},stage=${op-3}
      where box=${reader} and mid=${part(1,17)} and digest=${part(17,49)}
      and stage<${op-3} and created>now()-interval '7 days'`;
    return "00";
  }
  if(op===6 && n===33) {
    const writer=await hash(data.slice(1));
    const [row]=await sql`select mid,digest,proof from pqc13.queue where box=(
      select reader from pqc13.boxes where writer=${writer})
      and proof is not null and created>now()-interval '7 days' order by slot limit 1`;
    return row?"06"+row.mid+row.digest+row.proof:"00";
  }
  if(op===7 && n===78) {
    const writer=await hash(data.slice(1,33));
    await sql`update pqc13.queue set proof=null where box=(
      select reader from pqc13.boxes where writer=${writer})
      and mid=${part(33,49)} and proof=${part(49)}`;
    return "00";
  }
  throw new Error("invalid");
}

Deno.serve(async req=>{
  const url=new URL(req.url);
  const path=url.pathname.split("/").pop();
  if(req.method!=="GET" || req.headers.get("upgrade")?.toLowerCase()!=="websocket" ||
      req.headers.has("origin") || url.search || !["lookup","pqch","mail"].includes(path??""))
    return new Response(null,{status:404});
  const auth=req.headers.get("authorization")??"";
  if(!/^Bearer [0-9a-f]{64}$/.test(auth))return new Response(null,{status:401});
  try {
    const token=await hash(auth.slice(7));
    const source=(req.headers.get("cf-connecting-ip")??"unknown").slice(0,64);
    if(!await allow("ip"+await hash(source),80) || !await allow("total",300))
      return new Response(null,{status:429});
    const seat=path==="pqch"?await join(token):null;
    if(path==="pqch"){
      if(!seat)return new Response(null,{status:401});
    }else{
      const [access]=await sql`select singleton from pqc13.access_key where digest=${token}`;
      if(!access)return new Response(null,{status:401});
    }
    const {socket:ws,response}=Deno.upgradeWebSocket(req,{idleTimeout:45});
    ws.binaryType="arraybuffer";
    const state={reader:"",ready:false};
    let seq=0, queued=0, done=false;
    const close=(code=1008)=>{
      done=true;
      if(ws.readyState===1)ws.close(code);
    };
    const lifetime=setTimeout(()=>close(1001),125000);
    const initial=setTimeout(()=>{if(!seq && !seat)close();},10000);
    ws.onclose=()=>{done=true;clearTimeout(lifetime);clearTimeout(initial);};
    ws.onerror=()=>close(1011);
    ws.onopen=()=>{
      if(seat)room(ws,seat,state).catch(()=>close(1011));
    };
    let chain=Promise.resolve();
    ws.onmessage=({data})=>{
      if(done || !(data instanceof ArrayBuffer) || data.byteLength>8601 || ++queued>5) {
        close();return;
      }
      const raw=new Uint8Array(data);
      chain=chain.then(async()=>{
        if(done)return;
        seq++;
        if(path==="lookup"){
          valid(seq===1);
          await lookup(ws,raw);
          close(1000);
        }else if(path==="pqch"){
          valid(seat && state.ready && seq<=4);
          const tag=hex(raw.slice(0,5));
          if(seq<=2) {
            valid(tag==="5051434801" && [0,8601,4601,76,76][raw[5]]===raw.length &&
              (seq===1 ? [1,2] : [3,4]).includes(raw[5]));
          } else {
            valid(tag==="5051434d01" && raw.length===(seq===3?132:69));
          }
          await sql`insert into pqc13.frames(room,side,seq,data)
             values(${seat.id},${seat.side},${seq},${hex(raw)})`;
        }else{
          valid(raw.length<=4173);
          const result=await mail(raw,state);
          if(!done)ws.send(bytes(result));
        }
      }).catch(()=>close()).finally(()=>{queued--;});
    };
    return response;
  } catch {
    return new Response(null,{status:503});
  }
});
