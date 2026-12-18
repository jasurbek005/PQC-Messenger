-- Optional staging only. This file is never run by the local test harness.
-- Run as a dedicated scheduler login with pqcm14_timer privileges only,
-- plus pg_cron access. No superuser, owner login, Edge login or admin URL.
-- A project administrator must set the explicit opt-in in this same transaction.
do $schedule$
declare job_id bigint;
begin
 if current_setting('pqcm14.allow_staging_schedule',true) is distinct from 'yes'
 then raise exception 'staging scheduling disabled'; end if;
 if not pg_has_role(current_user,'pqcm14_timer','USAGE')
  or pg_has_role(current_user,'pqcm14_worker','MEMBER')
  or pg_has_role(current_user,'pqcm14_edge','MEMBER')
  or has_table_privilege(current_user,'pqcm14.transfer','SELECT,INSERT,UPDATE,DELETE')
  or (select rolsuper or rolbypassrls or rolcreaterole or not rolcanlogin from pg_roles where rolname=current_user)
 then raise exception 'scheduler role not isolated'; end if;
 if not exists(select 1 from pg_extension where extname='pg_cron')
 then raise exception 'pg_cron missing'; end if;
 select cron.schedule('pqcm14-media-sweep-v1','*/5 * * * *','select pqcm14.maintenance()') into job_id;
 if job_id is null then raise exception 'schedule failed'; end if;
end $schedule$;
