"""Datos de mercado de Binance (API pública de datos, sin cuenta ni claves).
api.binance.com da error 451 desde algunos sitios; data-api.binance.vision funciona."""
import json, time, urllib.request, urllib.parse

API = "https://data-api.binance.vision/api/v3"
EXCLUIR = {"USDC", "FDUSD", "TUSD", "USDP", "DAI", "EUR", "AEUR", "USD1", "BFUSD", "XUSD", "PAXG",
           "WBTC", "WBETH", "BNSOL", "USDE", "RLUSD", "XAUT", "U", "SNDKB", "SOXLB", "BUSD", "USDS",
           "PYUSD", "EURI", "USTC", "UST", "GBP", "TRY", "BRL",
           "MUB", "CRCLB", "NVDAB", "TSLAB", "AAPLB", "COINB", "MSTRB", "HOODB"}  # acciones tokenizadas


def _get(ruta, **params):
    url = f"{API}/{ruta}" + ("?" + urllib.parse.urlencode(params) if params else "")
    for intento in range(3):
        try:
            with urllib.request.urlopen(url, timeout=20) as r:
                return json.load(r)
        except Exception:
            if intento == 2:
                raise
            time.sleep(2 * (intento + 1))


OTRAS_COTIZACIONES = ("USDC", "FDUSD", "TRY", "BTC", "ETH", "EUR", "JPY", "BRL")


def es_accion_tokenizada(base, pares):
    """Las acciones/fondos tokenizados de Binance acaban en B y solo cotizan contra USDT.
    Las criptos reales que acaban en B (ARB, SHIB, CKB, TRB...) cotizan también contra otras monedas.
    (Efecto secundario aceptado: excluye criptos menores en B que solo cotizan en USDT, p. ej. DGB.)"""
    return base.endswith("B") and not any(base + q in pares for q in OTRAS_COTIZACIONES)


def ahora_ms():
    return int(time.time() * 1000)


def universo(n=30):
    """Los n pares USDT con más volumen en 24 h, sin monedas estables, oro ni tokens apalancados."""
    t = _get("ticker/24hr")
    pares = {x["symbol"] for x in t}
    out = []
    for x in t:
        s = x["symbol"]
        if not s.endswith("USDT"):
            continue
        base = s[:-4]
        if base in EXCLUIR or base.endswith(("UP", "DOWN", "BULL", "BEAR")):
            continue
        if len(base) >= 5 and base.endswith("B") and base[:-1].isalpha():  # acciones tokenizadas (SNDKB, CRCLB...)
            continue
        if es_accion_tokenizada(base, pares):  # también las cortas (QQQB, AMDB, SPYB...)
            continue
        if float(x["lastPrice"]) <= 0 or float(x["quoteVolume"]) <= 0 or int(x.get("count", 1)) == 0:
            continue
        # fuera monedas estables "camufladas": en 24 h apenas se mueven (< 0,6 % de rango)
        if float(x["highPrice"]) / max(float(x["lowPrice"]), 1e-12) - 1 < 0.006 or "USD" in base:
            continue
        out.append(dict(simbolo=s, volumen_24h=float(x["quoteVolume"]), cambio_24h=float(x["priceChangePercent"]) / 100))
    out.sort(key=lambda x: x["volumen_24h"], reverse=True)
    return out[:n]


def _convertir(d, hasta_ms):
    # [t, open, high, low, close, volumen_usdt]; solo velas cerradas
    return [[k[0], float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[7])] for k in d if k[6] < hasta_ms]


def velas(simbolo, intervalo="15m", limite=300):
    return _convertir(_get("klines", symbol=simbolo, interval=intervalo, limit=limite), ahora_ms())


def velas_desde(simbolo, desde_ms, intervalo="15m"):
    out, inicio, ahora = [], desde_ms, ahora_ms()
    while True:
        d = _get("klines", symbol=simbolo, interval=intervalo, startTime=inicio, limit=1000)
        if not d:
            break
        out += _convertir(d, ahora)
        if len(d) < 1000:
            break
        inicio = d[-1][0] + 1
    return out


def precio(simbolo):
    return float(_get("ticker/price", symbol=simbolo)["price"])


def financiacion(simbolo):
    """Tasa de financiación actual del perpetuo (cada 8 h). Si no se puede leer, devuelve None."""
    try:
        url = "https://www.binance.com/fapi/v1/premiumIndex?" + urllib.parse.urlencode({"symbol": simbolo})
        with urllib.request.urlopen(url, timeout=10) as r:
            return float(json.load(r)["lastFundingRate"])
    except Exception:
        return None
