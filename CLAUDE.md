# Mesa de Trading (simulación)

Bot de trading de criptomonedas con una "mesa de agentes": 8 agentes, cada uno con una única tarea,
que debaten cada 15 min y dejan todo escrito en un chat. **Solo simulación** (dinero ficticio).
Propietario: Curti. Todo en español (código, mensajes, documentación).

## Arquitectura
- **GitHub Actions** (`.github/workflows/mesa.yml`) ejecuta `python -m mesa.ciclo` a los minutos 2, 17, 32 y 47 de cada hora.
- **Supabase** (proyecto `mesa-trading`, `https://kjnsxmhjupvywhxmcutt.supabase.co`, org "App Taller") guarda todo.
  Esquema en `supabase/esquema.sql`. Lectura pública (clave *publishable*), escritura solo con la clave secreta.
- **Vercel** sirve el panel estático `panel/index.html` (cuenta `curti`). Lee Supabase directamente cada 30 s.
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
panel/index.html      panel web (HTML+JS sin dependencias)
tests/test_mesa.py    pruebas (python -m unittest discover -s tests -t .)
```

## Orden de un ciclo
EJECUCIÓN vigila stops/objetivos vela a vela → RIESGO (filtro BTC, pérdida diaria, nº posiciones) →
evaluador cierra propuestas viejas → SCOUT → CHARTS → RIESGO prefiltro (sin IA) → NEWS, SENTIMIENTO,
ESCÉPTICO, JEFE (IA) → RIESGO dimensiona/veta → EJECUCIÓN compra. Máx. 2 debates/ciclo y 8/día con IA.

## Secretos (GitHub → Settings → Secrets → Actions)
`SUPABASE_SECRET_KEY`, `XAI_API_KEY`. Nunca en el código. La clave *publishable* de Supabase sí va en el panel (es pública).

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
