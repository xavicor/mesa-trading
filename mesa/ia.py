"""Cliente de IA (xAI/Grok o Anthropic) con control de gasto.

Si no hay clave, o se acaba el presupuesto, `disponible()` devuelve False y los agentes de IA
trabajan en "modo reglas" (heurísticas sencillas). Así la mesa nunca se para."""
import json, re, time, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone

from . import config


def extraer_json(texto):
    """Saca el primer objeto JSON {...} de un texto (la IA a veces añade frases alrededor)."""
    if not texto:
        return None
    texto = re.sub(r"```(?:json)?", "", texto)
    ini = texto.find("{")
    while ini != -1:
        nivel = 0
        for i in range(ini, len(texto)):
            if texto[i] == "{":
                nivel += 1
            elif texto[i] == "}":
                nivel -= 1
                if nivel == 0:
                    try:
                        return json.loads(texto[ini:i + 1])
                    except json.JSONDecodeError:
                        break
        ini = texto.find("{", ini + 1)
    return None


def _post(url, cuerpo, cabeceras, timeout=150):
    req = urllib.request.Request(url, data=json.dumps(cuerpo).encode(), method="POST",
                                 headers=dict({"Content-Type": "application/json"}, **cabeceras))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"IA HTTP {e.code}: {e.read().decode()[:300]}")
    except (urllib.error.URLError, TimeoutError) as e:
        raise RuntimeError(f"IA HTTP 503: sin conexión ({e})")


class IA:
    def __init__(self, estado):
        self.gasto = estado.setdefault("gasto_ia", {"total_usd": 0.0, "llamadas": 0, "debates_dia": {}})
        self.proveedor = config.IA_PROVEEDOR

    # ---- presupuesto ----
    def disponible(self):
        return self.proveedor in ("xai", "anthropic") and self.gasto["total_usd"] < config.PRESUPUESTO_IA_USD

    def debates_hoy(self):
        return self.gasto["debates_dia"].get(datetime.now(timezone.utc).strftime("%Y-%m-%d"), 0)

    def cupo_disponible(self, ahora_utc=None):
        """El cupo diario se reparte: a las 00 h UTC hay 1 debate, a las 03 h otro, etc. (lo no usado se guarda)."""
        ahora_utc = ahora_utc or datetime.now(timezone.utc)
        ganados = min(config.MAX_DEBATES_DIA, 1 + ahora_utc.hour // config.HORAS_POR_DEBATE)
        return self.debates_hoy() < ganados

    def contar_debate(self):
        hoy = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        d = self.gasto["debates_dia"]
        d[hoy] = d.get(hoy, 0) + 1
        for k in sorted(d)[:-10]:  # guardar solo los últimos 10 días
            del d[k]

    def _apuntar(self, coste):
        self.gasto["total_usd"] = round(self.gasto["total_usd"] + coste, 5)
        self.gasto["llamadas"] += 1

    # ---- llamada ----
    def preguntar(self, sistema, usuario, buscar=None, max_tokens=700):
        """buscar: None, "web", "x" o "web+x". Devuelve (texto, coste_usd).
        Si el modelo está saturado (429) o falla el servidor (5xx), reintenta con espera y,
        al final, prueba con el modelo de reserva."""
        if self.proveedor not in ("xai", "anthropic"):
            raise RuntimeError("Sin proveedor de IA")
        modelos = [config.XAI_MODELO, config.XAI_MODELO_RESERVA] if self.proveedor == "xai" else [config.ANTHROPIC_MODELO]
        ultimo_error = None
        for modelo in modelos:
            for espera in (0, 6, 20):
                if espera:
                    time.sleep(espera)
                try:
                    if self.proveedor == "xai":
                        texto, coste = self._xai(sistema, usuario, buscar, max_tokens, modelo)
                    else:
                        texto, coste = self._anthropic(sistema, usuario, buscar, max_tokens)
                    self._apuntar(coste)
                    return texto, coste
                except RuntimeError as e:
                    ultimo_error = e
                    codigo = str(e)[8:11]
                    if not (codigo == "429" or codigo.startswith("5") or "timed out" in str(e)):
                        raise  # error de clave, de petición...: reintentar no sirve
        raise ultimo_error

    def _xai(self, sistema, usuario, buscar, max_tokens, modelo=None):
        modelo = modelo or config.XAI_MODELO
        herramientas = []
        if buscar and "web" in buscar:
            herramientas.append({"type": "web_search"})
        if buscar and "x" in buscar.split("+"):
            desde = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%d")
            herramientas.append({"type": "x_search", "from_date": desde})
        cuerpo = {"model": modelo, "max_output_tokens": max_tokens,
                  "input": [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}]}
        if herramientas:
            cuerpo["tools"] = herramientas
        cab = {"Authorization": "Bearer " + config.XAI_API_KEY}
        try:
            r = _post("https://api.x.ai/v1/responses", cuerpo, cab)
        except RuntimeError as e:
            if "from_date" in str(e) or "400" in str(e)[:12]:
                for h in herramientas:
                    h.pop("from_date", None)
                r = _post("https://api.x.ai/v1/responses", cuerpo, cab)
            else:
                raise
        texto = r.get("output_text") or ""
        busquedas_web = busquedas_x = 0
        for item in r.get("output", []):
            tipo = item.get("type", "")
            if tipo == "message":
                for c in item.get("content", []):
                    if c.get("type") in ("output_text", "text"):
                        texto += c.get("text", "")
            elif "web_search" in tipo:
                busquedas_web += 1
            elif "x_search" in tipo or "x_" in tipo:
                busquedas_x += 1
        u = r.get("usage", {}) or {}
        if u.get("cost_in_usd_ticks"):  # si xAI informa del coste real, lo usamos
            coste = u["cost_in_usd_ticks"] / 1e10
        else:
            pe, ps = config.PRECIO_TOKENS.get(modelo, (2.0, 6.0))
            coste = (u.get("input_tokens", 0) * pe + u.get("output_tokens", 0) * ps) / 1e6
            coste += busquedas_web * config.PRECIO_BUSQUEDA_WEB
            coste += busquedas_x * config.POSTS_X_SUPUESTOS * config.PRECIO_POST_X
        return texto.strip(), coste

    def _anthropic(self, sistema, usuario, buscar, max_tokens):
        cuerpo = {"model": config.ANTHROPIC_MODELO, "max_tokens": max_tokens, "system": sistema,
                  "messages": [{"role": "user", "content": usuario}]}
        if buscar:  # Anthropic no puede leer X directamente: se usa la búsqueda web
            cuerpo["tools"] = [{"type": "web_search_20250305", "name": "web_search", "max_uses": 2}]
        r = _post("https://api.anthropic.com/v1/messages", cuerpo,
                  {"x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01"})
        texto = "".join(b.get("text", "") for b in r.get("content", []) if b.get("type") == "text")
        u = r.get("usage", {}) or {}
        pe, ps = config.PRECIO_TOKENS.get(config.ANTHROPIC_MODELO, (1.0, 5.0))
        coste = (u.get("input_tokens", 0) * pe + u.get("output_tokens", 0) * ps) / 1e6
        coste += (u.get("server_tool_use", {}) or {}).get("web_search_requests", 0) * 0.01
        return texto.strip(), coste


def preguntar_json(ia, sistema, usuario, buscar=None, max_tokens=700):
    """Pregunta y devuelve (dict, coste). Si la IA falla, devuelve (None, coste) y no rompe el ciclo."""
    inicio = time.time()
    try:
        texto, coste = ia.preguntar(sistema, usuario, buscar, max_tokens)
    except Exception as e:  # red, límite, clave mala...
        return {"error": str(e)[:200]}, 0.0
    datos = extraer_json(texto)
    if datos is None:
        datos = {"error": "respuesta sin JSON", "texto": texto[:300]}
    datos["_segundos"] = round(time.time() - inicio, 1)
    return datos, coste
