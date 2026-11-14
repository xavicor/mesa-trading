"""Cartera sombra «sin IA»: la misma mesa, pero sin debate.

Entra en TODAS las candidatas que pasan el prefiltro de RIESGO (sin IA), aunque el JEFE diga PASAR o no haya
cupo de debates. Usa las mismas piezas que la mesa (CHARTS para entrada/stop/objetivo, RIESGO para tamaño y
límites, EJECUCIÓN para costes, stops, break-even y tiempo máximo), con sus propias carteras de spot y futuros x5.
Así, la diferencia entre la mesa y la sombra es exactamente lo que aporta (o resta) la IA.

No habla en el chat ni toca las tablas de la mesa: todo se guarda en estado["sombra"].
Un fallo aquí nunca para la mesa (ciclo.py lo protege con try).
"""
from . import config
from .agentes import ejecucion, riesgo

MAX_OPS = 400
MAX_ENTRADAS = 60


def nueva(t_ms, valor_spot_mesa, valor_fut_mesa, btc):
    spot = dict(saldo=config.SALDO_INICIAL, posiciones={}, valor_inicio_dia=config.SALDO_INICIAL, pausa_dia=False, dia=None)
    return dict(inicio_ms=t_ms, spot=spot, futuros=ejecucion.nueva_cartera_futuros(),
                base=dict(spot=round(valor_spot_mesa, 2), futuros=round(valor_fut_mesa, 2), btc=btc),
                ops=[], entradas=[], curva=[])


def simbolos_abiertos(estado):
    s = estado.get("sombra") or {}
    return list((s.get("spot") or {}).get("posiciones", {})) + list((s.get("futuros") or {}).get("posiciones", {}))


def vigilar(estado, datos, precios, dia, tasa):
    """Crea la sombra la primera vez, vigila sus stops/objetivos y abre el día. `tasa(simbolo)` = financiación."""
    sb = estado.get("sombra")
    if sb is None:
        fut_mesa = estado.get("futuros")
        sb = estado["sombra"] = nueva(
            datos["BTCUSDT"][-1][0] + 900_000, ejecucion.valor_cartera(estado, precios),
            ejecucion.valor_futuros(fut_mesa, precios) if fut_mesa else config.SALDO_INICIAL, precios["BTCUSDT"])
    cerradas = [dict(op, cartera="spot", lado="largo") for op in ejecucion.vigilar(sb["spot"], datos)]
    tasas = {s: tasa(s) for s in sb["futuros"]["posiciones"]}
    cerradas += ejecucion.vigilar_futuros(sb["futuros"], datos, tasas)
    for op in cerradas:
        sb["ops"].append(_compacta(op))
    sb["ops"] = sb["ops"][-MAX_OPS:]
    riesgo.nuevo_dia(sb["spot"], dia, ejecucion.valor_cartera(sb["spot"], precios))
    riesgo.nuevo_dia(sb["futuros"], dia, ejecucion.valor_futuros(sb["futuros"], precios))
    return cerradas


def entrar(estado, simbolo, plan, precios, t_ms, lado, mercado_ok, motivo_scout=""):
    """La candidata ha pasado el prefiltro de RIESGO: la sombra entra donde sus propios límites lo permitan.
    Devuelve la entrada apuntada (para anotar después qué decidió el JEFE) o None si no entró en ninguna."""
    sb = estado.get("sombra")
    if sb is None:
        return None
    sp, fu = sb["spot"], sb["futuros"]
    if simbolo in sp["posiciones"] or simbolo in fu["posiciones"]:
        return None
    donde = []
    if lado == "largo":
        valor = ejecucion.valor_cartera(sp, precios)
        ok, _ = riesgo.puede_abrir(sp, valor, mercado_ok)
        tam, _ = riesgo.dimensionar(plan, valor, sp["saldo"]) if ok else (None, "")
        if tam:
            ejecucion.comprar(sp, simbolo, plan, tam, t_ms)
            donde.append("spot")
    if config.FUTUROS_ACTIVOS:
        vf = ejecucion.valor_futuros(fu, precios)
        ok, _ = riesgo.puede_abrir_futuros(fu, vf, lado, mercado_ok)
        tam, _ = riesgo.dimensionar_futuros(plan, vf, fu["saldo"]) if ok else (None, "")
        if tam:
            ejecucion.abrir_futuros(fu, simbolo, plan, tam, t_ms)
            donde.append("futuros")
    if not donde:
        return None
    e = dict(t=t_ms, simbolo=simbolo, lado=lado, carteras=donde, entrada=plan["entrada"], stop=plan["stop"],
             objetivo=plan["objetivo"], motivo=motivo_scout, jefe=None)
    sb["entradas"].append(e)
    sb["entradas"] = sb["entradas"][-MAX_ENTRADAS:]
    return e


def cierre(estado, precios, t_ms, valor_spot_mesa, valor_fut_mesa):
    """Valores para el panel y un punto de curva por hora: [t, sombra spot, sombra futuros, mesa spot, mesa futuros]."""
    sb = estado.get("sombra")
    if sb is None:
        return
    sb["valor_spot"] = round(ejecucion.valor_cartera(sb["spot"], precios), 2)
    sb["valor_futuros"] = round(ejecucion.valor_futuros(sb["futuros"], precios), 2)
    sb["precios_pos"] = {s: precios.get(s) for s in simbolos_abiertos(estado)}
    punto = [t_ms, sb["valor_spot"], sb["valor_futuros"], round(valor_spot_mesa, 2), round(valor_fut_mesa, 2)]
    hora = t_ms // 3_600_000
    if sb["curva"] and sb["curva"][-1][0] // 3_600_000 == hora:
        sb["curva"][-1] = punto
    else:
        sb["curva"].append(punto)


def _compacta(op):
    return {k: op.get(k) for k in ("simbolo", "cartera", "lado", "entrada_t", "salida_t", "entrada", "salida",
                                   "resultado", "r", "motivo")}
