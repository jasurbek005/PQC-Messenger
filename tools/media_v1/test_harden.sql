do $$ begin if current_setting('pqcm14.fixture',true) is distinct from 'disposable' then raise exception 'fixture required'; end if; end $$;
begin;
-- Match the real v13 RLS posture in the isolated cluster.
alter table pqc13.access_key enable row level security;
alter table pqc13.boxes enable row level security;
\ir ../../supabase/media-local/003_harden.sql
commit;

do $$
declare role_name text; tab text;
begin
 if exists(select 1 from pg_roles where rolname in ('pqcm14_worker','pqcm14_timer','pqcm14_edge')
    and (rolsuper or rolbypassrls or rolcanlogin or rolcreatedb or rolcreaterole or rolreplication))
 then raise exception 'role attributes'; end if;
 if (select count(*) from pg_proc where pronamespace='pqcm14'::regnamespace and prosecdef
     and proowner='pqcm14_worker'::regrole and proconfig @> array['search_path=pg_catalog, pg_temp'])<>3
 then raise exception 'definer security'; end if;
 if has_schema_privilege('pqcm14_worker','pqcm14','CREATE') or
    has_table_privilege('pqcm14_worker','pqcm14.chunk','UPDATE') or
    has_column_privilege('pqcm14_worker','pqcm14.transfer','bytes','UPDATE')
 then raise exception 'worker can rewrite immutable data'; end if;
 foreach tab in array array['access_key','boxes'] loop
  if has_table_privilege('pqcm14_worker','pqc13.'||tab,'UPDATE,INSERT,DELETE,TRUNCATE')
  then raise exception 'legacy write access'; end if;
 end loop;
 foreach role_name in array array['anon','authenticated','service_role','pqcm14_edge','pqcm14_timer'] loop
  if pg_has_role(role_name,'pqcm14_worker','MEMBER') or
     has_function_privilege(role_name,'pqcm14.maintenance()','EXECUTE')<>(role_name='pqcm14_timer') or
     has_function_privilege(role_name,'pqcm14.admit(text)','EXECUTE')<>(role_name='pqcm14_edge') or
     has_function_privilege(role_name,'pqcm14.dispatch(text,text,text,integer,bytea,bytea)','EXECUTE')<>(role_name='pqcm14_edge') or
     has_function_privilege(role_name,'pqcm14.sweep()','EXECUTE')
  then raise exception 'role separation %',role_name; end if;
  foreach tab in array array['support','transfer','chunk','rate'] loop
   if has_table_privilege(role_name,'pqcm14.'||tab,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE')
   then raise exception 'table access %',tab; end if;
  end loop;
 end loop;
 raise notice 'C4C PASS role isolation and grants';
end $$;

-- Separate fixtures, plus a fresh row that maintenance must preserve.
begin;
insert into pqcm14.transfer(src,dst,tid,reservation,bytes,manifest,created,state)
select repeat('3',64),repeat('1',64),fixture_id(i),fixture_id(45),1,
 decode(repeat('ff',66),'hex'),floor(extract(epoch from clock_timestamp()))::bigint-age,3
from (values (61,86401),(62,0),(63,700000)) as fixtures(i,age);
insert into pqcm14.chunk select src,dst,tid,0,decode(repeat('ee',17),'hex')
 from pqcm14.transfer where src=repeat('3',64) and dst=repeat('1',64);
insert into pqcm14.rate values(fixture_id(61),1,1);
insert into pqcm14.support values(repeat('3',64),repeat('1',64),fixture_id(62),1,500,fixture_id(12),null);
set local role pqcm14_timer;
select pqcm14.maintenance();
select pqcm14.maintenance();
reset role;
do $$
begin
 if not exists(select 1 from pqcm14.transfer where tid=fixture_id(61) and state=7 and
    manifest is null and terminal=created+86400) or
    exists(select 1 from pqcm14.chunk where tid in (fixture_id(61),fixture_id(63))) or
    exists(select 1 from pqcm14.transfer where tid=fixture_id(63)) or
    exists(select 1 from pqcm14.rate where minute=1) or
    exists(select 1 from pqcm14.support where q=fixture_id(62)) or
    not exists(select 1 from pqcm14.chunk where tid=fixture_id(62))
 then raise exception 'idle cleanup'; end if;
 raise notice 'C4C PASS idempotent idle cleanup and retention';
end $$;
rollback;

begin;
set local role pqcm14_edge;
do $$
declare g text:=encode(sha256(convert_to(repeat('a',64),'UTF8')),'hex');
 r text:=repeat('1',64); w text:=repeat('5',64);
 k bytea:=decode(repeat('01',32),'hex'); v jsonb;
begin
 begin perform pqcm14.maintenance(); raise exception 'edge ran cleanup';
 exception when insufficient_privilege then null; end;
 begin perform 1 from pqcm14.transfer; raise exception 'edge read transfer';
 exception when insufficient_privilege then null; end;
 if not pqcm14.admit(repeat('c',64)) then raise exception 'admission'; end if;
 v:=pqcm14.dispatch(g,r,w,13,k,'');
 if v->>'state' is distinct from '4' then raise exception 'RLS lookup failed %',v; end if;
 if pqcm14.dispatch(repeat('0',64),r,w,13,k,'')->>'code' is distinct from '401'
 or pqcm14.dispatch(g,repeat('3',64),w,13,k,'')->>'code' is distinct from '404'
 then raise exception 'group or route bypass'; end if;
 raise notice 'C4C PASS restricted dispatch and denied direct access';
end $$;
rollback;

-- Exercise writes after owner reduction, without consuming the Fetch fixtures.
begin;
set local role pqcm14_edge;
do $$
declare
 g text:=encode(sha256(convert_to(repeat('a',64),'UTF8')),'hex');
 a text:=repeat('2',64); b text:=repeat('3',64); aw text:=repeat('5',64); bw text:=repeat('6',64);
 q bytea:=decode(repeat('73',32),'hex'); k bytea:=decode(repeat('75',32),'hex');
 c bytea:=int8send(floor(extract(epoch from clock_timestamp()))::bigint+590)||q;
 m bytea:=q||int4send(1)||int2send(1::smallint)||int2send(66::smallint)||decode(repeat('99',66),'hex');
begin
 -- Use a fresh destination, since C4-A leaves two quota fixtures on reader 2.
 if pqcm14.dispatch(g,a,bw,1,q,c)->>'code' is distinct from '200' then raise exception 'challenge'; end if;
 if pqcm14.dispatch(g,b,aw,3,q,k)->>'code' is distinct from '200' then raise exception 'reply'; end if;
 if pqcm14.dispatch(g,a,bw,10,k,m)->>'state' is distinct from '1' then raise exception 'reserve'; end if;
 if pqcm14.dispatch(g,a,bw,11,k,decode(repeat('00',19),'hex'))->>'state' is distinct from '2' then raise exception 'put'; end if;
 if pqcm14.dispatch(g,a,bw,12,k,'')->>'state' is distinct from '3' then raise exception 'commit'; end if;
 if pqcm14.dispatch(g,b,aw,16,k,decode(repeat('ab',82),'hex'))->>'code' is distinct from '200' then raise exception 'receipt'; end if;
 if pqcm14.dispatch(g,a,bw,13,k,'')->>'state' is distinct from '4' then raise exception 'status'; end if;
 raise notice 'C4C PASS complete lifecycle as edge role';
end $$;
rollback;
