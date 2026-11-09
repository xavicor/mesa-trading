"""SCOUT (reglas): busca entradas tempranas a favor de tendencia (retrocesos y rupturas de rango)."""
from .. import config
from ..indicadores import atr, ema, mediana, rsi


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


def senales(v, lado="largo"):
    """Señales TEMPRANAS (decisión de diseño del 09/11/2026: la versión anterior avisaba cuando el
    movimiento ya había ocurrido y RIESGO lo descartaba por tarde). Devuelve una lista de motivos.

    1) Retroceso a favor de tendencia: la cripto está en tendencia, vuelve hasta su media de 50 velas
       (con el RSI enfriado) y la última vela gira de nuevo a favor.
    2) Ruptura de rango: 6 h de rango estrecho y tranquilo, y la última vela lo rompe con volumen,
       todavía cerca del borde (no estirada)."""
    k = 1 if lado == "largo" else -1
    o = [x[1] for x in v]; h = [x[2] for x in v]; l = [x[3] for x in v]; c = [x[4] for x in v]; vol = [x[5] for x in v]
    e20, e50, e200 = ema(c, 20), ema(c, 50), ema(c, 200)
    a, r = atr(v), rsi(c)
    if a[-1] <= 0:
        return []
    tendencia = k * (e50[-1] - e200[-1]) > 0 and k * (c[-1] - e200[-1]) > 0
    if not tendencia:
        return []
    motivos = []
    vela_a_favor = k * (c[-1] - o[-1]) > 0 and k * (c[-1] - c[-2]) > 0
    # 1) retroceso a la media y giro
    toco_media = any(k * ((l[i] if k == 1 else h[i]) - e50[i]) <= 0.25 * a[i] for i in range(-13, -1))
    rsi_enfriado = (min(r[-13:-1]) <= 45) if k == 1 else (max(r[-13:-1]) >= 55)
    recupera = k * (c[-1] - e20[-1]) > 0
    poco_estirado = k * (c[-1] - e50[-1]) <= 2 * a[-1]
    if toco_media and rsi_enfriado and vela_a_favor and recupera and poco_estirado:
        motivos.append("retroceso a su media y gira " + ("al alza" if k == 1 else "a la baja"))
    # 2) ruptura de un rango tranquilo, con volumen y aún cerca del borde
    alto, bajo = max(h[-25:-1]), min(l[-25:-1])
    estrecho = (alto - bajo) <= 5 * a[-2]
    tranquilo = a[-2] <= sum(a[-97:-1]) / 96
    borde = alto if k == 1 else bajo
    rompe = k * (c[-1] - borde) > 0 and k * (c[-1] - borde) <= a[-1]
    volumen = vol[-1] >= 2 * (mediana(vol[-97:-1]) or 1e-9)
    if estrecho and tranquilo and rompe and volumen:
        motivos.append("rompe un rango de 6 h con volumen")
    return motivos


def buscar(datos, lado="largo"):
    """datos: {simbolo: velas 15m}. lado: "largo" o "corto". Devuelve candidatas, mejores primero."""
    cands = []
    for s, v in datos.items():
        if len(v) < 250:
            continue
        motivos = senales(v, lado)
        if not motivos:
            continue
        m = medir(v)
        puntos = len(motivos) * 2 + min(m["vol_ratio"], 6) / 2
        cands.append(dict(simbolo=s, lado=lado, motivo=", ".join(motivos) + f" (volumen x{m['vol_ratio']:.1f})",
                          puntos=round(puntos, 2), **m))
    cands.sort(key=lambda x: x["puntos"], reverse=True)
    return cands[:config.MAX_CANDIDATAS]


def mensaje(cands, n_revisadas, lado="largo"):
    que = "subidas" if lado == "largo" else "caídas (para ir en corto)"
    if not cands:
        return f"Revisadas {n_revisadas} criptos buscando {que}: ningún retroceso ni ruptura a favor de tendencia en esta vela."
    lista = "; ".join(f"{c['simbolo'][:-4]} ({c['motivo']})" for c in cands)
    return f"Revisadas {n_revisadas} buscando {que}. Candidatas: {lista}."
