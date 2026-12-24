-- Local candidate only. Owner installs after 001 within a single transaction.
-- The adapter role cannot query tables, execute request directly, or create objects.
create role pqcm14v2_edge nologin noinherit nobypassrls;
grant usage on schema pqcm14v2 to pqcm14v2_edge;

create function pqcm14v2.consume(label text, slot bigint, ceiling integer)
returns boolean language plpgsql security invoker set search_path=pg_catalog as $$
begin
 insert into pqcm14v2.rate as r(bucket,minute,hits)
 values(sha256(convert_to(label,'UTF8')),slot,1)
 on conflict(minute,bucket) do update set hits=r.hits+1 where r.hits<ceiling;
 return found;
end $$;

-- Separate autocommit call before any parsing or body read.
-- Source must be a trusted digest. Never use client forwarding headers.
create function pqcm14v2.admit(source text) returns boolean
language plpgsql security definer set search_path=pg_catalog as $$
declare m bigint;
begin
 if source is null or source !~ '^[0-9a-f]{64}$' then return false; end if;
 perform pg_advisory_xact_lock(14340002);
 m:=floor(extract(epoch from clock_timestamp())/60)::bigint;
 if not pqcm14v2.consume('global',m,600) then return false; end if;
 delete from pqcm14v2.rate where minute<m-1;
 return pqcm14v2.consume('source/'||source,m,180);
end $$;

-- Only the internal adapter supplies hashes. A grant to this role is sensitive.
create function pqcm14v2.dispatch(g text,r text,w text,op integer,k bytea,p bytea)
returns jsonb language plpgsql security definer set search_path=pg_catalog as $$
declare m bigint; actor_ok boolean; peer_ok boolean;
begin
 if g is null or g !~ '^[0-9a-f]{64}$' or
    not exists(select 1 from pqc13.access_key where singleton and digest=g)
 then return '{"code":401}'; end if;
 if r is null or w is null or r !~ '^[0-9a-f]{64}$' or w !~ '^[0-9a-f]{64}$'
 then return '{"code":400}'; end if;
 perform pg_advisory_xact_lock(14340002);
 m:=floor(extract(epoch from clock_timestamp())/60)::bigint;
 -- Only create counters for registered credentials, never arbitrary input.
 if not exists(select 1 from pqc13.boxes where reader=r) or
    not exists(select 1 from pqc13.boxes where writer=w)
 then return '{"code":404}'; end if;
 actor_ok:=pqcm14v2.consume('reader/'||r,m,120);
 peer_ok:=pqcm14v2.consume('writer/'||w,m,120);
 if not actor_ok or not peer_ok then return '{"code":429}'; end if;
 return pqcm14v2.request(g,r,w,op,k,p);
end $$;

revoke all on all functions in schema pqcm14v2 from public,anon,authenticated,service_role,pqcm14v2_edge;
grant execute on function pqcm14v2.admit(text),pqcm14v2.dispatch(text,text,text,integer,bytea,bytea)
 to pqcm14v2_edge;
