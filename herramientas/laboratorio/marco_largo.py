"""Laboratorio: la mesa en modo reglas operando en un marco más largo (velas de 1 h o 4 h).
Uso (desde la raíz): python3 herramientas/laboratorio/marco_largo.py VARIANTE

Idea: con stops del ~1,2 % los costes (0,2–0,3 % ida y vuelta) se comen 0,16–0,25R por operación.
Con velas más grandes y stops del 3–5 %, los mismos costes pesan 3–4 veces menos.

Variantes (decididas el 09/11/2026 ANTES de ver resultados):
  m15        control: mismas piezas en velas de 15 min y stop mín. 1,2 % (debe parecerse a la variante
             "actual" de simular12.py; si no, este simulador no es fiable)
  h1         velas de 1 h, stop entre 3 % y 5 %, salida por tiempo a los 5 días
  h4         velas de 4 h, stop entre 3 % y 5 %, salida por tiempo a los 10 días
  h1_sin_be  como h1, sin mover el stop a break-even
  h4_sin_be  como h4, sin mover el stop a break-even

Lo que se reutiliza tal cual de la mesa: SCOUT (señales), CHARTS (plan), filtros de RIESGO (prefiltro,
filtro de BTC con las velas del mismo marco), ESCÉPTICO y JEFE en modo reglas, dimensionado de spot y
futuros. Todo lo que la mesa mide "en velas" (medias de 50/200, rango de 24 velas, nivel de 96 velas,
enfriamiento de 4 velas) pasa a medirse en velas del marco nuevo. Los stops y objetivos se vigilan con
las velas de 15 min (si en una vela se tocan los dos, se supone el stop). Sin IA (no se puede probar con
el pasado). Los resultados son en modo reglas: miden si las señales tienen ventaja neta de costes.
"""
import json, os, sys, time
os.environ["IA_PROVEEDOR"] = "ninguna"
for k in ("CALLMEBOT_TELEFONO", "CALLMEBOT_APIKEY", "SUPABASE_SECRET_KEY", "XAI_API_KEY"):
    os.environ.pop(k, None)
sys.path.insert(0, ".")
from mesa import config
from mesa.agentes import scout, charts, riesgo, esceptico, jefe

VARIANTES = {
    "m15":       dict(tf=15,  stop_min=0.012, stop_max=0.08, be=1.0, horas=48),
    "h1":        dict(tf=60,  stop_min=0.03,  stop_max=0.05, be=1.0, horas=120),
    "h4":        dict(tf=240, stop_min=0.03,  stop_max=0.05, be=1.0, horas=240),
    "h1_sin_be": dict(tf=60,  stop_min=0.03,  stop_max=0.05, be=None, horas=120),
    "h4_sin_be": dict(tf=240, stop_min=0.03,  stop_max=0.05, be=None, horas=240),
}
VAR = sys.argv[1]
P = VARIANTES[VAR]
config.STOP_MIN_PCT, config.RIESGO_MAX_PCT = P["stop_min"], P["stop_max"]
TF = P["tf"] * 60_000
M15 = 900_000
TMAX = P["horas"] * 3_600_000
INICIO = int(os.getenv("INICIO_MS", "1764633600000"))   # 02/12/2025 00:00 UTC, como el laboratorio de 12 meses
N = config.VELAS                                         # 300 velas del marco en cada reunión
LAB = "herramientas/laboratorio/datos"

# ---------- datos
meta = json.load(open(os.getenv("META", f"{LAB}/meta.json")))
d15 = {}
for s in meta["pool"]:
    try:
        v = json.load(open(f"{LAB}/velas/{s}.json"))
        if len(v) > 1000: d15[s] = v
    except FileNotFoundError:
        pass
i15 = {s: {v[0]: i for i, v in enumerate(vs)} for s, vs in d15.items()}


def agrupar(vs):
    """Velas de 15 min → velas del marco (solo grupos completos)."""
    if TF == M15:
        return [list(v) for v in vs]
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
btc = dtf["BTCUSDT"]


def universo_en(t):
    """Las 30 con más volumen en los 30 días anteriores (igual que simular12.py)."""
    vol = {}
    for s, vs in d15.items():
        j = i15[s].get(t - t % M15)
        if j is None or j < 2880: continue
        vol[s] = sum(x[5] for x in vs[j - 2880:j])
    return [s for s, _ in sorted(vol.items(), key=lambda x: -x[1])[:config.UNIVERSO_N]]


class SinIA:
    def disponible(self): return False


# ---------- carteras
spot = dict(saldo=config.SALDO_INICIAL, pos={}, ini_dia=config.SALDO_INICIAL, pausa=False)
fut = dict(saldo=config.SALDO_INICIAL, pos={}, ini_dia=config.SALDO_INICIAL, pausa=False)
ops, props, curva = [], [], []
enfr, dia = {}, None
ultimo = {}  # último precio conocido por símbolo


def costes_ida_vuelta(cartera):
    return 2 * ((config.COMISION if cartera == "spot" else config.COMISION_FUT) + config.DESLIZAMIENTO)


def valor_spot():
    return spot["saldo"] + sum(p["cantidad"] * ultimo.get(s, p["entrada"]) for s, p in spot["pos"].items())


def valor_fut():
    return fut["saldo"] + sum(p["margen"] + p["k"] * p["cantidad"] * (ultimo.get(s, p["entrada"]) - p["entrada"])
                              - p["financiacion"] for s, p in fut["pos"].items())


def cerrar(cartera, s, precio, t, motivo):
    c = spot if cartera == "spot" else fut
    p = c["pos"].pop(s)
    k = p["k"]
    if cartera == "spot":
        px = precio * (1 - config.DESLIZAMIENTO)
        neto = p["cantidad"] * px * (1 - config.COMISION)
        c["saldo"] += neto
        res = neto - p["coste"]
    else:
        px = precio * (1 - k * config.DESLIZAMIENTO)
        com = p["cantidad"] * px * config.COMISION_FUT
        neto = max(0.0, p["margen"] + k * p["cantidad"] * (px - p["entrada"]) - com - p["financiacion"])
        c["saldo"] += neto
        res = neto - p["margen"] - p["comision"]
    ops.append(dict(cartera=cartera, simbolo=s, lado="largo" if k == 1 else "corto", entrada_t=p["t"], salida_t=t,
                    resultado=round(res, 2), r=round(res / p["riesgo_usd"], 3), motivo=motivo))


def vigilar(t_hasta):
    """Recorre las velas de 15 min de cada posición hasta t_hasta (como EJECUCIÓN)."""
    for cartera, c in (("spot", spot), ("futuros", fut)):
        cb = costes_ida_vuelta(cartera)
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
                elif k * (favor - p["objetivo"]) >= 0: motivo, px = "objetivo", (max if k == 1 else min)(p["objetivo"], o)
                elif t + M15 - p["t"] >= TMAX: motivo, px = "tiempo", cl
                if cartera == "futuros" and (t + M15) % (8 * 3_600_000) == 0:
                    p["financiacion"] += k * p["cantidad"] * cl * config.FINANCIACION_DEFECTO
                if motivo:
                    cerrar(cartera, s, px, t + M15, motivo); break
                p["mejor"] = max(p["mejor"], favor) if k == 1 else min(p["mejor"], favor)
                if P["be"] is not None:
                    r1 = p["entrada"] + k * P["be"] * abs(p["entrada"] - p["stop_ini"])
                    if k * (p["mejor"] - r1) >= 0 and k * (p["entrada"] - p["stop"]) > 0:
                        p["stop"] = p["entrada"] * (1 + k * cb)
                j += 1


def evaluar(prop, lado):
    """Qué habría pasado con el plan de CHARTS (sin break-even), en R bruto y neto de costes."""
    k = 1 if lado == "largo" else -1
    e, st, ob, t0 = prop["entrada"], prop["stop"], prop["objetivo"], prop["t"]
    riesgo_u = k * (e - st)
    vs, j = d15[prop["simbolo"]], i15[prop["simbolo"]].get(t0)
    r = None
    while j is not None and j < len(vs):
        t, o, h, l, c, _ = vs[j]
        contra, favor = (l, h) if k == 1 else (h, l)
        if k * (contra - st) <= 0: r = k * ((min(o, st) if k == 1 else max(o, st)) - e) / riesgo_u; break
        if k * (favor - ob) >= 0: r = k * (ob - e) / riesgo_u; break
        if t + M15 - t0 >= TMAX: r = k * (c - e) / riesgo_u; break
        j += 1
    if r is None: return
    prop["r_bruto"] = round(r, 3)
    prop["r_neto_spot"] = round(r - costes_ida_vuelta("spot") * e / riesgo_u, 3)
    prop["r_neto_fut"] = round(r - costes_ida_vuelta("futuros") * e / riesgo_u, 3)


# ---------- bucle principal: una reunión al cierre de cada vela del marco
t0 = time.time()
k0 = next(i for i, v in enumerate(btc) if v[0] + TF >= INICIO and i >= N)
univ, t_univ = None, 0
btc_ini = None
for i in range(k0, len(btc)):
    T = btc[i][0] + TF                       # hora de la reunión = cierre de la vela
    vigilar(T)
    if univ is None or T - t_univ >= 7 * 86_400_000:
        univ, t_univ = universo_en(T), T
    for s in univ:
        j = itf[s].get(T - TF)
        if j is not None: ultimo[s] = dtf[s][j][4]
    ultimo["BTCUSDT"] = btc[i][4]
    btc_ini = btc_ini or btc[i][4]
    d = time.strftime("%Y-%m-%d", time.gmtime(T / 1000))
    vs_, vf_ = valor_spot(), valor_fut()
    if d != dia:
        dia = d
        spot.update(ini_dia=vs_, pausa=False); fut.update(ini_dia=vf_, pausa=False)
        curva.append(dict(t=d, valor=round(vs_, 2), futuros=round(vf_, 2),
                          btc=round(config.SALDO_INICIAL * btc[i][4] / btc_ini, 2)))
    # RIESGO: filtro de BTC con las velas del mismo marco
    ok, _ = riesgo.mercado(btc[i + 1 - N:i + 1])
    lado = riesgo.direccion(ok)
    puede_spot = lado == "largo" and not spot["pausa"] and len(spot["pos"]) < config.MAX_POSICIONES
    if vs_ < spot["ini_dia"] * (1 - config.PERDIDA_DIARIA_MAX): spot["pausa"] = True; puede_spot = False
    puede_fut = not fut["pausa"] and len(fut["pos"]) < config.MAX_POSICIONES
    if vf_ < fut["ini_dia"] * (1 - config.PERDIDA_DIARIA_MAX): fut["pausa"] = True; puede_fut = False
    # SCOUT
    ventana = {}
    for s in univ:
        j = itf[s].get(T - TF)
        if j is not None and j + 1 >= N: ventana[s] = dtf[s][j + 1 - N:j + 1]
    cands = scout.buscar(ventana, lado)
    debates = 0
    estado = dict(posiciones=spot["pos"], futuros=dict(posiciones=fut["pos"]), enfriamiento=enfr)
    for c in cands:
        if debates >= config.MAX_DEBATES_CICLO: break
        s = c["simbolo"]
        plan = charts.plan(ventana[s], lado)
        okp, _ = riesgo.prefiltro(estado, s, plan, T)
        if not okp: continue
        debates += 1
        neutro = dict(puntuacion=0, catalizador=False, euforia=False, resumen="", modo="reglas")
        esc = esceptico.analizar(SinIA(), c, plan, neutro, neutro, "")
        dec, _, _ = jefe._reglas(plan, neutro, neutro, esc)
        enfr[s] = T + (1 if dec == "ESPERAR" else 4) * TF
        prop = dict(t=T, simbolo=s, lado=lado, entrada=plan["entrada"], stop=plan["stop"], objetivo=plan["objetivo"],
                    riesgo_pct=plan["riesgo_pct"], decision=dec, esceptico=esc["veredicto"])
        evaluar(prop, lado)
        props.append(prop)
        if dec not in ("COMPRAR", "VENDER"): continue
        k = 1 if lado == "largo" else -1
        if puede_spot and s not in spot["pos"]:
            tam, _ = riesgo.dimensionar(plan, vs_, spot["saldo"])
            if tam:
                spot["saldo"] -= tam["coste"]
                spot["pos"][s] = dict(t=T, k=1, entrada=tam["precio"], cantidad=tam["cantidad"], coste=tam["coste"],
                                      stop=plan["stop"], stop_ini=plan["stop"], objetivo=plan["objetivo"],
                                      riesgo_usd=tam["riesgo_usd"], revisado=T, mejor=plan["entrada"])
                puede_spot = len(spot["pos"]) < config.MAX_POSICIONES
        if puede_fut and s not in fut["pos"]:
            margen_usado = sum(p["margen"] for p in fut["pos"].values())
            tam, _ = riesgo.dimensionar_futuros(plan, vf_, vf_ - margen_usado)
            if tam:
                fut["saldo"] -= tam["margen"] + tam["comision"]
                fut["pos"][s] = dict(t=T, k=k, entrada=tam["precio"], cantidad=tam["cantidad"], margen=tam["margen"],
                                     comision=tam["comision"], financiacion=0.0, stop=plan["stop"], stop_ini=plan["stop"],
                                     objetivo=plan["objetivo"], riesgo_usd=tam["riesgo_usd"], revisado=T,
                                     mejor=plan["entrada"])
                puede_fut = len(fut["pos"]) < config.MAX_POSICIONES
    if (i - k0) % (30 * 86_400_000 // TF) == 0:
        print(f"{VAR}: {d} spot {vs_:.0f} futuros {vf_:.0f} ({time.time() - t0:.0f} s)", flush=True)

curva.append(dict(t=dia, valor=round(valor_spot(), 2), futuros=round(valor_fut(), 2),
                  btc=round(config.SALDO_INICIAL * btc[-1][4] / btc_ini, 2)))
json.dump(dict(variante=VAR, parametros=P, curva=curva, operaciones=ops, propuestas=props),
          open(f"{LAB}/largo_{VAR}.json", "w"), ensure_ascii=False)
print(VAR, "hecho en", round(time.time() - t0), "s;", len(ops), "operaciones,", len(props), "propuestas")
