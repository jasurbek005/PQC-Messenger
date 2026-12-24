// Local/staging entry point. Never use the database owner URL.
import postgres from "npm:postgres@3.4.7";
import { handler, hex } from "./handler.ts";
const url = Deno.env.get("PQCM_MEDIA_V2_DATABASE_URL");
if (!url) throw new Error("Missing media role configuration");
const sql = postgres(url, {prepare:false, max:2, connect_timeout:5, idle_timeout:15,
  connection:{statement_timeout: 8000, lock_timeout: 3000}, onnotice:()=>{}});
const run = handler({
  async admit(source) {
    const [row]=await sql`select pqcm14v2.admit(${source}) as ok`;
    return row.ok===true;
  },
  async dispatch(g,r,w,op,id,body) {
    const [row]=await sql`select pqcm14v2.dispatch(${g},${r},${w},${op}::int,
      decode(${hex(id)},'hex'),decode(${hex(body)},'hex')) as result`;
    return row.result;
  }
});
// Until a trusted proxy contract is reviewed, all callers share one source bucket.
Deno.serve((req)=>run(req));
