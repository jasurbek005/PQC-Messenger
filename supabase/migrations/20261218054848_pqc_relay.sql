create extension if not exists pgcrypto with schema extensions;
-- Dedicated private project. No tables or callable functions in public.
create schema pqc13;
revoke all on schema pqc13 from public, anon, authenticated;
create table pqc13.access_key (singleton boolean primary key check(singleton), digest text not null);
create table pqc13.limits (bucket text primary key, minute bigint not null, n integer not null);
create table pqc13.waiting (
 id text primary key, owner uuid not null, pub text not null, reply text,
 expires timestamptz not null
);
create table pqc13.rooms (
 id uuid primary key, a text unique not null, b text unique not null,
 joined_a boolean not null default false, joined_b boolean not null default false,
 expires timestamptz not null
);
create table pqc13.frames (
 room uuid references pqc13.rooms on delete cascade,
 side smallint not null, seq integer not null check(seq between 1 and 4),
 data text not null check(length(data)<=17202), primary key(room,side,seq)
);
create table pqc13.boxes (
 reader text primary key, writer text not null unique,
 check(length(reader)=64 and length(writer)=64 and reader<>writer)
);
create table pqc13.queue (
 slot bigint generated always as identity primary key,
 box text not null references pqc13.boxes(reader), mid text not null check(length(mid)=32),
 payload text check(length(payload) between 58 and 8248),
 digest text not null check(length(digest)=64), proof text check(length(proof)=58),
 stage smallint not null default 0, created timestamptz not null default now(),
 unique(box,mid)
);
create index pqc13_pending on pqc13.queue(box,slot) where payload is not null;
create index pqc13_receipts on pqc13.queue(box,slot) where proof is not null;
create index pqc13_created on pqc13.queue(created);
revoke all on all tables in schema pqc13 from public, anon, authenticated;
do $$
declare t text;
begin
  foreach t in array array['access_key','limits','waiting','rooms','frames','boxes','queue'] loop
    execute format('alter table pqc13.%I enable row level security', t);
  end loop;
end $$;

create function pqc13.allow_request(k text, cap integer) returns boolean
language sql volatile set search_path='' as $$
  insert into pqc13.limits as l values(k, floor(extract(epoch from now())/60)::bigint,1)
  on conflict(bucket) do update set minute=excluded.minute,
    n=case when l.minute=excluded.minute then l.n+1 else 1 end
  returning n<=cap;
$$;
revoke all on function pqc13.allow_request(text,integer) from public, anon, authenticated;
create extension if not exists pg_cron;
select cron.schedule('pqc13-cleanup','*/5 * * * *',$job$
 delete from pqc13.waiting where expires<=now();
 delete from pqc13.rooms where expires<=now();
 delete from pqc13.queue where created<=now()-interval '7 days';
 delete from pqc13.limits where minute<floor(extract(epoch from now())/60)-5;
$job$);
