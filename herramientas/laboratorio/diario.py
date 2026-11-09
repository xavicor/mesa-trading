"""Laboratorio: estrategias lentas con velas DIARIAS (no usa las señales de SCOUT).
Uso (desde la raíz): python3 herramientas/laboratorio/diario.py   (corre todas y muestra la tabla)

Decidido el 09/11/2026 ANTES de ver resultados (motivo: las señales de SCOUT no tienen ventaja en 15 min, 1 h ni 4 h):
  ruptura20       largos en spot: cierre en máximo de 20 días y BTC > su EMA50 diaria. Salida: cierre bajo el mínimo
                  de 10 días o stop de 3 ATR que sube con el precio (se mira en el máximo/mínimo del día; si en el día
                  se toca el stop, se sale en el stop o en la apertura si abre por debajo). 1 % de riesgo, máx. 4,
                  máx. 25 % del capital por moneda. Si hay más señales que huecos, primero las que más suben en 20 días.
  ruptura20_fut   igual en futuros x5: largos con BTC alcista, cortos (mínimo de 20 días) con BTC bajista.
                  Comisión 0,05 % + deslizamiento 0,05 % por lado, financiación 0,01 % cada 8 h (largos pagan).
  rotacion        cada lunes (UTC), las 3 que más suben en 28 días, 1/3 del capital cada una. Si BTC < EMA50 diaria
                  se vende todo ese mismo día y no se vuelve a comprar hasta el siguiente lunes alcista.
  btc_filtro      control: BTC cuando BTC > EMA50 diaria; fuera (en dólares) cuando está por debajo.
  btc             referencia: comprar BTC el primer día y no tocar.
Universo: cada lunes, las 30 con más volumen de los 30 días anteriores (como el resto del laboratorio).
Prueba: 02/12/2025 → 10/07/2026. Examen: después.

CRITERIO DE ÉXITO (fijado antes): una variante aprueba solo si (1) gana dinero, neto de costes, en la prueba Y en el
examen; (2) su caída máxima en todo el periodo no pasa del 25 %; (3) hace al menos 30 operaciones en total;
(4) acaba el periodo completo con más dinero que btc_filtro.
"""
import json, os, sys, time
sys.path.insert(0, ".")
from mesa import config
from mesa.indicadores import ema, atr

LAB = "herramientas/laboratorio/datos"
DIA = 86_400_000
INICIO = int(os.getenv("INICIO_MS", "1764633600000"))   # 02/12/2025 (tramo virgen: ver criterio_tendencia.py)
FIN = int(os.getenv("FIN_MS", "0")) or 10 ** 15
CORTE = "2026-07-10"
CS = config.COMISION + config.DESLIZAMIENTO          # spot, por lado
CF = config.COMISION_FUT + config.DESLIZAMIENTO      # futuros, por lado
FIN_DIA = 3 * config.FINANCIACION_DEFECTO            # 3 pagos al día

meta = json.load(open(os.getenv("META", f"{LAB}/meta.json")))
D = {}
for s in meta["pool"]:
    try:
        v = json.load(open(f"{LAB}/velas/{s}.json"))
    except FileNotFoundError:
        continue
    out, g = [], None
    for t, o, h, l, c, vol in v:
        k = t - t % DIA
        if g is None or g[0] != k:
            if g and g[6] == 96: out.append(g[:6])
            g = [k, o, h, l, c, vol, 1]
        else:
            g[2] = max(g[2], h); g[3] = min(g[3], l); g[4] = c; g[5] += vol; g[6] += 1
    if g and g[6] == 96: out.append(g[:6])
    if len(out) > 60: D[s] = out
I = {s: {v[0]: i for i, v in enumerate(vs)} for s, vs in D.items()}
BTC = D["BTCUSDT"]
BTC_E50 = ema([v[4] for v in BTC], 50)
ATR = {s: atr(vs) for s, vs in D.items()}
dias = [v[0] for v in BTC if INICIO <= v[0] < FIN]


def fecha(t): return time.strftime("%Y-%m-%d", time.gmtime(t / 1000))


def vela(s, t):
    j = I[s].get(t)
    return (D[s][j], j) if j is not None else (None, None)


def btc_alcista(t):
    j = I["BTCUSDT"][t]
    return BTC[j][4] > BTC_E50[j]


def universo(t):
    vol = {}
    for s, vs in D.items():
        j = I[s].get(t)
        if j is None or j < 30: continue
        vol[s] = sum(x[5] for x in vs[j - 30:j])
    return [s for s, _ in sorted(vol.items(), key=lambda x: -x[1])[:config.UNIVERSO_N]]


def simular(var):
    cash, pos, ops, curva = 1000.0, {}, [], []
    fut = var == "ruptura20_fut"
    univ = None

    def precio(s, t):
        v, _ = vela(s, t)
        return v[4] if v else pos[s]["ultimo"]

    def valor(t):
        tot = cash
        for s, p in pos.items():
            px = precio(s, t)
            tot += (p["margen"] + p["k"] * p["q"] * (px - p["e"]) - p["fin"]) if fut else p["q"] * px
        return tot

    def cerrar(s, px, t, motivo):
        nonlocal cash
        p = pos.pop(s)
        if fut:
            px *= (1 - p["k"] * config.DESLIZAMIENTO)
            neto = p["margen"] + p["k"] * p["q"] * (px - p["e"]) - p["q"] * px * config.COMISION_FUT - p["fin"]
            cash += neto; res = neto - p["margen"] - p["com"]
        else:
            neto = p["q"] * px * (1 - CS); cash += neto; res = neto - p["coste"]
        ops.append(dict(s=s, k=p["k"], t0=p["t"], t=t, res=round(res, 2), motivo=motivo))

    def abrir(s, k, px, stop, t, peso=None):
        nonlocal cash
        eq = valor(t)
        if fut:
            pe = px * (1 + k * config.DESLIZAMIENTO)
            if abs(pe - stop) / pe > 0.15: return   # con x5 el stop debe quedar lejos de la liquidación (~19,5 %)
            q = min(eq * 0.01 / abs(pe - stop), eq * config.NOCIONAL_MAX_FUT / pe)
            margen = q * pe / config.APALANCAMIENTO; com = q * pe * config.COMISION_FUT
            libre = eq - sum(p["margen"] for p in pos.values())
            if margen + com > libre: f = libre / (margen + com) * 0.999; q *= f; margen *= f; com *= f
            if margen < 10: return
            cash -= margen + com
            pos[s] = dict(k=k, q=q, e=pe, margen=margen, com=com, fin=0.0, stop=stop, t=t, ultimo=px)
        else:
            pe = px * (1 + config.DESLIZAMIENTO)
            if peso is None:
                q = min(eq * 0.01 / (pe - stop), eq * config.PESO_MAX / pe)
            else:
                q = eq * peso / pe
            coste = q * pe * (1 + config.COMISION)
            if coste > cash: q *= cash / coste * 0.999; coste = q * pe * (1 + config.COMISION)
            if coste < 20: return
            cash -= coste
            pos[s] = dict(k=1, q=q, e=pe, coste=coste, stop=stop, t=t, ultimo=px)

    for n, t in enumerate(dias):
        # t = apertura del día que se acaba de cerrar; las decisiones se toman a su cierre
        lunes = time.gmtime(t / 1000).tm_wday == 0
        if univ is None or lunes:
            univ = universo(t)
        alc = btc_alcista(t)

        if var in ("ruptura20", "ruptura20_fut"):
            # 1) salidas con la vela del día
            for s in list(pos):
                p = pos[s]; v, j = vela(s, t)
                if v is None: continue
                p["ultimo"] = v[4]
                if fut: p["fin"] += p["k"] * p["q"] * v[4] * FIN_DIA
                if t <= p["t"]: continue
                k = p["k"]; o, h, l, c = v[1], v[2], v[3], v[4]
                if k * (o - p["stop"]) <= 0: cerrar(s, o, t, "stop (hueco)"); continue
                if k * ((l if k == 1 else h) - p["stop"]) <= 0: cerrar(s, p["stop"], t, "stop"); continue
                ant = D[s][j - 10:j]
                if k * (c - (min(x[3] for x in ant) if k == 1 else max(x[2] for x in ant))) < 0:
                    cerrar(s, c, t, "canal de 10 días"); continue
                nuevo = c - k * 3 * ATR[s][j]
                if k * (nuevo - p["stop"]) > 0: p["stop"] = nuevo
            # 2) entradas
            if fut: lado = 1 if alc else -1
            else: lado = 1 if alc else 0
            if lado and len(pos) < 4:
                senales = []
                for s in univ:
                    if s in pos: continue
                    v, j = vela(s, t)
                    if v is None or j < 25: continue
                    ant = D[s][j - 20:j]
                    if (lado == 1 and v[4] > max(x[2] for x in ant)) or (lado == -1 and v[4] < min(x[3] for x in ant)):
                        senales.append((lado * (v[4] / D[s][j - 20][4] - 1), s, v[4], ATR[s][j]))
                for _, s, c, a in sorted(senales, reverse=True)[:4 - len(pos)]:
                    abrir(s, lado, c, c - lado * 3 * a, t)

        elif var == "rotacion":
            for s in pos: pos[s]["ultimo"] = precio(s, t)
            if not alc:
                for s in list(pos): cerrar(s, precio(s, t), t, "BTC bajista")
            elif lunes:
                rank = []
                for s in univ:
                    v, j = vela(s, t)
                    if v is not None and j >= 28: rank.append((v[4] / D[s][j - 28][4] - 1, s))
                top = [s for _, s in sorted(rank, reverse=True)[:3]]
                for s in list(pos):
                    if s not in top: cerrar(s, precio(s, t), t, "sale del top 3")
                for s in top:
                    if s not in pos: abrir(s, 1, precio(s, t), 0, t, peso=1 / 3)

        elif var == "btc_filtro":
            c = precio("BTCUSDT", t) if "BTCUSDT" in pos else BTC[I["BTCUSDT"][t]][4]
            if alc and "BTCUSDT" not in pos: abrir("BTCUSDT", 1, c, 0, t, peso=0.999)
            elif not alc and "BTCUSDT" in pos: cerrar("BTCUSDT", c, t, "BTC bajo su media")

        elif var == "btc":
            if n == 0: abrir("BTCUSDT", 1, BTC[I["BTCUSDT"][t]][4], 0, t, peso=0.999)

        curva.append((fecha(t), valor(t)))
    return curva, ops


def caida(xs):
    m = c = 0
    for x in xs: m = max(m, x); c = max(c, 1 - x / m)
    return c


res = {}
for var in ("ruptura20", "ruptura20_fut", "rotacion", "btc_filtro", "btc"):
    res[var] = simular(var)
json.dump({k: dict(curva=v[0], operaciones=v[1]) for k, v in res.items()}, open(f"{LAB}/diario{'_virgen' if os.getenv('FIN_MS') else ''}.json", "w"))
ref = res["btc_filtro"][0][-1][1]
print(f"{'variante':14} {'prueba':>8} {'examen':>8} {'total':>8} {'caída':>6} {'ops':>4} {'gan%':>5}  aprueba")
for var, (cv, ops) in res.items():
    k = max(i for i, (d, _) in enumerate(cv) if d < CORTE)
    p = 100 * (cv[k][1] / 1000 - 1); e = 100 * (cv[-1][1] / cv[k][1] - 1); tot = 100 * (cv[-1][1] / 1000 - 1)
    dd = 100 * caida([x for _, x in cv])
    gan = 100 * sum(o["res"] > 0 for o in ops) / max(1, len(ops))
    ok = p > 0 and e > 0 and dd <= 25 and len(ops) >= 30 and cv[-1][1] > ref
    print(f"{var:14} {p:+7.1f}% {e:+7.1f}% {tot:+7.1f}% {dd:5.0f}% {len(ops):4} {gan:5.0f}  {'SÍ' if ok else 'no'}")
print(f"Periodo {res['btc'][0][0][0]} → {res['btc'][0][-1][0]}; corte {CORTE}. Netos de comisiones y deslizamiento.")
