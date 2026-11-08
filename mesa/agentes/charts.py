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
    )


def plan(velas):
    """Devuelve un plan de operación o {'valido': False, 'motivo': ...}."""
    t = tecnico(velas)
    entrada, a = velas[-1][4], t["atr"]
    if a <= 0:
        return dict(valido=False, motivo="sin volatilidad medible", tec=t)
    soporte = min(v[3] for v in velas[-8:])           # mínimo de las últimas 2 h
    stop = soporte - 0.2 * a
    stop = min(stop, entrada - config.STOP_MIN_ATR * a)  # ni demasiado cerca...
    stop = max(stop, entrada - config.STOP_MAX_ATR * a)  # ...ni demasiado lejos
    stop = min(stop, entrada * (1 - config.STOP_MIN_PCT))  # y nunca tan cerca que lo coman los costes
    riesgo = entrada - stop
    costes = 2 * (config.COMISION + config.DESLIZAMIENTO) * entrada  # ida y vuelta
    resistencia = max(v[2] for v in velas[-96:-4])    # máximo de 24 h (sin las últimas velas)
    objetivo_2r = entrada + costes + 2 * (riesgo + costes)  # gana 2 veces lo que arriesga, ya pagados los costes
    if resistencia > entrada + 1.5 * riesgo:
        objetivo, base = min(resistencia, entrada + 4 * riesgo), "resistencia de 24 h"
    else:
        objetivo, base = objetivo_2r, "2 veces el riesgo neto (zona libre arriba)"
    rr = (objetivo - entrada - costes) / (riesgo + costes)            # beneficio/riesgo NETO
    p = dict(valido=True, entrada=entrada, stop=stop, objetivo=objetivo, rr=round(rr, 2),
             rr_bruto=round((objetivo - entrada) / riesgo, 2),
             riesgo_pct=round(riesgo / entrada, 4), base_objetivo=base, tec=t)
    if p["riesgo_pct"] > config.RIESGO_MAX_PCT:
        p.update(valido=False, motivo=f"stop demasiado lejos ({p['riesgo_pct']:.1%})")
    return p


def fmt(x):
    return f"{x:.6g}"


def mensaje(simbolo, p):
    if not p.get("entrada"):
        return f"{simbolo[:-4]}: {p['motivo']}."
    txt = (f"{simbolo[:-4]}: entrada {fmt(p['entrada'])}, stop {fmt(p['stop'])} (−{p['riesgo_pct']:.1%}), "
           f"objetivo {fmt(p['objetivo'])} (+{(p['objetivo'] / p['entrada'] - 1):.1%}) por {p['base_objetivo']}. "
           f"Beneficio/riesgo {p['rr']} neto de comisiones. RSI {p['tec']['rsi']}.")
    if not p["valido"]:
        txt += f" No vale: {p['motivo']}."
    return txt
