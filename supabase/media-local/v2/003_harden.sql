-- LOCAL CANDIDATE. After 001 and 002. Install atomically as the disposable owner.
-- Requires membership/ownership review before adaptation to hosted PostgreSQL.
create role pqcm14v2_worker nologin noinherit nosuperuser nocreatedb nocreaterole noreplication nobypassrls;
create role pqcm14v2_timer nologin noinherit nosuperuser nocreatedb nocreaterole noreplication nobypassrls;
grant usage on schema pqcm14v2 to pqcm14v2_worker,pqcm14v2_timer;
grant usage on schema pqc13 to pqcm14v2_worker;
grant select(singleton,digest) on pqc13.access_key to pqcm14v2_worker;
grant select(reader,writer) on pqc13.boxes to pqcm14v2_worker;
create policy media_v2_lookup on pqc13.boxes for select to pqcm14v2_worker using (true);
create policy media_v2_lookup on pqc13.access_key for select to pqcm14v2_worker using (true);

-- Only the non-login definer may operate on media rows. It cannot alter the
-- tables, write to legacy mail, or run DDL in this schema after installation.
do $$
declare tab text;
begin
 foreach tab in array array['support','transfer','chunk','rate'] loop
  execute format('create policy media_worker on pqcm14v2.%I for all to pqcm14v2_worker using (true) with check (true)',tab);
 end loop;
end $$;
grant select,insert,delete on pqcm14v2.support,pqcm14v2.transfer,pqcm14v2.chunk,pqcm14v2.rate to pqcm14v2_worker;
grant update(reply) on pqcm14v2.support to pqcm14v2_worker;
grant update(state,terminal,manifest,proof) on pqcm14v2.transfer to pqcm14v2_worker;
grant update(hits) on pqcm14v2.rate to pqcm14v2_worker;
grant execute on function pqcm14v2.sweep(),pqcm14v2.consume(text,bigint,integer),
 pqcm14v2.request(text,text,text,integer,bytea,bytea) to pqcm14v2_worker;

create function pqcm14v2.maintenance() returns bigint
language sql security definer set search_path=pg_catalog,pg_temp
as $$ select pqcm14v2.sweep() $$;
revoke all on function pqcm14v2.maintenance() from public,anon,authenticated,service_role,pqcm14v2_edge;
grant execute on function pqcm14v2.maintenance() to pqcm14v2_timer;
grant create on schema pqcm14v2 to pqcm14v2_worker;
alter function pqcm14v2.admit(text) set search_path=pg_catalog,pg_temp;
alter function pqcm14v2.dispatch(text,text,text,integer,bytea,bytea) set search_path=pg_catalog,pg_temp;
alter function pqcm14v2.admit(text) owner to pqcm14v2_worker;
alter function pqcm14v2.dispatch(text,text,text,integer,bytea,bytea) owner to pqcm14v2_worker;
alter function pqcm14v2.maintenance() owner to pqcm14v2_worker;
revoke create on schema pqcm14v2 from pqcm14v2_worker;
