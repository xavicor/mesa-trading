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
    if simbolo in estado["posiciones"]:
        return False, "ya está en cartera"
    hasta = estado.get("enfriamiento", {}).get(simbolo, 0)
    if t_ms < hasta:
        return False, f"ya se debatió hace poco (espera {round((hasta - t_ms) / 3_600_000, 1)} h)"
    if not plan["valido"]:
        return False, plan["motivo"]
    if config.EXIGIR_TENDENCIA_PROPIA and not (plan["tec"]["tendencia"] == "alcista" and plan["tec"]["sobre_ema200"]):
        return False, "la moneda no está en tendencia alcista propia (solo se compran subidas a favor de tendencia)"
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
