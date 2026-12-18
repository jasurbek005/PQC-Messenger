-- Provision inside Postgres. No plaintext credential in migration history.
do $$
declare
  token text := '13feed00' || encode(extensions.gen_random_bytes(28),'hex');
begin
  if exists (select 1 from pqc13.access_key) then
    raise exception 'Relay already configured';
  end if;
  insert into pqc13.access_key(singleton,digest)
    values(true,encode(sha256(convert_to(token,'UTF8')),'hex'));
  perform vault.create_secret(
    'PQCN1|zufswxmeinjbexahmhri.supabase.co|' || token,
    'pqc13_private_invite', 'PQC Messenger • private device pairing only');
end $$;
