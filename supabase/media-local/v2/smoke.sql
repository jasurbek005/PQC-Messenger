\set ON_ERROR_STOP on
begin;
create role anon;
create role authenticated;
create role service_role;
create schema pqc13;
create table pqc13.boxes(reader text primary key,writer text unique);
create table pqc13.access_key(singleton boolean,digest text);
insert into pqc13.boxes values(repeat('a',64),repeat('b',64)),(repeat('c',64),repeat('d',64));
insert into pqc13.access_key values(true,repeat('e',64));
\ir 001_media.sql
\ir 002_edge.sql
\ir 003_harden.sql
insert into pqcm14v2.support values(repeat('a',64),repeat('c',64),decode(repeat('01',32),'hex'),
 floor(extract(epoch from now()))::bigint,floor(extract(epoch from now()))::bigint+600,
 decode(repeat('02',32),'hex'),decode(repeat('03',32),'hex'));
set local role pqcm14v2_edge;
do $$
declare
 g text:=repeat('e',64); r text:=repeat('a',64); w text:=repeat('d',64);
 k bytea:=decode(repeat('07',32),'hex'); p bytea; x jsonb;
begin
 p:=decode(repeat('01',32)||'0640000003200042'||repeat('ab',66),'hex');
 x:=pqcm14v2.dispatch(g,r,w,10,k,p);
 if x->>'state' is distinct from '1' then raise exception 'reserve %',x; end if;
 p:=decode('031f'||repeat('ff',131088),'hex');
 x:=pqcm14v2.dispatch(g,r,w,11,k,p);
 if x->'stored' is distinct from '[799]'::jsonb then raise exception 'last %',x; end if;
 x:=pqcm14v2.dispatch(g,r,w,12,k,''::bytea);
 if x->>'code' is distinct from '409' then raise exception 'incomplete %',x; end if;
 x:=pqcm14v2.dispatch(g,r,w,18,k,''::bytea);
 if x->>'state' is distinct from '6' then raise exception 'cancel %',x; end if;
 k:=decode(repeat('08',32),'hex');
 p:=decode(repeat('01',32)||'0000000100010042'||repeat('ab',66),'hex');
 x:=pqcm14v2.dispatch(g,r,w,10,k,p);
 if x->>'state' is distinct from '1' then raise exception 'second %',x; end if;
 x:=pqcm14v2.dispatch(g,r,w,11,k,decode('0000'||repeat('aa',17),'hex'));
 if x->>'state' is distinct from '2' then raise exception 'put %',x; end if;
 x:=pqcm14v2.dispatch(g,r,w,12,k,''::bytea);
 if x->>'state' is distinct from '3' then raise exception 'commit %',x; end if;
 x:=pqcm14v2.dispatch(g,repeat('c',64),repeat('b',64),15,k,decode('0000','hex'));
 if x->>'chunk' is distinct from repeat('aa',17) then raise exception 'read %',x; end if;
end $$;
rollback;
