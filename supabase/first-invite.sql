-- Only in the project owner's private SQL Editor. Never share the result publicly.
select decrypted_secret as private_invite from vault.decrypted_secrets
where name = 'pqc13_private_invite';
