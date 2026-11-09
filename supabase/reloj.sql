-- Reloj de respaldo: Supabase lanza el ciclo de la mesa en GitHub cada 15 min
-- (por si el reloj propio de GitHub Actions se retrasa o no arranca).
--
-- ANTES de ejecutar esto:
--   1) Curti crea en GitHub un token "fine-grained" (Settings > Developer settings > Fine-grained tokens):
--      solo el repositorio xavicor/mesa-trading, permiso "Actions: Read and write". Nada más.
--   2) En Supabase > Project Settings > Vault > "Add new secret": nombre  github_token  y como valor el token.
--      (el token NUNCA se escribe en este archivo ni en el código)
--   3) Ejecutar este archivo en Supabase > SQL Editor.
--
-- Para pararlo:  select cron.unschedule('mesa-cada-15-min');

create extension if not exists pg_cron;
create extension if not exists pg_net;

select cron.schedule(
  'mesa-cada-15-min',
  '2,17,32,47 * * * *',
  $$
  select net.http_post(
    url := 'https://api.github.com/repos/xavicor/mesa-trading/actions/workflows/mesa.yml/dispatches',
    headers := jsonb_build_object(
      'Authorization', 'Bearer ' || (select decrypted_secret from vault.decrypted_secrets where name = 'github_token'),
      'Accept', 'application/vnd.github+json',
      'X-GitHub-Api-Version', '2022-11-28',
      'User-Agent', 'mesa-trading-reloj'
    ),
    body := '{"ref":"main"}'::jsonb
  );
  $$
);
