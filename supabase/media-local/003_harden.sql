-- LOCAL CANDIDATE. After 001 and 002. Install atomically as the disposable owner.
-- Requires membership/ownership review before adaptation to hosted PostgreSQL.
create role pqcm14_worker nologin noinherit nosuperuser nocreatedb nocreaterole noreplication nobypassrls;
create role pqcm14_timer nologin noinherit nosuperuser nocreatedb nocreaterole noreplication nobypassrls;
grant usage on schema pqcm14 to pqcm14_worker,pqcm14_timer;
grant usage on schema pqc13 to pqcm14_worker;
grant select(singleton,digest) on pqc13.access_key to pqcm14_worker;
grant select(reader,writer) on pqc13.boxes to pqcm14_worker;
create policy media_lookup on pqc13.boxes for select to pqcm14_worker using (true);
create policy media_lookup on pqc13.access_key for select to pqcm14_worker using (true);

-- Only the non-login definer may operate on media rows. It cannot alter the
-- tables, write to legacy mail, or run DDL in this schema after installation.
do $$
declare tab text;
begin
 foreach tab in array array['support','transfer','chunk','rate'] loop
  execute format('create policy media_worker on pqcm14.%I for all to pqcm14_worker using (true) with check (true)',tab);
 end loop;
end $$;
grant select,insert,delete on pqcm14.support,pqcm14.transfer,pqcm14.chunk,pqcm14.rate to pqcm14_worker;
grant update(reply) on pqcm14.support to pqcm14_worker;
grant update(state,terminal,manifest,proof) on pqcm14.transfer to pqcm14_worker;
grant update(hits) on pqcm14.rate to pqcm14_worker;
grant execute on function pqcm14.sweep(),pqcm14.consume(text,bigint,integer),
 pqcm14.request(text,text,text,integer,bytea,bytea) to pqcm14_worker;

create function pqcm14.maintenance() returns bigint
language sql security definer set search_path=pg_catalog,pg_temp
as $$ select pqcm14.sweep() $$;
revoke all on function pqcm14.maintenance() from public,anon,authenticated,service_role,pqcm14_edge;
grant execute on function pqcm14.maintenance() to pqcm14_timer;
grant create on schema pqcm14 to pqcm14_worker;
alter function pqcm14.admit(text) set search_path=pg_catalog,pg_temp;
alter function pqcm14.dispatch(text,text,text,integer,bytea,bytea) set search_path=pg_catalog,pg_temp;
alter function pqcm14.admit(text) owner to pqcm14_worker;
alter function pqcm14.dispatch(text,text,text,integer,bytea,bytea) owner to pqcm14_worker;
alter function pqcm14.maintenance() owner to pqcm14_worker;
revoke create on schema pqcm14 from pqcm14_worker;
