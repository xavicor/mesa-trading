"""Laboratorio: seguir la tendencia en 4 h, con control aleatorio.
Uso (desde la raíz): python3 herramientas/laboratorio/tendencia.py VARIANTE [N_AZAR]
  INICIO_MS / FIN_MS (opcional): con FIN_MS se simula un único tramo ("virgen").

Ronda decidida el 09/11/2026 ANTES de ver resultados (ver CLAUDE.md, "Laboratorio tendencia"):
  h4_ref      la variante h4 de marco_largo.py (objetivo 2R, break-even a 1R, 10 días): comprueba que este
              simulador reproduce el anterior.
  h4_trail    mismas señales de la mesa en 4 h, sin objetivo: stop que sigue al precio a 3 ATR (ATR de 4 h
              al entrar), sin break-even, salida por tiempo a los 20 días.
  donchian    tendencia clásica: rompe el máximo (largo) o mínimo (corto) de los 20 días anteriores
              (120 velas de 4 h) a favor de BTC (cierre de BTC sobre/bajo su media simple de 50 días).
              Stop inicial a 3 ATR (mín. 3 %, se descarta si pasa del 15 %), después sigue al precio a 3 ATR.
              Salida por tiempo a los 20 días. Universo: 30 con más volumen.
  donchian10  como donchian, solo las 10 con más volumen.
Control aleatorio (N_AZAR tiradas): mismas monedas, mismo lado que marca BTC, mismos stops y salidas, misma
frecuencia de entradas que la variante real; la moneda y el momento, al azar.
"""
import json, os, sys, time, random, calendar
from collections import deque
os.environ["IA_PROVEEDOR"] = "ninguna"
for k in ("CALLMEBOT_TELEFONO", "CALLMEBOT_APIKEY", "SUPABASE_SECRET_KEY", "XAI_API_KEY"):
    os.environ.pop(k, None)
sys.path.insert(0, ".")
from mesa import config
from mesa.indicadores import atr as calc_atr
from mesa.agentes import scout, charts, riesgo, esceptico, jefe

VARIANTES = {
    "h4_ref":     dict(senal="mesa", top=30, stop_min=0.03, stop_max=0.05, salida="objetivo", be=1.0, horas=240),
    "h4_trail":   dict(senal="mesa", top=30, stop_min=0.03, stop_max=0.05, salida="trailing", be=None, horas=480),
    "donchian":   dict(senal="donchian", top=30, stop_min=0.03, stop_max=0.15, salida="trailing", be=None, horas=480),
    "donchian10": dict(senal="donchian", top=10, stop_min=0.03, stop_max=0.15, salida="trailing", be=None, horas=480),
}
VAR = sys.argv[1]
N_AZAR = int(sys.argv[2]) if len(sys.argv) > 2 else 0
P = VARIANTES[VAR]
config.STOP_MIN_PCT, config.RIESGO_MAX_PCT = P["stop_min"], P["stop_max"]
TF, M15, DIA = 240 * 60_000, 900_000, 86_400_000
TMAX = P["horas"] * 3_600_000
TRAIL_ATR, DON, SMA_BTC = 3.0, 120, 300
N = config.VELAS
LAB = "herramientas/laboratorio/datos"


def ms(fecha):
    return calendar.timegm(time.strptime(fecha, "%Y-%m-%d")) * 1000


def fecha(t):
    return time.strftime("%Y-%m-%d", time.gmtime(t / 1000))


INICIO = int(os.getenv("INICIO_MS", "1764633600000"))   # 02/12/2025, como los laboratorios anteriores
FIN = int(os.getenv("FIN_MS", "0")) or 10 ** 15
CORTE = ms("2026-07-10")
TRAMOS = [("virgen", INICIO, FIN)] if os.getenv("FIN_MS") else [("prueba", INICIO, CORTE), ("examen", CORTE, FIN)]

# ---------- datos (solo la ventana necesaria, para no llenar la memoria)
meta = json.load(open(f"{LAB}/meta.json"))
desde = INICIO - 70 * DIA
d15 = {}
for s in meta["pool"]:
    try:
        v = [x for x in json.load(open(f"{LAB}/velas/{s}.json")) if desde <= x[0] < FIN]
    except FileNotFoundError:
        continue
    if len(v) > 1000:
        d15[s] = v
i15 = {s: {v[0]: i for i, v in enumerate(vs)} for s, vs in d15.items()}


def agrupar(vs):
    out, g = [], None
    for t, o, h, l, c, vol in vs:
        k = t - t % TF
        if g is None or g[0] != k:
            if g is not None and g[6] == TF // M15: out.append(g[:6])
            g = [k, o, h, l, c, vol, 1]
        else:
            g[2] = max(g[2], h); g[3] = min(g[3], l); g[4] = c; g[5] += vol; g[6] += 1
    if g is not None and g[6] == TF // M15: out.append(g[:6])
    return out


dtf = {s: agrupar(vs) for s, vs in d15.items()}
itf = {s: {v[0]: i for i, v in enumerate(vs)} for s, vs in dtf.items()}
atr4 = {s: calc_atr(vs) for s, vs in dtf.items()}
btc = dtf["BTCUSDT"]


def extremos(vs):
    """Máximo y mínimo de las DON velas ANTERIORES a cada índice (None si no hay bastantes)."""
    mx, mn, qa, qb = [None] * len(vs), [None] * len(vs), deque(), deque()
    for i, v in enumerate(vs):
        if i >= DON:
            mx[i], mn[i] = vs[qa[0]][2], vs[qb[0]][3]
        for q, idx, mejor in ((qa, 2, lambda a, b: a >= b), (qb, 3, lambda a, b: a <= b)):
            while q and mejor(v[idx], vs[q[-1]][idx]): q.pop()
            q.append(i)
            while q[0] <= i - DON: q.popleft()
    return mx, mn


don = {s: extremos(vs) for s, vs in dtf.items()} if P["senal"] == "donchian" else {}
_univ = {}


def universo_en(t):
    """Las 30 con más volumen en los 30 días anteriores (igual que los laboratorios anteriores)."""
    if t not in _univ:
        vol = {}
        for s, vs in d15.items():
            j = i15[s].get(t - t % M15)
            if j is None or j < 2880: continue
            vol[s] = sum(x[5] for x in vs[j - 2880:j])
        _univ[t] = [s for s, _ in sorted(vol.items(), key=lambda x: -x[1])[:config.UNIVERSO_N]]
    return _univ[t]


def lado_btc(i):
    if P["senal"] == "donchian":
        c = [v[4] for v in btc[i + 1 - SMA_BTC:i + 1]]
        return "largo" if c[-1] > sum(c) / len(c) else "corto"
    ok, _ = riesgo.mercado(btc[i + 1 - N:i + 1])
    return riesgo.direccion(ok)


class SinIA:
    def disponible(self): return False


def plan_donchian(s, j, lado):
    c, a = dtf[s][j][4], atr4[s][j]
    k = 1 if lado == "largo" else -1
    dist = max(TRAIL_ATR * a, c * P["stop_min"])
    if dist / c > P["stop_max"]: return None
    return dict(valido=True, lado=lado, entrada=c, stop=c - k * dist, objetivo=None, riesgo_pct=dist / c)


def simular(rng=None, prob=0.0):
    """Una pasada completa. Sin rng: señales reales. Con rng: entradas al azar con probabilidad prob."""
    spot = dict(saldo=config.SALDO_INICIAL, pos={}, ini_dia=config.SALDO_INICIAL, pausa=False)
    fut = dict(saldo=config.SALDO_INICIAL, pos={}, ini_dia=config.SALDO_INICIAL, pausa=False)
    ops, curva, enfr, ultimo = [], [], {}, {}
    st = dict(reuniones_libres=0, entradas=0)
    dia, btc_ini = None, None

    def coste_iv(cartera):
        return 2 * ((config.COMISION if cartera == "spot" else config.COMISION_FUT) + config.DESLIZAMIENTO)

    def valor_spot():
        return spot["saldo"] + sum(p["cantidad"] * ultimo.get(s, p["entrada"]) for s, p in spot["pos"].items())

    def valor_fut():
        return fut["saldo"] + sum(p["margen"] + p["k"] * p["cantidad"] * (ultimo.get(s, p["entrada"]) - p["entrada"])
                                  - p["financiacion"] for s, p in fut["pos"].items())

    def cerrar(cartera, s, precio, t, motivo):
        c = spot if cartera == "spot" else fut
        p = c["pos"].pop(s); k = p["k"]
        if cartera == "spot":
            neto = p["cantidad"] * precio * (1 - config.DESLIZAMIENTO) * (1 - config.COMISION)
            c["saldo"] += neto; res = neto - p["coste"]
        else:
            px = precio * (1 - k * config.DESLIZAMIENTO)
            com = p["cantidad"] * px * config.COMISION_FUT
            neto = max(0.0, p["margen"] + k * p["cantidad"] * (px - p["entrada"]) - com - p["financiacion"])
            c["saldo"] += neto; res = neto - p["margen"] - p["comision"]
        ops.append(dict(cartera=cartera, simbolo=s, lado="largo" if k == 1 else "corto", entrada_t=p["t"],
                        salida_t=t, resultado=round(res, 2), r=round(res / p["riesgo_usd"], 3), motivo=motivo))

    def vigilar(t_hasta):
        for cartera, c in (("spot", spot), ("futuros", fut)):
            cb = coste_iv(cartera)
            for s in list(c["pos"]):
                p = c["pos"][s]; k = p["k"]
                vs, j = d15[s], i15[s].get(p["revisado"])
                if j is None: continue
                while j < len(vs) and vs[j][0] + M15 <= t_hasta:
                    t, o, h, l, cl, _ = vs[j]
                    p["revisado"] = t + M15; ultimo[s] = cl
                    contra, favor = (l, h) if k == 1 else (h, l)
                    motivo = None
                    if k * (o - p["stop"]) <= 0: motivo, px = "stop (hueco)", o
                    elif k * (contra - p["stop"]) <= 0: motivo, px = "stop", p["stop"]
                    elif p["objetivo"] is not None and k * (favor - p["objetivo"]) >= 0:
                        motivo, px = "objetivo", (max if k == 1 else min)(p["objetivo"], o)
                    elif t + M15 - p["t"] >= TMAX: motivo, px = "tiempo", cl
                    if cartera == "futuros" and (t + M15) % (8 * 3_600_000) == 0:
                        p["financiacion"] += k * p["cantidad"] * cl * config.FINANCIACION_DEFECTO
                    if motivo:
                        cerrar(cartera, s, px, t + M15, motivo); break
                    p["mejor"] = max(p["mejor"], favor) if k == 1 else min(p["mejor"], favor)
                    if P["salida"] == "trailing":
                        nuevo = p["mejor"] - k * p["dist"]
                        if k * (nuevo - p["stop"]) > 0: p["stop"] = nuevo
                    elif P["be"] is not None:
                        r1 = p["entrada"] + k * P["be"] * abs(p["entrada"] - p["stop_ini"])
                        if k * (p["mejor"] - r1) >= 0 and k * (p["entrada"] - p["stop"]) > 0:
                            p["stop"] = p["entrada"] * (1 + k * cb)
                    j += 1

    def candidatas(T, univ, lado, estado):
        """Señales reales de la variante: lista de (símbolo, plan)."""
        out = []
        if P["senal"] == "donchian":
            for s in univ:
                j = itf[s].get(T - TF)
                if j is None or don[s][0][j] is None or don[s][0][j - 1] is None: continue
                c, c0 = dtf[s][j][4], dtf[s][j - 1][4]
                mx, mn = don[s][0], don[s][1]
                rompe = (c > mx[j] and c0 <= mx[j - 1]) if lado == "largo" else (c < mn[j] and c0 >= mn[j - 1])
                if rompe:
                    pl = plan_donchian(s, j, lado)
                    if pl: out.append((s, pl))
            return out
        ventana = {}
        for s in univ:
            j = itf[s].get(T - TF)
            if j is not None and j + 1 >= N: ventana[s] = dtf[s][j + 1 - N:j + 1]
        debates = 0
        for c in scout.buscar(ventana, lado):
            if debates >= config.MAX_DEBATES_CICLO: break
            s = c["simbolo"]
            pl = charts.plan(ventana[s], lado)
            okp, _ = riesgo.prefiltro(estado, s, pl, T)
            if not okp: continue
            debates += 1
            neutro = dict(puntuacion=0, catalizador=False, euforia=False, resumen="", modo="reglas")
            esc = esceptico.analizar(SinIA(), c, pl, neutro, neutro, "")
            dec, _, _ = jefe._reglas(pl, neutro, neutro, esc)
            enfr[s] = T + (1 if dec == "ESPERAR" else 4) * TF
            if dec in ("COMPRAR", "VENDER"): out.append((s, pl))
        return out

    def al_azar(T, univ, lado):
        if rng.random() >= prob: return []
        libres = [s for s in univ if s not in fut["pos"] and s not in spot["pos"]]
        if not libres: return []
        s = rng.choice(libres); j = itf[s].get(T - TF)
        if j is None or j + 1 < N: return []
        pl = plan_donchian(s, j, lado) if P["senal"] == "donchian" else charts.plan(dtf[s][j + 1 - N:j + 1], lado)
        return [(s, pl)] if pl and pl.get("valido") else []

    k0 = next(i for i, v in enumerate(btc) if v[0] + TF >= INICIO and i >= max(N, SMA_BTC))
    univ, t_univ = None, 0
    for i in range(k0, len(btc)):
        T = btc[i][0] + TF
        if T > FIN: break
        vigilar(T)
        if univ is None or T - t_univ >= 7 * DIA:
            univ, t_univ = universo_en(T)[:P["top"]], T
        for s in univ:
            j = itf[s].get(T - TF)
            if j is not None: ultimo[s] = dtf[s][j][4]
        ultimo["BTCUSDT"] = btc[i][4]
        btc_ini = btc_ini or btc[i][4]
        d = fecha(T)
        vs_, vf_ = valor_spot(), valor_fut()
        if d != dia:
            dia = d
            spot.update(ini_dia=vs_, pausa=False); fut.update(ini_dia=vf_, pausa=False)
            curva.append(dict(t=d, valor=round(vs_, 2), futuros=round(vf_, 2),
                              btc=round(config.SALDO_INICIAL * btc[i][4] / btc_ini, 2)))
        lado = lado_btc(i)
        puede_spot = lado == "largo" and not spot["pausa"] and len(spot["pos"]) < config.MAX_POSICIONES
        if vs_ < spot["ini_dia"] * (1 - config.PERDIDA_DIARIA_MAX): spot["pausa"] = True; puede_spot = False
        puede_fut = not fut["pausa"] and len(fut["pos"]) < config.MAX_POSICIONES
        if vf_ < fut["ini_dia"] * (1 - config.PERDIDA_DIARIA_MAX): fut["pausa"] = True; puede_fut = False
        if puede_fut: st["reuniones_libres"] += 1
        estado = dict(posiciones=spot["pos"], futuros=dict(posiciones=fut["pos"]), enfriamiento=enfr)
        if rng:   # misma frecuencia que la real: se mide sobre las reuniones con hueco en futuros
            cands = al_azar(T, univ, lado) if puede_fut else []
        else:
            cands = candidatas(T, univ, lado, estado)
        entro = False
        for s, pl in cands:
            pl = dict(pl, lado=lado)
            k = 1 if lado == "largo" else -1
            j = itf[s].get(T - TF)
            dist = TRAIL_ATR * atr4[s][j]
            base = dict(t=T, k=k, stop=pl["stop"], stop_ini=pl["stop"], revisado=T, mejor=pl["entrada"], dist=dist,
                        objetivo=pl["objetivo"] if P["salida"] == "objetivo" else None)
            if puede_spot and s not in spot["pos"]:
                tam, _ = riesgo.dimensionar(pl, vs_, spot["saldo"])
                if tam:
                    spot["saldo"] -= tam["coste"]
                    spot["pos"][s] = dict(base, k=1, entrada=tam["precio"], cantidad=tam["cantidad"],
                                          coste=tam["coste"], riesgo_usd=tam["riesgo_usd"])
                    puede_spot = len(spot["pos"]) < config.MAX_POSICIONES
            if puede_fut and s not in fut["pos"]:
                usado = sum(p["margen"] for p in fut["pos"].values())
                tam, _ = riesgo.dimensionar_futuros(pl, vf_, vf_ - usado)
                if tam:
                    fut["saldo"] -= tam["margen"] + tam["comision"]
                    fut["pos"][s] = dict(base, entrada=tam["precio"], cantidad=tam["cantidad"], margen=tam["margen"],
                                         comision=tam["comision"], financiacion=0.0, riesgo_usd=tam["riesgo_usd"])
                    puede_fut = len(fut["pos"]) < config.MAX_POSICIONES
                    entro = True
        if entro: st["entradas"] += 1
    curva.append(dict(t=dia, valor=round(valor_spot(), 2), futuros=round(valor_fut(), 2),
                      btc=round(config.SALDO_INICIAL * ultimo["BTCUSDT"] / btc_ini, 2)))
    return dict(curva=curva, operaciones=ops, **st)


def por_tramo(R):
    """Resultado de cada tramo: % spot, % futuros, % BTC, caídas, operaciones y R neto por cartera."""
    out = {}
    for nom, a, b in TRAMOS:
        a_, b_ = fecha(a), fecha(min(b, 10 ** 13))
        cv = [x for x in R["curva"] if x["t"] < a_][-1:] + [x for x in R["curva"] if a_ <= x["t"] < b_]
        if len(cv) < 2: continue
        t = dict(btc=100 * (cv[-1]["btc"] / cv[0]["btc"] - 1))
        for cart, clave in (("spot", "valor"), ("futuros", "futuros")):
            xs, m, caida = [x[clave] for x in cv], 0, 0
            for x in xs: m = max(m, x); caida = max(caida, 1 - x / m)
            o = [x for x in R["operaciones"] if x["cartera"] == cart and a <= x["salida_t"] < b]
            t[cart] = dict(pct=100 * (xs[-1] / xs[0] - 1), caida=100 * caida, ops=len(o),
                           r=sum(x["r"] for x in o) / len(o) if o else 0.0,
                           gan=100 * sum(x["resultado"] > 0 for x in o) / len(o) if o else 0.0)
        out[nom] = t
    return out


if __name__ == "__main__":
    t0 = time.time()
    R = simular()
    prob = R["entradas"] / max(1, R["reuniones_libres"])
    sufijo = "_virgen" if os.getenv("FIN_MS") else ""
    print(f"{VAR}{sufijo}: real en {time.time() - t0:.0f} s; {len(R['operaciones'])} operaciones; "
          f"entra en el {100 * prob:.1f} % de las reuniones con hueco", flush=True)
    azar = []
    for semilla in range(N_AZAR):
        azar.append(por_tramo(simular(random.Random(semilla), prob)))
        if semilla % 20 == 19: print(f"  azar {semilla + 1}/{N_AZAR} ({time.time() - t0:.0f} s)", flush=True)
    json.dump(dict(variante=VAR, parametros=P, tramos=por_tramo(R), azar=azar, prob=prob, **R),
              open(f"{LAB}/tend_{VAR}{sufijo}.json", "w"), ensure_ascii=False)
    print(VAR, "hecho en", round(time.time() - t0), "s")
