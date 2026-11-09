"""EJECUCIÓN (reglas): compra y vende en simulación (comisión 0,1 % + deslizamiento 0,05 % por lado),
vigila stops, objetivos y tiempo máximo vela a vela, y registra cada operación."""
from .. import config


def valor_cartera(estado, precios):
    return estado["saldo"] + sum(p["cantidad"] * precios.get(s, p["ultimo"]) for s, p in estado["posiciones"].items())


def comprar(estado, simbolo, plan, tam, t_ms, propuesta_id=None):
    estado["saldo"] -= tam["coste"]
    estado["posiciones"][simbolo] = dict(
        t=t_ms, entrada=tam["precio"], cantidad=tam["cantidad"], coste=tam["coste"],
        stop=plan["stop"], stop_inicial=plan["stop"], objetivo=plan["objetivo"],
        revisado_hasta=t_ms, ultimo=plan["entrada"], maximo=plan["entrada"], propuesta_id=propuesta_id)
    return (f"Compro {simbolo[:-4]}: {tam['cantidad']:.6g} a {tam['precio']:.6g} "
            f"({tam['coste']:.2f} USDT, {tam['peso']:.0%} de la cartera). Stop {plan['stop']:.6g}, objetivo {plan['objetivo']:.6g}.")


def _vender(estado, simbolo, precio, t_ms, motivo):
    p = estado["posiciones"].pop(simbolo)
    px = precio * (1 - config.DESLIZAMIENTO)
    neto = p["cantidad"] * px * (1 - config.COMISION)
    estado["saldo"] += neto
    res = neto - p["coste"]
    riesgo_inicial = (p["entrada"] - p["stop_inicial"]) * p["cantidad"]
    return dict(simbolo=simbolo, entrada_t=p["t"], salida_t=t_ms, entrada=p["entrada"], salida=px,
                cantidad=p["cantidad"], coste=round(p["coste"], 2), resultado=round(res, 2),
                pct=round(100 * res / p["coste"], 2), r=round(res / riesgo_inicial, 2) if riesgo_inicial > 0 else 0,
                motivo=motivo, propuesta_id=p.get("propuesta_id"))


def vigilar(estado, velas_por_simbolo):
    """Recorre las velas nuevas de cada posición. Si en la misma vela se tocan stop y objetivo,
    se supone lo peor (stop). Devuelve la lista de operaciones cerradas."""
    cerradas = []
    for s in list(estado["posiciones"]):
        p = estado["posiciones"][s]
        for t, o, h, l, c, _ in velas_por_simbolo.get(s, []):
            if t < p["revisado_hasta"]:
                continue
            p["revisado_hasta"] = t + 900_000
            p["ultimo"] = c
            motivo = precio = None
            if o <= p["stop"]:
                motivo, precio = "stop (hueco)", o
            elif l <= p["stop"]:
                motivo, precio = ("stop" if p["stop"] < p["entrada"] else "stop en break-even"), p["stop"]
            elif h >= p["objetivo"]:
                motivo, precio = "objetivo", max(p["objetivo"], o)
            elif t + 900_000 - p["t"] >= config.MAX_HORAS_POSICION * 3_600_000:
                motivo, precio = f"tiempo ({config.MAX_HORAS_POSICION} h)", c
            if motivo:
                cerradas.append(_vender(estado, s, precio, t + 900_000, motivo))
                break
            # al ganar 1R, el stop sube a la entrada (ya no se puede perder en esta operación)
            p["maximo"] = max(p["maximo"], h)
            r1 = p["entrada"] + config.BREAKEVEN_R * (p["entrada"] - p["stop_inicial"])
            if p["maximo"] >= r1 and p["stop"] < p["entrada"]:
                p["stop"] = p["entrada"] * (1 + 2 * (config.COMISION + config.DESLIZAMIENTO))
    return cerradas


def mensaje_venta(op):
    return (f"Vendo {op['simbolo'][:-4]} por {op['motivo']}: {op['resultado']:+.2f} USDT "
            f"({op['pct']:+.2f} %, {op['r']:+.2f}R).")


# ---------------- cartera de futuros (x5, largos y cortos) ----------------
OCHO_H = 8 * 3_600_000


def nueva_cartera_futuros():
    return dict(saldo=config.SALDO_INICIAL, posiciones={}, valor_inicio_dia=config.SALDO_INICIAL,
                pausa_dia=False, dia=None)


def _pnl(p, precio):
    k = 1 if p["lado"] == "largo" else -1
    return k * p["cantidad"] * (precio - p["entrada"])


def valor_futuros(fut, precios):
    return fut["saldo"] + sum(p["margen"] + _pnl(p, precios.get(s, p["ultimo"])) - p["financiacion"]
                              for s, p in fut["posiciones"].items())


def abrir_futuros(fut, simbolo, plan, tam, t_ms, propuesta_id=None):
    fut["saldo"] -= tam["margen"] + tam["comision"]
    lado = tam["lado"]
    fut["posiciones"][simbolo] = dict(
        lado=lado, t=t_ms, entrada=tam["precio"], cantidad=tam["cantidad"], margen=tam["margen"],
        comision_entrada=tam["comision"], stop=plan["stop"], stop_inicial=plan["stop"], objetivo=plan["objetivo"],
        liquidacion=tam["liquidacion"], revisado_hasta=t_ms, ultimo=plan["entrada"], extremo=plan["entrada"],
        financiacion=0.0, apalancamiento=config.APALANCAMIENTO, propuesta_id=propuesta_id)
    verbo = "Abro LARGO" if lado == "largo" else "Abro CORTO"
    return (f"Futuros x{config.APALANCAMIENTO}: {verbo} en {simbolo[:-4]} a {tam['precio']:.6g} "
            f"(tamaño {tam['nocional']:.0f} USDT, garantía {tam['margen']:.0f} USDT). Stop {plan['stop']:.6g}, "
            f"objetivo {plan['objetivo']:.6g}, liquidación {tam['liquidacion']:.6g}.")


def _cerrar_futuros(fut, simbolo, precio, t_ms, motivo):
    p = fut["posiciones"].pop(simbolo)
    k = 1 if p["lado"] == "largo" else -1
    if motivo == "LIQUIDACIÓN":
        px, comision, neto = precio, 0.0, 0.0  # se pierde toda la garantía
    else:
        px = precio * (1 - k * config.DESLIZAMIENTO)
        comision = p["cantidad"] * px * config.COMISION_FUT
        neto = max(0.0, p["margen"] + k * p["cantidad"] * (px - p["entrada"]) - comision - p["financiacion"])
    fut["saldo"] += neto
    res = neto - p["margen"] - p["comision_entrada"]
    riesgo_ini = p["cantidad"] * abs(p["entrada"] - p["stop_inicial"])
    return dict(simbolo=simbolo, cartera="futuros", lado=p["lado"], apalancamiento=p["apalancamiento"],
                entrada_t=p["t"], salida_t=t_ms, entrada=p["entrada"], salida=px, cantidad=p["cantidad"],
                coste=round(p["margen"], 2), resultado=round(res, 2),
                pct=round(100 * res / p["margen"], 2),  # sobre la garantía
                r=round(res / riesgo_ini, 2) if riesgo_ini > 0 else 0, motivo=motivo,
                financiacion=round(p["financiacion"], 4), propuesta_id=p.get("propuesta_id"))


def vigilar_futuros(fut, velas_por_simbolo, tasas=None):
    """Igual que en spot, en las dos direcciones, más financiación cada 8 h y liquidación.
    Si en una vela se tocan stop y objetivo, se supone lo peor (stop)."""
    tasas = tasas or {}
    cerradas = []
    for s in list(fut["posiciones"]):
        p = fut["posiciones"][s]
        k = 1 if p["lado"] == "largo" else -1
        tasa = tasas.get(s)
        tasa = config.FINANCIACION_DEFECTO if tasa is None else tasa
        for t, o, h, l, c, _ in velas_por_simbolo.get(s, []):
            if t < p["revisado_hasta"]:
                continue
            fin_vela = t + 900_000
            p["revisado_hasta"] = fin_vela
            p["ultimo"] = c
            if fin_vela % OCHO_H == 0:  # pago de financiación (00, 08 y 16 h UTC)
                p["financiacion"] += k * p["cantidad"] * c * tasa
            contra = l if k == 1 else h          # peor precio de la vela para la posición
            a_favor = h if k == 1 else l         # mejor precio de la vela
            motivo = precio = None
            if k * (o - p["liquidacion"]) <= 0:
                motivo, precio = "LIQUIDACIÓN", p["liquidacion"]
            elif k * (o - p["stop"]) <= 0:
                motivo, precio = "stop (hueco)", o
            elif k * (contra - p["liquidacion"]) <= 0 and k * (p["liquidacion"] - p["stop"]) > 0:
                motivo, precio = "LIQUIDACIÓN", p["liquidacion"]
            elif k * (contra - p["stop"]) <= 0:
                en_ganancia = k * (p["stop"] - p["entrada"]) >= 0
                motivo, precio = ("stop en break-even" if en_ganancia else "stop"), p["stop"]
            elif k * (a_favor - p["objetivo"]) >= 0:
                motivo, precio = "objetivo", (max(p["objetivo"], o) if k == 1 else min(p["objetivo"], o))
            elif fin_vela - p["t"] >= config.MAX_HORAS_POSICION * 3_600_000:
                motivo, precio = f"tiempo ({config.MAX_HORAS_POSICION} h)", c
            if motivo:
                cerradas.append(_cerrar_futuros(fut, s, precio, fin_vela, motivo))
                break
            # al ganar 1R, el stop pasa a precio de entrada (más costes)
            p["extremo"] = max(p["extremo"], h) if k == 1 else min(p["extremo"], l)
            r1 = p["entrada"] + k * config.BREAKEVEN_R * abs(p["entrada"] - p["stop_inicial"])
            if k * (p["extremo"] - r1) >= 0 and k * (p["stop"] - p["entrada"]) < 0:
                p["stop"] = p["entrada"] * (1 + k * 2 * (config.COMISION_FUT + config.DESLIZAMIENTO))
    return cerradas


def mensaje_cierre_futuros(op):
    lado = "largo" if op["lado"] == "largo" else "corto"
    return (f"Futuros: cierro {lado} en {op['simbolo'][:-4]} por {op['motivo']}: {op['resultado']:+.2f} USDT "
            f"({op['pct']:+.1f} % sobre la garantía, {op['r']:+.2f}R).")
