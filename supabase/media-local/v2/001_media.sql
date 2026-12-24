-- C4-A candidate. Run only in a disposable cluster with mock pqc13 tables.
-- Caller supplies one READ COMMITTED transaction. No grants to a runtime yet.
create schema pqcm14v2;
revoke all on schema pqcm14v2 from public, anon, authenticated, service_role;
alter default privileges in schema pqcm14v2 revoke execute on functions from public;

create domain pqcm14v2.ident as bytea check (octet_length(value)=32 and value<>decode(repeat('00',32),'hex'));
create table pqcm14v2.support (
 src text not null references pqc13.boxes(reader),
 dst text not null references pqc13.boxes(reader),
 q pqcm14v2.ident not null, created bigint not null, expires bigint not null,
 challenge bytea not null check(octet_length(challenge)=32),
 reply bytea check(octet_length(reply)=32),
 primary key(src,dst,q), check(src<>dst), check(expires>created and expires<=created+600)
);
create index support_daily on pqcm14v2.support(dst,created);
create index support_expiry on pqcm14v2.support(expires);
create table pqcm14v2.transfer (
 src text not null references pqc13.boxes(reader),
 dst text not null references pqc13.boxes(reader),
 tid pqcm14v2.ident not null, reservation bytea not null check(octet_length(reservation)=32),
 bytes integer not null check(bytes between 1 and 104857600),
 n integer generated always as ((bytes-1)/131072+1) stored,
 manifest bytea check(octet_length(manifest) between 66 and 444),
 created bigint not null, terminal bigint, state integer not null default 1 check(state between 1 and 7),
 proof bytea check(octet_length(proof)=82),
 primary key(src,dst,tid), check(src<>dst),
 check((state<4)=(manifest is not null)), check((state<4)=(terminal is null)),
 check((state=4)=(proof is not null)), check(terminal between created and created+86400)
);
create index transfer_daily on pqcm14v2.transfer(dst,created);
create index transfer_inbox on pqcm14v2.transfer(dst,src,created,tid) where state=3;
create index transfer_terminal on pqcm14v2.transfer(terminal) where terminal is not null;
create table pqcm14v2.chunk (
 src text not null, dst text not null, tid pqcm14v2.ident not null,
 idx integer not null check(idx between 0 and 799),
 body bytea not null check(octet_length(body) between 17 and 131088),
 primary key(src,dst,tid,idx),
 foreign key(src,dst,tid) references pqcm14v2.transfer(src,dst,tid) on delete cascade
);
create table pqcm14v2.rate (
 bucket bytea not null check(octet_length(bucket)=32),
 minute bigint not null, hits integer not null check(hits between 1 and 600),
 primary key(minute,bucket)
);
do $$
declare tab text;
begin
 foreach tab in array array['support','transfer','chunk','rate'] loop
  execute format('alter table pqcm14v2.%I enable row level security',tab);
 end loop;
end $$;
revoke all on all tables in schema pqcm14v2 from public,anon,authenticated,service_role;

-- Logical expiry on every call. C4-B must also schedule autonomous cleanup.
create function pqcm14v2.sweep() returns bigint language plpgsql security invoker
set search_path=pg_catalog as $$
declare t bigint;
begin
 if current_setting('transaction_isolation') <> 'read committed' then raise exception 'isolation'; end if;
 perform pg_advisory_xact_lock(14340002);
 t:=floor(extract(epoch from clock_timestamp()))::bigint;
 delete from pqcm14v2.chunk c using pqcm14v2.transfer f
 where (c.src,c.dst,c.tid)=(f.src,f.dst,f.tid) and f.state<4 and f.created+86400<=t;
 update pqcm14v2.transfer set state=7, terminal=created+86400, manifest=null
 where state<4 and created+86400<=t;
 delete from pqcm14v2.transfer where terminal<=t-604800;
 delete from pqcm14v2.support where expires<=t-604800;
 delete from pqcm14v2.rate where minute<t/60-1;
 return t;
end $$;

-- Inputs are lowercase SHA-256 hex digests computed by a trusted adapter.
-- Never accept a client-supplied digest as a substitute for the raw credential.
-- Payload is the exact binary body after the 102-byte C3-C header.
create function pqcm14v2.request(g text, r text, w text, op integer, k bytea, p bytea)
returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare
 a text; b text; s text; d text; t bigint; day0 bigint;
 u pqcm14v2.support%rowtype; f pqcm14v2.transfer%rowtype;
 z bigint; sz bigint; ix integer; cnt integer; ml integer; stored integer[];
 oldbody bytea; target integer; qid bytea; entries jsonb;
begin
 if g is null or not exists(select 1 from pqc13.access_key where singleton and digest=g)
 then return '{"code":401}'; end if;
 if op is null or op not in (1,2,3,4,10,11,12,13,14,15,16,17,18)
 or k is null or octet_length(k)<>32 or p is null
 or ((op in (2,14))<>(k=decode(repeat('00',32),'hex')))
 then return '{"code":400}'; end if;
 if octet_length(p)>143258 then return '{"code":413}'; end if;
 if (op in (2,4,12,13,14,17,18) and octet_length(p)<>0)
 or (op=1 and octet_length(p)<>40) or (op=3 and octet_length(p)<>32)
 or (op=10 and octet_length(p) not between 106 and 484)
 or (op=11 and octet_length(p) not between 19 and 131090)
 or (op=15 and octet_length(p)<>2) or (op=16 and octet_length(p)<>82)
 then return '{"code":400}'; end if;
 t:=pqcm14v2.sweep(); day0:=t-t%86400;
 select reader into a from pqc13.boxes where reader=r;
 select reader into b from pqc13.boxes where writer=w;
 if a is null or b is null or a=b then return '{"code":404}'; end if;
 if op in (2,3,14,15,16,17) then s:=b; d:=a; else s:=a; d:=b; end if;

 if op=2 then
  select * into u from pqcm14v2.support where src=s and dst=d and expires>t and reply is null
   order by expires,q limit 1;
  if not found then return '{"code":200,"items":[]}'; end if;
  return jsonb_build_object('code',200,'items',jsonb_build_array(jsonb_build_object(
   'id',encode(u.q,'hex'),'expiry',u.expires,'tag',encode(u.challenge,'hex'))));
 elsif op in (1,3,4) then
  select * into u from pqcm14v2.support where src=s and dst=d and q=k;
  if u.q is not null and u.expires<=t then return '{"code":410}'; end if;
  if op=1 then
   if get_byte(p,0)>0 then return '{"code":400}'; end if;
   z:=0;
   for j in 0..7 loop z:=z*256+get_byte(p,j); end loop;
   if u.q is not null then
    if u.expires<>z or u.challenge<>substr(p,9) then return '{"code":409}'; end if;
    return '{"code":200}';
   end if;
   if z<=t or z>t+600 then return '{"code":400}'; end if;
   if exists(select 1 from pqcm14v2.support where src=s and dst=d and expires>t and reply is null)
   then return '{"code":409}'; end if;
   if (select count(*) from pqcm14v2.support where created>=day0)>=256 or
      (select count(*) from pqcm14v2.support where dst=d and created>=day0)>=8
   then return '{"code":429}'; end if;
   insert into pqcm14v2.support(src,dst,q,created,expires,challenge) values(s,d,k,t,z,substr(p,9));
   return '{"code":200}';
  end if;
  if u.q is null then return '{"code":404}'; end if;
  if op=3 then
   if u.reply is not null and u.reply<>p then return '{"code":409}'; end if;
   update pqcm14v2.support set reply=p where src=s and dst=d and q=k and reply is null;
   return '{"code":200}';
  end if;
  return jsonb_build_object('code',200,'reply',encode(u.reply,'hex'));
 elsif op=14 then
  select jsonb_agg(jsonb_build_object('id',encode(tid,'hex'),'expiry',created+86400,
   'size',bytes,'n',n,'manifest',encode(manifest,'hex')) order by created,tid)
  into entries from pqcm14v2.transfer where src=s and dst=d and state=3;
  return jsonb_build_object('code',200,'items',coalesce(entries,'[]'::jsonb));
 end if;

 select * into f from pqcm14v2.transfer where src=s and dst=d and tid=k;
 if op=10 then
  qid:=substr(p,1,32);
  sz:=0;
  for j in 32..35 loop sz:=sz*256+get_byte(p,j); end loop;
  cnt:=get_byte(p,36)*256+get_byte(p,37); ml:=get_byte(p,38)*256+get_byte(p,39);
  if qid=decode(repeat('00',32),'hex') or sz not between 1 and 104857600
    or cnt<>(sz-1)/131072+1 or ml<>octet_length(p)-40 then return '{"code":400}'; end if;
  if f.tid is not null then
   if f.reservation<>sha256(p) then return '{"code":409}'; end if;
  else
   if not exists(select 1 from pqcm14v2.support where src=s and dst=d and q=qid
      and reply is not null and expires+604200>t) then return '{"code":404}'; end if;
   if (select count(*) from pqcm14v2.transfer)>=2048
      or (select count(*) from pqcm14v2.transfer where dst=d)>=256
      or (select count(*) from pqcm14v2.transfer where dst=d and created>=day0)>=8
      or (select count(*) from pqcm14v2.transfer where state<4)>=8
      or (select count(*) from pqcm14v2.transfer where state<4 and dst=d)>=2
      or (select coalesce(sum(bytes),0) from pqcm14v2.transfer where state<4)+sz>134217728
      or (select coalesce(sum(bytes),0) from pqcm14v2.transfer where state<4 and dst=d)+sz>104857600
   then return '{"code":429}'; end if;
   insert into pqcm14v2.transfer(src,dst,tid,reservation,bytes,manifest,created)
    values(s,d,k,sha256(p),sz::integer,substr(p,41),t);
  end if;
 elsif f.tid is null then return '{"code":404}';
 elsif op=13 then null;
 elsif f.state=7 then return '{"code":410}';
 elsif op in (11,15) then
  ix:=get_byte(p,0)*256+get_byte(p,1);
  if ix>=f.n then return '{"code":400}'; end if;
  select body into oldbody from pqcm14v2.chunk where src=s and dst=d and tid=k and idx=ix;
  if op=15 then
   if f.state<>3 or oldbody is null then return '{"code":409}'; end if;
   return jsonb_build_object('code',200,'size',f.bytes,'index',ix,'chunk',encode(oldbody,'hex'));
  end if;
  if octet_length(p)<>18+least(131072,f.bytes-ix*131072) then return '{"code":400}'; end if;
  if oldbody is not null then
   if oldbody<>substr(p,3) then return '{"code":409}'; end if;
  elsif f.state in (1,2) then
   insert into pqcm14v2.chunk values(s,d,k,ix,substr(p,3));
   update pqcm14v2.transfer set state=2 where src=s and dst=d and tid=k;
  else return '{"code":409}'; end if;
 elsif op=12 then
  if f.state=2 and (select count(*) from pqcm14v2.chunk where src=s and dst=d and tid=k)=f.n then
   update pqcm14v2.transfer set state=3 where src=s and dst=d and tid=k;
  elsif f.state not in (3,4) then return '{"code":409}'; end if;
 elsif op in (16,17,18) then
  target:=case op when 16 then 4 when 17 then 5 else 6 end;
  if f.state=target then
   if op=16 and f.proof<>p then return '{"code":409}'; end if;
  elsif f.state=3 or (op=18 and f.state in (1,2)) then
   delete from pqcm14v2.chunk where src=s and dst=d and tid=k;
   update pqcm14v2.transfer set state=target,terminal=t,manifest=null,
    proof=case when op=16 then p end where src=s and dst=d and tid=k;
  else return '{"code":409}'; end if;
  if op<>18 then return '{"code":200}'; end if;
 end if;
 select * into strict f from pqcm14v2.transfer where src=s and dst=d and tid=k;
 select coalesce(array_agg(idx order by idx),array[]::integer[]) into stored from pqcm14v2.chunk where src=s and dst=d and tid=k;
 return jsonb_build_object('code',200,'state',f.state,'size',f.bytes,'stored',stored,
  'deadline',coalesce(f.terminal+604800,f.created+86400),'proof',encode(f.proof,'hex'));
end $$;
revoke all on all functions in schema pqcm14v2 from public,anon,authenticated,service_role;
