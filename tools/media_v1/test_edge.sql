do $$ begin if current_setting('pqcm14.fixture',true) is distinct from 'disposable' then raise exception 'fixture required'; end if; end $$;
begin;
\ir ../../supabase/media-local/002_edge.sql
commit;
-- Only the two NEW routes use the byte fixtures from edge.test.mjs.
update pqc13.access_key set digest=encode(sha256(convert_to(repeat('a',64),'UTF8')),'hex');
insert into pqc13.boxes values
 (encode(sha256(fixture_id(1)),'hex'),encode(sha256(fixture_id(4)),'hex')),
 (encode(sha256(fixture_id(2)),'hex'),encode(sha256(fixture_id(5)),'hex'));
do $$
declare who text; tab text;
begin
 foreach who in array array['anon','authenticated','service_role','pqcm14_edge'] loop
  if has_function_privilege(who,'pqcm14.request(text,text,text,integer,bytea,bytea)','EXECUTE')
   or has_function_privilege(who,'pqcm14.sweep()','EXECUTE')
   or has_function_privilege(who,'pqcm14.consume(text,bigint,integer)','EXECUTE')
   then raise exception 'direct access'; end if;
  if who<>'pqcm14_edge' and (has_function_privilege(who,'pqcm14.admit(text)','EXECUTE')
    or has_function_privilege(who,'pqcm14.dispatch(text,text,text,integer,bytea,bytea)','EXECUTE'))
   then raise exception 'entry access'; end if;
  foreach tab in array array['support','transfer','chunk','rate'] loop
   if has_table_privilege(who,'pqcm14.'||tab,'SELECT,INSERT,UPDATE,DELETE') then raise exception 'table leak'; end if;
  end loop;
 end loop;
end $$;
begin;
set local role pqcm14_edge;
do $$
declare m bigint:=floor(extract(epoch from clock_timestamp())/60)::bigint; g text:=encode(sha256(convert_to(repeat('a',64),'UTF8')),'hex');
 j jsonb;
begin
 if pqcm14.admit(null) then raise exception 'null source'; end if;
 for i in 1..180 loop
  if not pqcm14.admit(repeat('1',64)) then raise exception 'source blocked early'; end if;
 end loop;
 if pqcm14.admit(repeat('1',64)) then raise exception 'source limit'; end if;
 for i in 182..600 loop
  if not pqcm14.admit(encode(sha256(int4send(i)),'hex')) then raise exception 'global blocked early'; end if;
 end loop;
 if pqcm14.admit(repeat('2',64)) then raise exception 'global limit'; end if;
 for i in 1..121 loop
  j:=pqcm14.dispatch(g,repeat('1',64),repeat('5',64),13,decode(repeat('01',32),'hex'),'');
  if (j->>'code')::int <> (case when i<=120 then 200 else 429 end) then raise exception 'actor limit %',i; end if;
 end loop;
 if floor(extract(epoch from clock_timestamp())/60)::bigint<>m then raise exception 'minute boundary, retry'; end if;
end $$;
rollback;
