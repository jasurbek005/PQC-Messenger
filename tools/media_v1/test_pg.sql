-- Synthetic fixtures only. Invoke with check_pg.sh, never in a linked database.
do $$ begin if current_setting('pqcm14.fixture',true) is distinct from 'disposable' then raise exception 'use a disposable cluster'; end if; end $$;
select version();
create role anon;
create role authenticated;
create role service_role;
create schema pqc13;
create table pqc13.access_key(singleton boolean primary key, digest text);
create table pqc13.boxes(reader text primary key,writer text unique not null);
insert into pqc13.access_key values(true,repeat('a',64));
insert into pqc13.boxes values(repeat('1',64),repeat('4',64)),(repeat('2',64),repeat('5',64)),(repeat('3',64),repeat('6',64));
\ir ../../supabase/media-local/001_media.sql
create function fixture_id(i int) returns bytea language sql as $$
 select decode(repeat(lpad(to_hex(i),2,'0'),32),'hex')
$$;
create function reserve_body(sz int default 1) returns bytea language sql as $$
 select fixture_id(7)||int4send(sz)||int2send((((sz-1)/131072)+1)::smallint)||int2send(66::smallint)||decode(repeat('99',66),'hex')
$$;
create function check_request(op int,i int,p bytea default ''::bytea) returns jsonb language sql as $$
 select pqcm14.request(repeat('a',64),repeat(case when op in (2,3,14,15,16,17) then '2' else '1' end,64),
 repeat(case when op in (2,3,14,15,16,17) then '4' else '5' end,64),op,fixture_id(i),p)
$$;
create function expect(j jsonb, code int, label text) returns void language plpgsql as $$
begin
 if (j->>'code')::int is distinct from code then raise exception '%: expected %, got %',label,code,j; end if;
 raise notice 'PASS %',label;
end $$;
do $$
declare
 challenge bytea:=int8send(floor(extract(epoch from clock_timestamp()))::bigint+590)||fixture_id(42);
 chunk0 bytea:=decode('0000'||repeat('aa',17),'hex');
 receipt bytea:=decode(repeat('44',82),'hex');
 j jsonb; role_name text; tab text;
begin
 foreach role_name in array array['anon','authenticated','service_role'] loop
  if has_schema_privilege(role_name,'pqcm14','USAGE') or
    has_function_privilege(role_name,'pqcm14.request(text,text,text,integer,bytea,bytea)','EXECUTE')
    then raise exception 'access leak'; end if;
  foreach tab in array array['support','transfer','chunk','rate'] loop
   if has_table_privilege(role_name,'pqcm14.'||tab,'SELECT,INSERT,UPDATE,DELETE') or
      not (select relrowsecurity from pg_class where oid=('pqcm14.'||tab)::regclass)
    then raise exception 'table access'; end if;
  end loop;
 end loop;
 perform expect(pqcm14.request('bad','','',13,fixture_id(1),''),401,'group');
 perform expect(check_request(10,1,reserve_body()),404,'grant required');
 perform expect(check_request(1,7,challenge),200,'challenge');
 perform expect(check_request(1,7,challenge),200,'repeat challenge');
 perform expect(check_request(1,8,challenge),409,'one pending');
 if jsonb_array_length(check_request(2,0)->'items')<>1 then raise exception 'discover'; end if;
 perform expect(check_request(3,7,fixture_id(12)),200,'reply');
 perform expect(check_request(3,7,fixture_id(13)),409,'reply conflict');
 if check_request(4,7)->>'reply' is distinct from encode(fixture_id(12),'hex') then raise exception 'poll'; end if;
 perform expect(check_request(10,1,reserve_body(2097153)),400,'oversize');
 perform expect(check_request(10,1,reserve_body()),200,'reserve');
 perform expect(check_request(10,1,reserve_body()),200,'retry');
 perform expect(check_request(10,1,reserve_body(2)),409,'conflict');
 perform expect(check_request(12,1),409,'incomplete');
 perform expect(check_request(11,1,chunk0),200,'put');
 perform expect(check_request(11,1,chunk0),200,'duplicate');
 perform expect(check_request(11,1,set_byte(chunk0,3,2)),409,'chunk conflict');
 perform expect(check_request(12,1),200,'commit');
 if jsonb_array_length(check_request(14,0)->'items')<>1 then raise exception 'list'; end if;
 perform expect(pqcm14.request(repeat('a',64),repeat('3',64),repeat('4',64),15,fixture_id(1),decode('0000','hex')),404,'cross route');
 if check_request(15,1,decode('0000','hex'))->>'chunk' is distinct from encode(substr(chunk0,3),'hex') then raise exception 'get'; end if;
 perform expect(check_request(16,1,receipt),200,'complete');
 perform expect(check_request(16,1,receipt),200,'repeat proof');
 perform expect(check_request(16,1,set_byte(receipt,0,1)),409,'proof conflict');
 j:=check_request(13,1);
 if j->>'proof' is distinct from encode(receipt,'hex') or j->>'mask'<>'0' then raise exception 'proof'; end if;
 perform expect(check_request(18,1),409,'terminal conflict');
 perform expect(check_request(10,2,reserve_body(2097152)),200,'max size');
 perform expect(check_request(18,2),200,'cancel');
 perform expect(check_request(10,3,reserve_body()),200,'expiry fixture');
 perform expect(check_request(11,3,chunk0),200,'expiry chunk');
 update pqcm14.transfer set created=created-86401 where tid=fixture_id(3);
 perform expect(check_request(12,3),410,'expiry wins');
 if exists(select 1 from pqcm14.chunk) then raise exception 'orphan'; end if;
 update pqcm14.transfer set created=created-604801,terminal=terminal-604801 where tid=fixture_id(3);
 perform expect(check_request(13,3),404,'retention');
 perform expect(check_request(10,4,reserve_body()),200,'race fixture');
end $$;
