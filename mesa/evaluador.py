"""Mide qué aporta cada agente.

Cada candidata que llega a debate se guarda como "propuesta" (se compre o no). Después se mira
qué habría pasado si se hubiera comprado con el plan de CHARTS: ¿tocó antes el objetivo o el stop?
Así sabemos, por ejemplo, cuántas veces acertó el ESCÉPTICO al decir PASA."""
from . import config


def evaluar(prop, velas):
    """Devuelve dict(resultado, r, cerrada_ms) o None si aún no se sabe. Sirve para largos y cortos."""
    t0, e, s, o = prop["t_ms"], prop["entrada"], prop["stop"], prop["objetivo"]
    k = 1 if prop.get("lado", "largo") == "largo" else -1
    riesgo = k * (e - s)
    if riesgo <= 0:
        return dict(resultado="NULA", r=0.0, cerrada_ms=t0)
    fin = t0 + config.HORIZONTE_EVAL_H * 3_600_000
    for t, op, h, l, c, _ in velas:
        if t < t0:
            continue
        contra, a_favor = (l, h) if k == 1 else (h, l)
        if k * (contra - s) <= 0:  # si en la misma vela toca ambos, se supone lo peor
            peor = min(op, s) if k == 1 else max(op, s)
            return dict(resultado="PIERDE", r=round(k * (peor - e) / riesgo, 2), cerrada_ms=t + 900_000)
        if k * (a_favor - o) >= 0:
            return dict(resultado="GANA", r=round(k * (o - e) / riesgo, 2), cerrada_ms=t + 900_000)
        if t + 900_000 >= fin:
            r = k * (c - e) / riesgo
            return dict(resultado="GANA" if r > 0.25 else "PIERDE" if r < -0.25 else "NEUTRA",
                        r=round(r, 2), cerrada_ms=t + 900_000)
    return None


def coste_r(prop):
    """Costes de ida y vuelta (spot: comisión + deslizamiento, ambos lados) en múltiplos del riesgo."""
    e, st = float(prop["entrada"]), float(prop["stop"])
    riesgo = abs(e - st)
    return 0.0 if riesgo <= 0 else 2 * (config.COMISION + config.DESLIZAMIENTO) * e / riesgo


def r_neto(prop):
    """R después de costes (solo medición; el evaluador sigue guardando el R bruto)."""
    if prop.get("r") is None or prop.get("resultado") in (None, "NULA"):
        return None
    return round(float(prop["r"]) - coste_r(prop), 2)


def acierto(agente, prop):
    """¿Acertó el agente en esta propuesta ya cerrada? True/False/None (no opinó)."""
    gana = prop["resultado"] == "GANA"
    if prop["resultado"] not in ("GANA", "PIERDE"):
        return None
    if agente == "ESCÉPTICO":
        v = (prop.get("esceptico") or {}).get("veredicto")
        return None if not v else (v == "PASA") != gana
    if agente == "JEFE":
        d = (prop.get("jefe") or {}).get("decision")
        return None if not d else (d in ("COMPRAR", "VENDER")) == gana
    if agente in ("NEWS", "SENTIMIENTO"):
        clave = "news" if agente == "NEWS" else "sentimiento"
        p = (prop.get(clave) or {}).get("puntuacion", 0)
        if prop.get("lado", "largo") == "corto":
            p = -p  # en un corto, una nota negativa es "a favor"
        return None if p == 0 else (p > 0) == gana
    if agente == "CHARTS":  # ¿el plan por sí solo funcionó?
        return gana
    return None


def resumen(propuestas):
    cerradas = [p for p in propuestas if p.get("resultado") in ("GANA", "PIERDE")]
    out = {}
    for a in ("CHARTS", "NEWS", "SENTIMIENTO", "ESCÉPTICO", "JEFE"):
        votos = [acierto(a, p) for p in cerradas]
        votos = [v for v in votos if v is not None]
        out[a] = dict(opiniones=len(votos), aciertos=sum(votos),
                      pct=round(100 * sum(votos) / len(votos), 1) if votos else None)
    netos = [r_neto(p) for p in propuestas if r_neto(p) is not None]
    out["R"] = dict(n=len(netos),
                    bruto=round(sum(float(p["r"]) for p in propuestas if r_neto(p) is not None) / len(netos), 2) if netos else None,
                    neto=round(sum(netos) / len(netos), 2) if netos else None)
    return out
