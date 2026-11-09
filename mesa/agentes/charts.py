"""CHARTS (reglas): para una candidata calcula entrada, stop y objetivo según el gráfico."""
from .. import config
from ..indicadores import atr, ema, rsi


def tecnico(velas):
    c = [v[4] for v in velas]
    a = atr(velas)[-1]
    e50 = ema(c, 50)[-1]
    e200 = ema(c, 200)[-1]
    ult = velas[-1]
    rango = ult[2] - ult[3]
    return dict(
        atr=a, rsi=round(rsi(c)[-1], 1), ema50=e50, ema200=e200,
        dist_ema50_atr=round((c[-1] - e50) / a, 2) if a else 0,
        tendencia="alcista" if e50 > e200 else "bajista",
        sobre_ema200=c[-1] > e200,
        mecha_sup=round((ult[2] - max(ult[1], ult[4])) / rango, 2) if rango else 0,
        mecha_inf=round((min(ult[1], ult[4]) - ult[3]) / rango, 2) if rango else 0,
    )


def plan(velas, lado="largo"):
    """Devuelve un plan de operación o {'valido': False, 'motivo': ...}.
    En largo el stop va por debajo y el objetivo por encima; en corto, al revés."""
    t = tecnico(velas)
    k = 1 if lado == "largo" else -1
    entrada, a = velas[-1][4], t["atr"]
    if a <= 0:
        return dict(valido=False, motivo="sin volatilidad medible", tec=t, lado=lado)
    # stop tras el último mínimo (largo) o máximo (corto) de las últimas 2 h, con un margen de 0,2 ATR
    extremo = min(v[3] for v in velas[-8:]) if k == 1 else max(v[2] for v in velas[-8:])
    dist = k * (entrada - extremo) + 0.2 * a
    dist = max(dist, config.STOP_MIN_ATR * a)            # ni demasiado cerca...
    dist = min(dist, config.STOP_MAX_ATR * a)            # ...ni demasiado lejos
    dist = max(dist, entrada * config.STOP_MIN_PCT)      # y nunca tan cerca que lo coman los costes
    stop = entrada - k * dist
    costes = 2 * (config.COMISION + config.DESLIZAMIENTO) * entrada  # ida y vuelta (los de spot, más caros)
    # nivel de 24 h a favor: resistencia (largo) o soporte (corto), sin las últimas velas
    nivel = max(v[2] for v in velas[-96:-4]) if k == 1 else min(v[3] for v in velas[-96:-4])
    espacio = k * (nivel - entrada)
    if espacio > 1.5 * dist:
        objetivo = entrada + k * min(espacio, 4 * dist)
        base = "resistencia de 24 h" if k == 1 else "soporte de 24 h"
    else:
        objetivo = entrada + k * (costes + 2 * (dist + costes))  # 2 veces el riesgo, ya pagados los costes
        base = "2 veces el riesgo neto (zona libre " + ("arriba)" if k == 1 else "abajo)")
    rr = (k * (objetivo - entrada) - costes) / (dist + costes)   # beneficio/riesgo NETO
    p = dict(valido=True, lado=lado, entrada=entrada, stop=stop, objetivo=objetivo, rr=round(rr, 2),
             rr_bruto=round(k * (objetivo - entrada) / dist, 2),
             riesgo_pct=round(dist / entrada, 4), base_objetivo=base, tec=t)
    if p["riesgo_pct"] > config.RIESGO_MAX_PCT:
        p.update(valido=False, motivo=f"stop demasiado lejos ({p['riesgo_pct']:.1%})")
    return p


def fmt(x):
    return f"{x:.6g}"


def mensaje(simbolo, p):
    if not p.get("entrada"):
        return f"{simbolo[:-4]}: {p['motivo']}."
    corto = p.get("lado") == "corto"
    txt = (f"{simbolo[:-4]}{' en CORTO' if corto else ''}: entrada {fmt(p['entrada'])}, "
           f"stop {fmt(p['stop'])} ({p['stop'] / p['entrada'] - 1:+.1%}), "
           f"objetivo {fmt(p['objetivo'])} ({p['objetivo'] / p['entrada'] - 1:+.1%}) por {p['base_objetivo']}. "
           f"Beneficio/riesgo {p['rr']} neto de comisiones. RSI {p['tec']['rsi']}.")
    if not p["valido"]:
        txt += f" No vale: {p['motivo']}."
    return txt
