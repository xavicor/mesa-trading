"""SCOUT (reglas): busca criptos con volumen raro o movimientos fuertes al alza."""
from .. import config
from ..indicadores import mediana


def medir(velas):
    """Métricas de la última vela cerrada."""
    c = [v[4] for v in velas]
    vol = [v[5] for v in velas]
    med = mediana(vol[-97:-1]) or 1e-9
    return dict(
        precio=c[-1],
        vol_ratio=vol[-1] / med,
        cambio_1h=c[-1] / c[-5] - 1,
        cambio_4h=c[-1] / c[-17] - 1,
        cambio_24h=c[-1] / c[-97] - 1,
    )


def buscar(datos, lado="largo"):
    """datos: {simbolo: velas 15m}. lado: "largo" (busca subidas) o "corto" (busca caídas).
    Devuelve candidatas ordenadas de mejor a peor."""
    k = 1 if lado == "largo" else -1  # en cortos, todo al revés
    cands = []
    for s, v in datos.items():
        if len(v) < 200:
            continue
        m = medir(v)
        motivos = []
        vela_a_favor = (v[-1][4] - v[-1][1]) * k > 0
        if m["vol_ratio"] >= config.VOL_RARO and vela_a_favor:
            motivos.append(f"volumen x{m['vol_ratio']:.1f}")
        if m["cambio_1h"] * k >= config.MOV_FUERTE_1H:
            motivos.append(f"{m['cambio_1h']:+.1%} en 1 h")
        if m["cambio_4h"] * k >= config.MOV_FUERTE_4H:
            motivos.append(f"{m['cambio_4h']:+.1%} en 4 h")
        if not motivos or m["cambio_1h"] * k <= 0:  # el movimiento de la última hora debe ir a favor
            continue
        puntos = (min(m["vol_ratio"], 10) / config.VOL_RARO + m["cambio_1h"] * k / config.MOV_FUERTE_1H
                  + m["cambio_4h"] * k / config.MOV_FUERTE_4H)
        cands.append(dict(simbolo=s, lado=lado, motivo=", ".join(motivos), puntos=round(puntos, 2), **m))
    cands.sort(key=lambda x: x["puntos"], reverse=True)
    return cands[:config.MAX_CANDIDATAS]


def mensaje(cands, n_revisadas, lado="largo"):
    que = "subidas" if lado == "largo" else "caídas (para ir en corto)"
    if not cands:
        return f"Revisadas {n_revisadas} criptos buscando {que}: nada raro esta vuelta."
    lista = "; ".join(f"{c['simbolo'][:-4]} ({c['motivo']})" for c in cands)
    return f"Revisadas {n_revisadas} buscando {que}. Candidatas: {lista}."
