"""RIESGO (reglas, con veto): filtro de mercado (BTC), pérdida diaria, nº de posiciones,
tamaño de cada operación y stop obligatorio. Nadie compra sin su visto bueno."""
from .. import config
from ..indicadores import ema


def mercado(velas_btc):
    """BTC alcista = precio por encima de su media de 200 velas (50 h) y media de 50 por encima de la de 200."""
    c = [v[4] for v in velas_btc]
    e50, e200 = ema(c, 50)[-1], ema(c, 200)[-1]
    ok = c[-1] > e200 and e50 > e200
    txt = (f"BTC {c[-1]:,.0f} USDT: {'alcista' if ok else 'bajista'} "
           f"(media de 50 h {e200:,.0f}). {'Se permiten compras.' if ok else 'No se compra nada.'}")
    return ok, txt.replace(",", ".")


def direccion(mercado_ok):
    """Hacia dónde mira la mesa: con BTC alcista busca subidas; con BTC bajista, caídas (solo futuros)."""
    if mercado_ok:
        return "largo"
    return "corto" if (config.FUTUROS_ACTIVOS and config.PERMITIR_CORTOS) else "largo"


def nuevo_dia(estado, dia, valor):
    if estado.get("dia") != dia:
        estado.update(dia=dia, valor_inicio_dia=valor, pausa_dia=False)


def puede_abrir(estado, valor, mercado_ok):
    if not mercado_ok:
        return False, "mercado bajista"
    if estado.get("pausa_dia"):
        return False, "pausa por pérdida diaria"
    if valor < estado["valor_inicio_dia"] * (1 - config.PERDIDA_DIARIA_MAX):
        estado["pausa_dia"] = True
        return False, f"pérdida diaria superior al {config.PERDIDA_DIARIA_MAX:.0%}: no abro nada más hoy"
    if len(estado["posiciones"]) >= config.MAX_POSICIONES:
        return False, f"ya hay {config.MAX_POSICIONES} posiciones abiertas"
    return True, ""


def prefiltro(estado, simbolo, plan, t_ms):
    """Filtro barato antes de llamar a la IA."""
    lado = plan.get("lado", "largo")
    fut = estado.get("futuros", {}).get("posiciones", {})
    if simbolo in estado["posiciones"] or simbolo in fut:
        return False, "ya está en cartera"
    hasta = estado.get("enfriamiento", {}).get(simbolo, 0)
    if t_ms < hasta:
        return False, f"ya se debatió hace poco (espera {round((hasta - t_ms) / 3_600_000, 1)} h)"
    if not plan["valido"]:
        return False, plan["motivo"]
    if config.EXIGIR_TENDENCIA_PROPIA:
        tec = plan["tec"]
        if lado == "largo" and not (tec["tendencia"] == "alcista" and tec["sobre_ema200"]):
            return False, "la moneda no está en tendencia alcista propia (solo se compran subidas a favor de tendencia)"
        if lado == "corto" and not (tec["tendencia"] == "bajista" and not tec["sobre_ema200"]):
            return False, "la moneda no está en tendencia bajista propia (solo se va en corto a favor de tendencia)"
    tec = plan["tec"]
    if lado == "largo" and tec["rsi"] > config.RSI_MAX_LARGO:
        return False, f"demasiado tarde: sobrecompra (RSI {tec['rsi']} > {config.RSI_MAX_LARGO})"
    if lado == "corto" and tec["rsi"] < config.RSI_MIN_CORTO:
        return False, f"demasiado tarde: sobreventa (RSI {tec['rsi']} < {config.RSI_MIN_CORTO})"
    if abs(tec["dist_ema50_atr"]) > config.ESTIRAMIENTO_MAX_ATR:
        return False, f"demasiado tarde: precio muy estirado ({tec['dist_ema50_atr']} ATR de su media)"
    if plan["rr"] < config.RR_MIN:
        return False, f"beneficio/riesgo neto {plan['rr']} < {config.RR_MIN}"
    return True, ""


def dimensionar(plan, valor, saldo):
    """Arriesga el 1 % del capital hasta el stop, con un máximo del 25 % del capital en la moneda."""
    px = plan["entrada"] * (1 + config.DESLIZAMIENTO)
    riesgo_unidad = px - plan["stop"]
    if riesgo_unidad <= 0:
        return None, "stop por encima de la entrada"
    cantidad = min(valor * config.RIESGO_POR_OPERACION / riesgo_unidad, valor * config.PESO_MAX / px)
    coste = cantidad * px * (1 + config.COMISION)
    if coste > saldo:
        cantidad = saldo / (px * (1 + config.COMISION)) * 0.999
        coste = cantidad * px * (1 + config.COMISION)
    if coste < 50:
        return None, "no hay saldo suficiente"
    return dict(cantidad=cantidad, precio=px, coste=coste, peso=coste / valor,
                riesgo_usd=cantidad * riesgo_unidad), ""


# ---------------- cartera de futuros ----------------

def precio_liquidacion(entrada, lado, apalancamiento=None):
    lev = apalancamiento or config.APALANCAMIENTO
    if lado == "largo":
        return entrada * (1 - 1 / lev + config.MARGEN_MANTENIMIENTO)
    return entrada * (1 + 1 / lev - config.MARGEN_MANTENIMIENTO)


def puede_abrir_futuros(fut, valor, lado, mercado_ok):
    if lado == "largo" and not mercado_ok:
        return False, "mercado bajista: en futuros solo se abren cortos"
    if lado == "corto" and mercado_ok:
        return False, "mercado alcista: en futuros solo se abren largos"
    if fut.get("pausa_dia"):
        return False, "pausa por pérdida diaria en futuros"
    if valor < fut.get("valor_inicio_dia", valor) * (1 - config.PERDIDA_DIARIA_MAX):
        fut["pausa_dia"] = True
        return False, f"pérdida diaria en futuros superior al {config.PERDIDA_DIARIA_MAX:.0%}: no abro más hoy"
    if len(fut["posiciones"]) >= config.MAX_POSICIONES:
        return False, f"ya hay {config.MAX_POSICIONES} posiciones de futuros abiertas"
    return True, ""


def dimensionar_futuros(plan, valor, libre):
    """Mismo riesgo que en spot (1 % del capital hasta el stop). El apalancamiento solo reduce la
    garantía inmovilizada (20 % con x5); el tamaño máximo es el 100 % del capital por posición."""
    lado = plan.get("lado", "largo")
    k = 1 if lado == "largo" else -1
    px = plan["entrada"] * (1 + k * config.DESLIZAMIENTO)
    riesgo_unidad = k * (px - plan["stop"])
    if riesgo_unidad <= 0:
        return None, "stop al lado equivocado de la entrada"
    cantidad = min(valor * config.RIESGO_POR_OPERACION / riesgo_unidad, valor * config.NOCIONAL_MAX_FUT / px)
    nocional = cantidad * px
    margen = nocional / config.APALANCAMIENTO
    comision = nocional * config.COMISION_FUT
    if margen + comision > libre:
        f = libre / (margen + comision) * 0.999
        cantidad *= f; nocional *= f; margen *= f; comision *= f
    if margen < 10:
        return None, "no hay garantía libre suficiente"
    liq = precio_liquidacion(px, lado)
    if (lado == "largo" and liq >= plan["stop"]) or (lado == "corto" and liq <= plan["stop"]):
        return None, "la liquidación quedaría antes que el stop"
    return dict(cantidad=cantidad, precio=px, nocional=nocional, margen=margen, comision=comision,
                peso=nocional / valor, riesgo_usd=cantidad * riesgo_unidad, liquidacion=liq, lado=lado), ""
