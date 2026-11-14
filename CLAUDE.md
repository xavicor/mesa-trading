# Mesa de Trading (simulación)

Bot de trading de criptomonedas con una "mesa de agentes": 8 agentes, cada uno con una única tarea,
que debaten cada 15 min y dejan todo escrito en un chat. **Solo simulación** (dinero ficticio).
Propietario: Curti. Todo en español (código, mensajes, documentación).

## Arquitectura
- **GitHub Actions** (`.github/workflows/mesa.yml`) ejecuta `python -m mesa.ciclo` a los minutos 2, 17, 32 y 47 de cada hora.
- **Supabase** (proyecto `mesa-trading`, `https://kjnsxmhjupvywhxmcutt.supabase.co`, org "App Taller") guarda todo.
  Esquema en `supabase/esquema.sql`. Lectura pública (clave *publishable*), escritura solo con la clave secreta.
- **Vercel** sirve el panel estático `panel/index.html` (cuenta `curti`, proyecto `mesa-trading`):
  **https://mesa-trading-six.vercel.app** (cada push a `main` lo redespliega). Cada 30 s solo pregunta `estado.actualizado`; pide datos (solo lo nuevo)
  cuando cambia. Ver «Panel ligero» en Límites conocidos.
- **IA**: xAI/Grok (Responses API, herramientas `web_search` y `x_search`). Sin clave o sin presupuesto → "modo reglas".
  Tope `PRESUPUESTO_IA_USD` = 9 $ (09/11: el día 1 gastó 1,19 $ con 8 debates; Curti recarga ~4 $ en xAI antes del
  jueves 12/11). Si el saldo de xAI se acaba antes, cada agente cae a reglas y lo dice en el chat.
  **Gasto real en el panel** (12/11): el bot solo ESTIMA (tokens × precio de lista; no sabe del uso gratis de xAI ni
  lee su facturación). El panel convierte con `XAI_ANCLA` (consola de xAI 12/11 20:55: 0,91 $ cobrados, 4,11 $ de
  saldo, estimación del bot 2,90349 $): real ≈ 0,91 + lo estimado después; saldo ≈ 4,11 − lo estimado después.
  Actualizar `XAI_ANCLA` en `panel/index.html` cada vez que Curti recargue o se mire la consola.
- **Historial de git**: el 09/11 se reescribió para que los 9 commits con autor/committer «Claude» pasen a xavicor
  (push forzado, contenido idéntico). Commits siempre con autor xavicor <xavicor@users.noreply.github.com> y sin
  líneas de atribución.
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
panel/ordenar.js      ordenar cualquier tabla del panel/laboratorio al pulsar la cabecera
herramientas/         laboratorio (nunca toca la mesa real): *_mes.py (último mes), laboratorio/ (12 meses, marco largo y tendencia con control aleatorio)
mesa/donchian.py      cartera aparte donchian10 (sin IA)
mesa/sombra.py        cartera sombra «sin IA» (la mesa sin debate)
tests/                test_mesa.py + test_donchian.py + test_sombra.py (python -m unittest discover -s tests -t .)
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
- Universo sin acciones tokenizadas: terminadas en B que solo cotizan en USDT (`mercado.es_accion_tokenizada`;
  09/11, quitó QQQB). Efecto aceptado: excluye criptos menores en B solo con USDT (p. ej. DGB).

## Cartera aparte donchian10 (desde 10/11/2026 01:02 Madrid, sin IA)
- `mesa/donchian.py`: copia fiel de la variante donchian10 de `herramientas/laboratorio/tendencia.py` (la única que
  aprobó el tramo virgen, en futuros). **No se ajusta nada mirando sus resultados.** Se llama al final de cada ciclo
  (`ciclo._donchian10`, protegido con try: si falla, la mesa sigue y el error queda en `estado.donchian10.error`).
  Interruptor: `DONCHIAN10_ACTIVO` (config / variable de entorno).
- Reglas: universo = 10 con más volumen de 30 días (de las 30 de la mesa), renovado cada 7 días. Al cerrar cada vela
  de 4 h (00, 04... UTC): ruptura del máx./mín. de las 120 velas anteriores (la anterior no rompía), a favor de BTC
  (cierre 4 h sobre/bajo su media de 300 velas). Entrada al cierre; stop 3 ATR (mín. 3 %, >15 % no entra) que sigue
  al precio a 3 ATR (el de la entrada); sin objetivo; salida a los 20 días. Stops vigilados con velas de 15 min.
  Spot (solo largos) y futuros x5, 1.000 USDT cada una, 1 % de riesgo, máx. 4 posiciones, pausa del día con −3 %.
  Única diferencia con el laboratorio: financiación real de Binance (el laboratorio usó 0,01 % fijo).
- Si el bot estuvo parado, al volver decide las velas de 4 h pendientes (máx. 6) en orden.
- Todo se guarda en `estado.datos.donchian10` (sin tocar el esquema): carteras, `ops`, `curva` ([t, spot, futuros,
  btc], 1 punto/hora), `decisiones` (últimas 30), `univ`. No escribe en el chat ni en las tablas de la mesa.
- Panel: sección «Cartera aparte · donchian10» bajo la tarjeta principal (`pintarD10`).
- `herramientas/laboratorio/repetir_donchian.py` pasa un tramo del laboratorio por `mesa/donchian.py` y lo compara
  operación a operación con tendencia.py (para comprobar que el código en directo = el del laboratorio).
  **Resultado (10/11/2026): virgen 97 de 97 operaciones idénticas y prueba + examen 190 de 190, al céntimo.**

## Cartera sombra «sin IA» (desde el primer ciclo tras el 14/11/2026 ~15:00 Madrid)
- `mesa/sombra.py`: la misma mesa sin debate. Entra en TODAS las candidatas que pasan `riesgo.prefiltro` (sin IA),
  aunque el JEFE diga PASAR/ESPERAR o no quede cupo de debates. Mismas piezas que la mesa: plan de CHARTS, límites y
  tamaño de RIESGO (`puede_abrir`, `dimensionar`, `puede_abrir_futuros`, `dimensionar_futuros`) y EJECUCIÓN (costes,
  stops, break-even, tiempo máx., financiación) sobre sus propias carteras spot y futuros x5 de 1.000 USDT.
  **Mesa − sombra = lo que aporta (o resta) la IA.** Objetivo: decidir si la IA merece su coste.
- Enganche en `ciclo.py` con `_sombra(estado, "vigilar"|"entrar"|"cierre", ...)`, protegido con try: un fallo queda en
  `estado.sombra.error` (se borra al ciclo siguiente) y la mesa sigue. Interruptor `SOMBRA_ACTIVA` (config / entorno).
  «entrar» se llama tras el prefiltro y antes del cupo; luego se anota en la entrada qué dijo el JEFE
  (`jefe` = COMPRAR/VENDER/PASAR/ESPERAR o «SIN DEBATE» si no había cupo).
- Comparte el enfriamiento y el «ya está en cartera» de la mesa (vienen del prefiltro). Solo ve las candidatas que la
  mesa revisa en el ciclo (máx. `MAX_DEBATES_CICLO` debates; las que esperan cupo no cuentan como debate).
- Todo en `estado.datos.sombra` (sin tocar el esquema ni el chat): `spot`, `futuros`, `base` (valor de la mesa al
  arrancar), `entradas` (últimas 60), `ops` (últimas 400), `curva`
  ([t, sombra spot, sombra futuros, mesa spot, mesa futuros], 1 punto/hora), `precios_pos`, `valor_spot/futuros`.
  Se compara la GANANCIA desde el inicio de cada una (la mesa arrancó con 3 posiciones abiertas; la sombra, vacía).
- Panel: sección «Cartera sombra · sin IA» bajo donchian10 (`pintarSombra`): aporte de la IA por cartera, gráfica
  (línea = mesa, rayas = sin IA), entradas con «¿y la mesa?», posiciones y operaciones con total. Pastilla
  «sin IA · N abiertas» en «Abiertas ahora» (lleva a `#sb`).

## Página Laboratorio (`panel/laboratorio.html`)
- Tabla de todo lo probado con veredicto (escrita a mano en el HTML, constante `PROBADO`: actualizarla al probar algo),
  curvas de donchian10 frente a BTC y franja del azar (p5–p95 de 200 tiradas) en virgen/prueba/examen, y operaciones
  del tramo virgen. Datos ligeros en `panel/laboratorio.json`, generado con `herramientas/laboratorio/resumen_web.py`
  (instrucciones en el archivo; requiere los datos de `descargar.py`, que no se suben al repositorio).

## Orden de un ciclo
EJECUCIÓN vigila stops/objetivos vela a vela → RIESGO (filtro BTC, pérdida diaria, nº posiciones) →
evaluador cierra propuestas viejas → SCOUT → CHARTS → RIESGO prefiltro (sin IA) → NEWS, SENTIMIENTO,
ESCÉPTICO, JEFE (IA) → RIESGO dimensiona/veta → EJECUCIÓN compra. Máx. 2 debates/ciclo y 12/día con IA,
**repartidos**: se gana 1 debate cada 2 h UTC (`IA.cupo_disponible`); lo no usado se acumula dentro del día.
(Hasta el 12/11/2026 21:05 Madrid: 8/día, 1 cada 3 h.)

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

## Panel (diseño v3, 09/11/2026, estilo "mesa de control" claro)
- Inspirado en el panel de un vídeo de TikTok (GROK BOT) que gustó a Curti; no se copia marca ni logo
  (logo propio: mesa redonda vista desde arriba con 8 asientos; v3 del 10/11: robot original blanco sobre negro #0a0a0a con ojos y antena verdes).
- De arriba abajo: cabecera + 4 contadores del día con minigráfica acumulada (señales, descartadas,
  abiertas hoy, bloqueadas; 14/11: «operaciones» pasó a llamarse «abiertas hoy» porque cuenta solo las abiertas HOY y
  confundía con el total de posiciones; el título de «Posiciones abiertas» muestra «N en total, M abiertas hoy») → barra del día 00–24 h con reloj, una marca por reunión (curva) y por operación,
  "día X de 7" → tarjeta principal con pestañas **En directo / Resumen 24 h**:
  - En directo: mercados (4 criptos: candidatas recientes + más señaladas + BTC/ETH/SOL/XRP, precio y
    velas 1 h de Binance; clic = filtra el registro) → núcleo "la mesa" con burbuja de la última decisión →
    8 agentes (icono, papel, métrica, nº de mensajes hoy; clic = filtra el chat). Cables SVG animados
    (se resaltan los agentes activos y al pasar el ratón; ocultos < 1020 px). Debajo: descartadas con anillo,
    puerta de riesgo (✓ pasa a debate, ✕ descartada, ámbar = bloqueada) y límites (pérdida del día, posiciones,
    debates IA, Grok real aprox. con lo que queda de saldo, BTC), resultado (gráfica 3 líneas + $ por cartera, caída y pastilla "frente a BTC") y
    cubos por hora (operadas / frenadas).
  - Resumen 24 h: resultado de spot+futuros frente a 2.000 en BTC, "a mano 8 h/día vs 24/7", bloqueadas,
    trabajo por agente (mensajes 24 h).
- Clasificación de eventos (`clasificar` en el panel, a partir del chat): señal = cada candidata de SCOUT;
  descartada = RIESGO "Descarto" o JEFE PASAR/ESPERAR; bloqueada = "Veto", cupo de IA agotado u observación;
  operación = apertura de EJECUCIÓN.
- Debajo: registro de órdenes (8, "ver más"), posiciones, dónde está el dinero, riesgo y caída máxima,
  aporte de agentes, historial, propuestas y chat completo. Ayuda en un diálogo.
  La ayuda empieza por "Quién es quién" (09/11): cada agente con apodo sencillo, etiqueta reglas/IA,
  aclaración de que el ✓ de la puerta de riesgo no es una compra, y un "Resumen rápido" para explicarlo a otros.
- **Franja «Abiertas ahora»** (11/11, `pintarAbiertas`, bajo los contadores): una pastilla por posición de la mesa
  (cripto, lado, cartera, resultado en $) y otra con las abiertas de donchian10. **Tarjetas que llevan a su sección**
  (`data-ir` + `irA`, destello naranja al llegar): pastillas y contador «operaciones», límite «posiciones» y valores
  del resultado → `#sec-pos`; señales/descartadas/bloqueadas → `#sec-reg`; pastilla donchian10 → `#d10`.
- Tablas con desplazamiento (`.scroll`): encabezados fijos (sticky).
- **Total en tablas** (14/11, `thTotal`): «Posiciones abiertas» muestra bajo «Resultado» el resultado sin realizar de
  todas las posiciones (con comisiones y financiación); igual en las tablas de la sombra.
  Ese total también sale arriba: pastilla «total» al principio de la franja «Abiertas ahora» y en el título de
  «Posiciones abiertas» («N en total, M abiertas hoy · resultado X $»). Cálculo único en `resFila`/`totalPos`.
- **Historial de operaciones** (14/11): bajo la cabecera «Resultado», el resultado neto de todas las
  operaciones cerradas (`.bal`). `ordenar.js` respeta un `data-t`/`title` puestos en el `<th>` y pone la flecha dentro de `.tit` si existe.
- **Ordenar tablas** (10/11): `panel/ordenar.js`, cargado en `index.html` y `laboratorio.html`. Cualquier `<table>` con
  `<thead>` se ordena al pulsar la cabecera: 1.er clic números/fechas de mayor a menor (texto A→Z), 2.º al revés; vacías al
  final. Detecta números al inicio de la celda («+2,94 $», «75.756,1») y fechas «10 nov, 13:00» / «9 jul 25»
  (`data-v` en la celda manda si existe). Recuerda el orden por tabla aunque se repinte (MutationObserver).
- Colores gráfica: Spot `#1baf7a`, Futuros `#eb6834`, BTC `#2a78d6`. Tipografía Inter + JetBrains Mono.
- Verificación visual: Playwright (Chromium con el proxy de `HTTPS_PROXY`), escritorio 1360 px y móvil 390 px,
  y prueba de clics. Si Vercel no publica un push, un commit vacío fuerza el redespliegue.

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

- **Panel ligero (14/11/2026)**. De 17:35 a 18:22 Madrid la API de Supabase se quedó sin conexiones
  (`PGRST003 Timed out acquiring connection from connection pool`; PostgREST tiene un pool de **10 conexiones**) y
  dejaron de funcionar el panel y el bot; se arregló reiniciando el proyecto. Registros: 10 min antes (17:26) PostgREST
  ya se reconectó por `PGRST001 another command is already in progress`; el tráfico no subió antes del fallo (~70
  peticiones/5 min), pero había varias pestañas del panel abiertas (lotes cada ~10 s) y cada una lanzaba 6 consultas
  grandes a la vez cada 30 s (chat de 24 h hasta 3.000 filas, curva entera, 300 propuestas, 300 operaciones, estado).
  Ahora (`refrescar` en `panel/index.html`):
  - Cada 30 s una sola consulta mínima: `estado?select=actualizado`. Esa fecha solo cambia con el último
    `guardar_estado` de `ciclo.py`, cuando el bot ya ha escrito chat, curva, operaciones y propuestas.
  - Si cambia, `cargarNuevo` pide solo lo nuevo: chat `id=gt.<último>`, curva `t=gte.<último>` (upsert por t),
    operaciones `id=gt.` (solo se insertan al cerrarse), propuestas `id=gt.` + `resultado/r` de las que seguían en
    seguimiento (las PATCHea el evaluador; `cerrada` es la hora del cierre simulado, no de la escritura, por eso no
    sirve para filtrar). Se mezcla en memoria (`datos`) y se poda el chat a 24 h. Si una consulta falla, no se toca
    nada y se reintenta. Sin cambios se repinta desde memoria (los «hace N min» siguen avanzando).
  - Con la pestaña oculta no pide nada; al volver, refresca al momento.
  - Carga completa (`cargarTodo`) solo al abrir la página. **Si el bot empieza a escribir algo DESPUÉS del último
    `guardar_estado`, o a modificar filas viejas de otra forma, hay que tenerlo en cuenta aquí.**
  - Prueba (14/11, Playwright contra Supabase real): pulso sin cambios = 1 petición; reunión nueva = 8 peticiones
    pequeñas; el resultado incremental es idéntico a una carga completa (operaciones, propuestas, curva y chat).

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
- **Mesa completa en modo reglas, último mes** (09/11, `herramientas/*_mes.py`, 10/10→09/11, 2.879 reuniones,
  universo actual de 30 criptos, sin mirar el futuro): Spot 840 $ (−16 %), Futuros x5 718 $ (−28 %),
  BTC 901 $ (−10 %). 248 operaciones. Pierden sobre todo los LARGOS (spot −160 $, futuros largos −247 $):
  el filtro de BTC cambió de régimen 84 veces en 30 días y deja entrar largos en rebotes cortos. Los cortos
  quedan casi a cero (−43 $); como propuestas, +0,33R de media, pero el stop a break-even cortó 19 que habrían
  llegado al objetivo. En modo reglas el ESCÉPTICO casi nunca dice PASA (19 de 1.248). No se cambia nada hasta
  el 16/11. QQQB (ETF tokenizado) se colaba en el universo: corregido el 09/11.
- **Laboratorio 12 meses** (09/11, `herramientas/laboratorio/`, 02/12/2025→09/11/2026, modo reglas, universo de
  cada semana = 30 con más volumen de los 30 días anteriores entre 102 criptos; prueba hasta 10/07/2026, examen
  después). TODAS las variantes pierden mucho: actual Spot −64 %/−40 %, Futuros −87 %/−51 % (BTC −31 %/+18 %).
  Variantes probadas (decididas antes): filtro BTC estable (2 h), filtro BTC con velas de 1 h, sin break-even,
  break-even a 1,5R. Ninguna arregla nada; la de 1 h pierde algo menos pero sigue muy en negativo.
  **Causa principal: costes frente a stop.** Stop mediano 1,21 % (el mínimo de 1,2 % manda casi siempre) →
  costes de ida y vuelta = 0,25R en spot y 0,16R en futuros por operación. Ventaja BRUTA de las propuestas:
  cortos +0,17R (prueba) / −0,02R (examen), largos −0,09R / −0,13R. Los costes se la comen entera.
  Ojo: `evaluador.py` guarda R BRUTO; desde el 09/11 noche calcula también el **R neto** (`evaluador.r_neto`,
  0,3 % de costes de ida y vuelta de spot sobre entrada/stop, sin cambiar la base de datos) y el panel lo muestra
  en propuestas y en "Qué aporta cada agente". Solo medición.
- **Laboratorio marco largo** (09/11, `herramientas/laboratorio/marco_largo.py` + `analizar_largo.py`; datos con
  `DIAS=432 python3 herramientas/laboratorio/descargar.py` para calentar medias de 4 h). Mismas piezas de la mesa en
  modo reglas sobre velas de 1 h / 4 h, stops 3–5 %, stops vigilados en 15 min; mismo inicio (02/12/2025) y corte
  (10/07/2026). Variantes decididas antes: m15 (control), h1, h4, h1_sin_be, h4_sin_be. El control reproduce el
  laboratorio anterior (Spot −57 %/−49 %, Futuros −86 %/−56 %) → simulador fiable. Resultados (prueba/examen):
  h1 Spot −19 %/+1 %, Fut −24 %/−2 %; h4 −8 %/0 %, −2 %/−24 %; h1_sin_be −22 %/−9 %, −12 %/−10 %;
  h4_sin_be −4 %/+2 %, +1 %/−17 % (BTC −28 %/+20 %). **Pierde mucho menos que en 15 min, pero ninguna variante gana
  en los dos tramos.** Los costes bajan de ~0,2R a ~0,08–0,1R por operación, y entonces se ve que la ventaja BRUTA de
  las señales es ~0 o negativa en el examen (largos −0,16 a −0,21R; cortos −0,09/−0,10R). Conclusión: el problema no
  eran solo los costes; con reglas no hay ventaja en ningún marco. Si se sigue, un marco largo abarata (menos
  operaciones y menos debates de IA), pero la ventaja tendría que ponerla la IA.
- **Laboratorio tendencia + control aleatorio** (09/11 noche, `herramientas/laboratorio/tendencia.py VARIANTE 200` +
  `criterio_tendencia.py`; datos con `DIAS=740 python3 herramientas/laboratorio/descargar.py`, 102 criptos desde
  27/10/2024). Variantes y criterio decididos ANTES de ver resultados: h4_ref (= h4 anterior; lo reproduce:
  Spot −7,5 %/−0,4 %, Fut −2,1 %/−23,5 %), h4_trail (señales de la mesa, sin objetivo, stop que sigue a 3 ATR,
  20 días), donchian (rompe máx./mín. de 20 días en 4 h a favor de BTC sobre/bajo su media de 50 días, stop 3 ATR
  que sigue al precio) y donchian10 (igual, solo las 10 con más volumen). Control: 200 tiradas con moneda y momento
  al azar, mismo lado, stops, salidas y frecuencia. Criterio: la MISMA cartera debe cumplir en prueba y examen
  R neto > 0, resultado > 0 y > percentil 95 del azar, caída < 25 % y ≥ 60 operaciones. **No pasa ninguna** →
  el tramo virgen (jun–nov 2025) no se ha abierto y sigue sin mirar. Detalle (prueba/examen, % frente al azar):
  h4_ref Fut −23,5 % en examen, peor que el 96 % del azar (las señales actuales restan). h4_trail mixto
  (Fut +13 %/−19 %). donchian = azar (supera al 42–77 %). **donchian10** es lo único consistente: positivo en las
  4 casillas (Spot +1,2 %/+11,7 %, Fut +8,8 %/+3,8 %, caída ≤ 11 %, supera al 86–98 % del azar), pero solo pasa
  el p95 en 1 de 4 y tiene 31–80 operaciones por tramo (pocas para descartar suerte). No se ajusta nada.
  Conclusión: se cierra el laboratorio de reglas. Única pista: donchian10 tal cual, que solo podría confirmarse
  hacia delante o en el tramo virgen (decisión de Curti).
- **Laboratorio diario** (09/11, `herramientas/laboratorio/diario.py`, estrategias lentas SIN las señales de SCOUT;
  criterio de éxito fijado antes y escrito en el archivo: gana en prueba Y examen, caída ≤ 25 %, ≥ 30 operaciones y
  más dinero que btc_filtro). Prueba/examen/total: ruptura20 (spot) −6 %/+15 %/+8 %, caída 10 %, 33 ops;
  ruptura20_fut +3,7 %/−0,3 %/+3,3 %, caída 6 %, 27 ops; rotación −37 %/+3 %/−35 %; btc_filtro −10 %/+6 %/−5 %;
  BTC quieto −31 %/+18 %/−18 % (caída 40 %). **Ninguna aprueba.** Lo mejor: las rupturas de 20 días son lo primero
  del laboratorio que no se hunde y aguantan la caída de BTC con poca pérdida, pero ruptura20 depende de 2 operaciones
  (ZEC +90 $, NEAR +48 $; sin ellas −58 $) y la de futuros tiene pocas operaciones. Pista para seguir midiendo, no ventaja.
  Hecho en paralelo al de tendencia (otro chat) y coherente con él: las rupturas de 20 días son lo único que aguanta.
  Solo usó datos desde 09/2025 (el tramo virgen jun–nov 2025 sigue sin abrir).
- **Tramo virgen para donchian10** (decidido 09/11/2026 23:55 con Curti, ANTES de abrirlo; detalle y comandos en
  `criterio_tendencia.py`): 01/06/2025 → 02/12/2025, donchian10 tal cual, 200 tiradas de azar, mismo criterio pero
  ≥ 30 operaciones; aprueba si spot o futuros cumple todo. ruptura20 solo informativa. Una sola apertura.
  Ojo: el universo sale de la lista de criptos con más volumen HOY (sesgo de supervivencia, más fuerte en 2025).
  **Resultado (10/11 00:20): PASA en futuros.** Futuros x5 +16,9 % (p95 del azar +15,1 %, supera al 97 %; mediana
  del azar +2,2 %), caída 7 %, 61 ops, 49 % ganadoras, +0,27R neto; largos +110 $ y cortos +59 $; sin las 3 mejores
  sigue en +74 $. Spot +11,1 % (supera al 94 %, no llega al p95 de +13,1 %) → no pasa. BTC −13,6 %.
  Antes se comprobó que el simulador reproduce prueba/examen (Spot +1,2/+11,9 %, Fut +8,8/+4,0 %; 104 criptos).
  Lectura honesta: futuros gana en los 3 tramos (+8,8 / +4,0 / +16,9 %), pero solo supera el p95 en el virgen;
  el sesgo de supervivencia afecta también al azar (mismo universo). Es la primera pista seria, no una prueba.
  Siguiente paso acordado: donchian10 (futuros y spot) en simulación hacia delante, sin IA, junto a la mesa.
  Ya no queda tramo virgen: a partir de aquí solo vale lo que pase hacia delante.
- **10/11/2026: donchian10 corre hacia delante** como cartera aparte (spot y futuros x5, sin IA) desde la vela de 4 h
  de las 00:00 UTC; código comprobado idéntico al del laboratorio. Página Laboratorio publicada (`/laboratorio.html`).
- Por eso ahora se valida hacia delante (la IA no se puede probar con el pasado).
- Observación del día 1 (09/11, sin cambiar nada hasta el 16/11): la IA rechazó las 15 propuestas (en reglas el
  ESCÉPTICO casi nunca dice PASA). En cortos rechaza tanto con RSI ~35 ("sobreventa") como con RSI ~45–50 ("neutral"):
  no deja hueco. El prompt del JEFE dice que "PASAR o ESPERAR es una buena decisión". Revisar el 16/11. De las 9
  cerradas, 7 habrían perdido (−2,3R bruto): de momento rechazar acertó.
- **11/11/2026 ~07:45 Madrid: instrucciones de IA v2** (decidido por Curti, adelantando la revisión del 16/11).
  Motivo: con v1 la IA rechazó 27 de 27 propuestas (JEFE PASAR y ESCÉPTICO PASA en todas) con excusas que se
  contradicen (RSI 30–35 "sobreventa", RSI 45–48 "sin sobreventa"; volumen alto "rebote", bajo "sin convicción").
  Las 19 ya evaluadas: 8 ganan, 10 pierden, 1 neutra, +11,2R bruto (≈ +8R neto). Pocas para concluir nada, pero
  un filtro que rechaza el 100 % no mide. Cambios SOLO de instrucciones (ningún parámetro): `comun.MATEMATICA`
  (con beneficio/riesgo ≥ 1,5 neto basta acertar 4 de 10; RIESGO ya filtra RSI extremo y estiramiento; "puede
  rebotar", "falta confirmación", "volátil" no son motivos), ESCÉPTICO como auditor con `preocupacion` 0–100 y PASA
  solo con motivo concreto, JEFE entra por defecto y pesa los motivos del escéptico, no su veredicto.
  `esceptico.version` / `jefe.version` = 2 en cada propuesta (v1 = sin campo) para comparar el 16/11.
  Alarma (`ciclo._contar_rechazo`, `ALARMA_RECHAZO_MIN`=6, `ALARMA_RECHAZO_PCT`=0,90): aviso en el chat una vez al
  día si la IA rechaza ≥ 90 %. Contador en `estado.rechazo_ia`.
- **12/11/2026 ~21:05 Madrid: cupo de IA de 8 a 12 debates/día** (1 cada 2 h en vez de 3; decidido por Curti).
  Motivo: con las instrucciones v2 el JEFE ya entra (VENDER 3 el 11/11 y 4 el 12/11) y el cupo dejaba candidatas sin
  debate cada noche (10/11: 7 entre 22–24 h UTC; 11/11: 13 entre 21–24 h UTC, mensaje «cupo … agotado»). Ningún otro
  parámetro cambia. Coste ~0,09 $/debate → ~1,1 $/día; saldo xAI el 12/11 20:55: 4,11 $ (0,91 $ cobrados en noviembre,
  el resto entró en el uso gratis incluido). El 16/11, separar resultados antes/después de este cambio.
- Scripts antiguos (`datos.py`, `bot.py`, `rotacion.py`) en Google Drive, carpeta "Bot criptos".
- **14/11/2026: plan de mejoras de los agentes** (decidido ANTES de la revisión del 16/11; datos de Supabase a las
  14:30 Madrid, R BRUTO a 48 h del evaluador). Mesa: futuros +46 $ (12 ops, 4 cerradas en break-even), spot 0 ops.
  51 propuestas evaluadas, 49 cortos en semana bajista: TODAS +0,71R de media, también las rechazadas (+0,5 a +0,7R)
  → la ganancia viene de SCOUT + filtro BTC, no de la IA. v2: JEFE entra 12 (+0,99R) / pasa 12 (+0,51R), pista
  débil. ESCÉPTICO v2 dice PASA en el 71 % y esas ganan +0,67R → no aporta. SENTIMIENTO = 0,040 $ de 0,072 $ por
  debate, sin señal visible. NEWS 0,026 $, pista débil (−1/−2 en cortos algo mejor). SCOUT: retroceso 40 de 43.
  Tareas, una a una y medibles (no se ajusta nada mirando resultados):
  1. HECHO 14/11: cartera sombra «sin IA» (arriba).
  2. EVALUADOR: R «sin break-even» de cada operación, solo medición; decidir con 2–3 semanas de datos.
  3. ESCÉPTICO v3: probabilidad de pérdida 0–100 en vez de PASA/ENTRA; medir calibración. Si en 2 semanas no supera
     al azar, quitarlo.
  4. SENTIMIENTO: llamarlo solo si NEWS encuentra catalizador, o quitarlo (~0,5 $/día menos).
  5. NEWS: respuesta concreta (¿catalizador?, fecha, a favor/en contra) para poder medirlo.
  6. SCOUT: no tocar el retroceso; estudiar donchian10 como segunda fuente cuando lleve semanas.
  7. JEFE: v2 tal cual; no usar su confianza para el tamaño hasta ≥ 50 operaciones.
  Ojo al juzgar: una sola semana y bajista; hace falta ver la mesa en semanas alcistas o laterales.
