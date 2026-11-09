# Mesa de Trading (simulación)

Bot de trading de criptomonedas con una "mesa de agentes": 8 agentes, cada uno con una única tarea,
que debaten cada 15 min y dejan todo escrito en un chat. **Solo simulación** (dinero ficticio).
Propietario: Curti. Todo en español (código, mensajes, documentación).

## Arquitectura
- **GitHub Actions** (`.github/workflows/mesa.yml`) ejecuta `python -m mesa.ciclo` a los minutos 2, 17, 32 y 47 de cada hora.
- **Supabase** (proyecto `mesa-trading`, `https://kjnsxmhjupvywhxmcutt.supabase.co`, org "App Taller") guarda todo.
  Esquema en `supabase/esquema.sql`. Lectura pública (clave *publishable*), escritura solo con la clave secreta.
- **Vercel** sirve el panel estático `panel/index.html` (cuenta `curti`, proyecto `mesa-trading`):
  **https://mesa-trading-six.vercel.app** (cada push a `main` lo redespliega). Lee Supabase cada 30 s.
- **IA**: xAI/Grok (Responses API, herramientas `web_search` y `x_search`). Sin clave o sin presupuesto → "modo reglas".
- Datos de mercado: Binance `data-api.binance.vision` (api.binance.com da 451). Sin cuenta ni claves de exchange.

## Estructura
```
mesa/config.py        parámetros (capital 1.000 USDT, riesgo, presupuesto IA...)
mesa/mercado.py       velas y universo (30 pares USDT con más volumen, sin estables)
mesa/indicadores.py   EMA, ATR, RSI
mesa/almacen.py       AlmacenSupabase / AlmacenLocal (JSON, para pruebas): mismos métodos
mesa/ia.py            cliente xAI/Anthropic + control de gasto (para en PRESUPUESTO_IA_USD)
mesa/agentes/         un módulo por agente: scout, charts, news, sentimiento, esceptico, riesgo, jefe, ejecucion
mesa/evaluador.py     sigue cada propuesta 48 h ("qué habría pasado") para medir a cada agente
mesa/ciclo.py         orquesta un ciclo completo
mesa/avisos.py        WhatsApp por CallMeBot: cada compra/venta y resumen diario (≥ 23:00 Madrid)
panel/index.html      panel web (HTML+JS sin dependencias)
tests/test_mesa.py    35 pruebas (python -m unittest discover -s tests -t .)
```

## Dos carteras (desde 09/11/2026 06:17)
- **Spot** (`estado.posiciones`): solo largos; con BTC bajista no opera.
- **Futuros x5** (`estado.futuros`): largos con BTC alcista, **cortos** con BTC bajista (`riesgo.direccion`).
  Mismo riesgo por operación (1 % hasta el stop); nocional máx. 100 % del capital por posición; garantía =
  nocional/5. Comisión 0,05 % + deslizamiento 0,05 % por lado; financiación real cada 8 h
  (`www.binance.com/fapi/v1/premiumIndex`; `fapi.binance.com` da 451) o 0,01 % por defecto; liquidación a
  ~19,5 % en contra (margen de mantenimiento 0,5 %), siempre más allá del stop. Precios: velas de spot.
- Una sola decisión del JEFE (COMPRAR en largo / VENDER en corto) se aplica en las carteras que puedan.
- `curva.futuros`, `operaciones.cartera/lado/apalancamiento/financiacion`, `propuestas.lado`.
- Universo sin acciones tokenizadas (MUB, CRCLB, terminadas en B...).

## Orden de un ciclo
EJECUCIÓN vigila stops/objetivos vela a vela → RIESGO (filtro BTC, pérdida diaria, nº posiciones) →
evaluador cierra propuestas viejas → SCOUT → CHARTS → RIESGO prefiltro (sin IA) → NEWS, SENTIMIENTO,
ESCÉPTICO, JEFE (IA) → RIESGO dimensiona/veta → EJECUCIÓN compra. Máx. 2 debates/ciclo y 8/día con IA,
**repartidos**: se gana 1 debate cada 3 h UTC (`IA.cupo_disponible`); lo no usado se acumula dentro del día.

## Decisiones de diseño (revisión de trader, 09/11/2026, antes de ver resultados)
- **Modo observación**: si RIESGO no deja comprar (BTC bajista, pérdida diaria, 4 posiciones), la mesa
  debate igual y guarda la propuesta con `observacion=true`, sin operar. Así se mide a los agentes cada día.
- **SCOUT temprano** (09/11 08:50): la SCOUT inicial avisaba tras el movimiento (volumen, +2,5 % en 1 h,
  +5 % en 4 h) y RIESGO lo descartaba por tarde. Ahora `scout.senales`: (1) retroceso a la EMA50 con RSI
  enfriado y giro a favor (cierre sobre/bajo EMA20, ≤ 2 ATR de la EMA50); (2) ruptura de un rango de 6 h
  estrecho (≤ 5 ATR) y tranquilo, con volumen ≥ 2× mediana y ≤ 1 ATR del borde. Ambas exigen tendencia.
  Comparación en 27 días/30 criptos con filtro BTC (sin ajustar nada): pasan los filtros el 84 % de las
  señales nuevas frente al 38 % de las viejas (~45 candidatas válidas/día). Solo informativo y sin costes
  ni IA: +0,11R/operación bruto (vieja +0,06R) ≈ empate tras costes → la ventaja tendría que ponerla la IA.
  Casos reales para pruebas en `tests/datos/` (retroceso/ruptura, largo/corto).
- **Filtro "demasiado tarde"** (09/11 07:45, tras ver que los 8 primeros debates acababan en PASAR por
  sobreventa/estiramiento, sin mirar resultados de dinero): RIESGO descarta sin IA largos con RSI > 70,
  cortos con RSI < 30 y cualquier candidata a más de 3,5 ATR de su media de 50 velas.
- **Stop mínimo 1,2 %**: con 0,3 % de costes ida y vuelta, un stop más cerrado lo devoran las comisiones.
- **Beneficio/riesgo NETO de costes** (CHARTS calcula `rr` neto; `rr_bruto` aparte). Objetivo por defecto = 2R neto.
- Tamaño: arriesga el 1 % del capital hasta el stop, con tope del 25 % del capital por moneda.
- La IA reintenta ante saturación (429/5xx) y cae al modelo de reserva `grok-4.20-0309-non-reasoning`;
  si aun así falla, el agente decide por reglas y lo dice en el chat.

## Panel (diseño v2, 09/11/2026, estilo "ventana de escritorio" claro)
- Inspirado en el panel de un vídeo de GROK BOT que gustó a Curti (no se copia su marca ni logo).
- De arriba abajo: barra de ventana (EN VIVO, Ayuda) → franja de cotizaciones (Binance público, CORS ok,
  cada 60 s) → cabecera MESA + saldos Spot/Futuros → progreso de la semana (día X de 7) → cadena de
  8 agentes (tarjetas pastel con métrica del día y sello BLOQUEA/PASA/OPERA; clic = filtra chat) + chips
  de candidatas → "Dónde está el dinero" (dona) + gráfica de 3 líneas → `$ tail -f mesa.log`
  (ENTRA/SALE/FILTRA/DECIDE/PASA sacados del chat de hoy) + riesgo y caída máxima → posiciones + aporte
  de agentes → historial → propuestas → chat completo plegable.
- Colores gráfica (validados, fondo blanco, con etiquetas directas por contraste): Spot `#1baf7a`,
  Futuros `#eb6834`, BTC `#2a78d6`. Tipografía Inter + JetBrains Mono.
- Verificación visual: `/tmp/captura.py` (Playwright + Chrome, escritorio y móvil). Si Vercel no publica
  un push, un commit vacío fuerza el redespliegue.

## Límites conocidos
- GitHub Actions en repo privado: ~2.000 min/mes gratis; este bot gasta ~3.000/mes. Vale para la semana de
  prueba; para seguir más tiempo: repo público, o mover el reloj a otro sitio (Supabase cron / servidor propio).
- **El reloj de GitHub no es fiable** (1 ejecución "Scheduled" en 5 h la primera noche). Por eso el reloj
  principal es **Supabase**: `supabase/reloj.sql` (pg_cron + pg_net, job `mesa-cada-15-min`, ACTIVO desde
  09/11/2026 05:47) dispara el workflow con un token fine-grained (solo este repo, Actions: read/write,
  caduca 09/12/2026) guardado en Supabase Vault como `github_token`. Comprobar: `cron.job_run_details`
  y `net._http_response` (204 = aceptado).
  Si llegan dos avisos en la misma vela, `ciclo.py` no repite la reunión (`ultima_vela_ms`).
- Las ejecuciones programadas de GitHub pueden retrasarse varios minutos. En simulación no importa
  (EJECUCIÓN revisa vela a vela lo que pasó), pero con dinero real los stops deben ser órdenes en el exchange.
- Para dinero real, GitHub Actions no sirve: sus servidores están en EE. UU. y Binance.com los bloquea (451).
  Haría falta un servidor en Europa, clave de Binance solo de trading (sin retiradas) y con IP fija autorizada.

## Secretos (GitHub → Settings → Secrets → Actions)
`SUPABASE_SECRET_KEY`, `XAI_API_KEY`, `CALLMEBOT_TELEFONO` (+34…), `CALLMEBOT_APIKEY`
(la clave de CallMeBot solo vale para su número; si falla, `probar-aviso.yml` muestra huellas para comparar sin revelarlos). Nunca en el código. La clave *publishable* de Supabase sí va en el panel (es pública).

## Convenciones
- Costes: comisión 0,1 % + deslizamiento 0,05 % por lado. Si en una vela se tocan stop y objetivo, se supone el stop.
- No ajustar parámetros mirando los resultados de la semana de prueba (sería sobreajuste).
- Nunca dinero real ni claves de exchange con permiso de retirada sin autorización expresa de Curti.
- No mostrar en la web ni en el repositorio que está hecho con Claude.
- Probar en local: `MESA_ALMACEN_LOCAL=prueba IA_PROVEEDOR=ninguna python3 -m mesa.ciclo`

## Historia
- Estrategia de rupturas en 15 min (reglas solas): −77 % en 4 meses. Descartada.
- Rotación semanal top 3: −30 % en el mes de validación. Sin ventaja demostrada.
- Por eso ahora se valida hacia delante (la IA no se puede probar con el pasado).
- Scripts antiguos (`datos.py`, `bot.py`, `rotacion.py`) en Google Drive, carpeta "Bot criptos".
