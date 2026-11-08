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
