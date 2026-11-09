-- Esquema de la mesa de trading (simulación). Ejecutar una vez en Supabase > SQL Editor.
-- Lectura pública (el panel usa la clave "publishable"); escritura solo con la clave secreta (el bot).

create table if not exists estado (
  id int primary key default 1,
  datos jsonb not null,
  actualizado timestamptz default now()
);

create table if not exists chat (
  id bigserial primary key,
  t timestamptz not null,
  agente text not null,
  mensaje text not null,
  simbolo text
);
create index if not exists chat_t on chat (t desc);

create table if not exists agentes (
  nombre text primary key,
  orden int,
  estado text,
  mensaje text,
  actualizado timestamptz
);

create table if not exists operaciones (
  id bigserial primary key,
  simbolo text not null,
  entrada_t timestamptz, salida_t timestamptz,
  entrada numeric, salida numeric, cantidad numeric,
  coste numeric, resultado numeric, pct numeric, r numeric,
  motivo text,
  propuesta_id bigint,
  cartera text default 'spot',        -- spot | futuros
  lado text default 'largo',          -- largo | corto
  apalancamiento numeric default 1,
  financiacion numeric default 0      -- pagada (+) o cobrada (-) en futuros
);

create table if not exists curva (
  t timestamptz primary key,
  valor numeric not null,
  btc numeric,
  futuros numeric          -- valor de la cartera de futuros
);

create table if not exists propuestas (
  id bigserial primary key,
  t timestamptz not null,
  t_ms bigint not null,
  simbolo text not null,
  entrada numeric, stop numeric, objetivo numeric, rr numeric,
  motivo_scout text,
  tecnico jsonb, news jsonb, sentimiento jsonb, esceptico jsonb, jefe jsonb,
  modo_ia boolean,
  observacion boolean default false,
  lado text default 'largo',   -- debatida sin poder comprar (BTC bajista, límites...)
  ejecutada boolean default false,
  resultado text,          -- GANA / PIERDE / NEUTRA (qué habría pasado con el plan)
  r numeric,               -- resultado en múltiplos del riesgo
  cerrada timestamptz
);
create index if not exists propuestas_pend on propuestas (resultado) where resultado is null;

-- Seguridad: todo el mundo puede LEER (el panel), nadie puede escribir salvo la clave secreta.
do $$
declare t text;
begin
  foreach t in array array['estado','chat','agentes','operaciones','curva','propuestas'] loop
    execute format('alter table %I enable row level security', t);
    execute format('drop policy if exists lectura_publica on %I', t);
    execute format('create policy lectura_publica on %I for select to anon, authenticated using (true)', t);
    execute format('revoke insert, update, delete, truncate on %I from anon, authenticated', t);
    execute format('grant select on %I to anon, authenticated', t);
  end loop;
end $$;
