"""Cartera aparte «donchian10» hacia delante (simulación, SIN IA, sin tocar la mesa).

Copia fiel de la variante donchian10 de herramientas/laboratorio/tendencia.py (la que pasó el tramo virgen en
futuros el 10/11/2026). NO ajustar nada mirando sus resultados: lo que vale es lo que haga hacia delante.

Reglas:
- Universo: las 10 criptos con más volumen de los 30 días anteriores (de las 30 de la mesa); se renueva cada 7 días.
- Velas de 4 h. Al cerrar cada vela: largo si el cierre rompe el máximo de las 120 velas anteriores (20 días)
  y la vela anterior no lo rompía; corto, lo mismo con el mínimo. Solo a favor de BTC: cierre de BTC (4 h) sobre
  su media simple de 300 velas (50 días) = largos; por debajo = cortos.
- Entrada al cierre de la vela. Stop inicial a 3 ATR de 4 h (mín. 3 %; si pasaría del 15 %, no se entra).
  Después el stop sigue al precio a 3 ATR (el ATR del momento de entrar). Sin objetivo. Salida a los 20 días.
- Stops vigilados con velas de 15 min (en cada ciclo de la mesa).
- Dos carteras de 1.000 USDT: spot (solo largos) y futuros x5 (largos y cortos). Riesgo 1 % hasta el stop,
  máx. 4 posiciones, pausa del día si se pierde un 3 % (mismas funciones de dimensionado que la mesa).
- Costes: los de la mesa. Financiación de futuros: la real de Binance cada 8 h (0,01 % si no se puede leer;
  el laboratorio usó siempre 0,01 %).
Todo se guarda dentro del estado de Supabase (estado.datos.donchian10): no hace falta tocar el esquema.
"""
from . import config, mercado
from .agentes import riesgo
from .indicadores import atr as calc_atr

TF, M15, H1, H8, DIA = 4 * 3_600_000, 900_000, 3_600_000, 8 * 3_600_000, 86_400_000
TOP, DON, SMA_BTC, TRAIL_ATR = 10, 120, 300, 3.0
STOP_MIN, STOP_MAX = 0.03, 0.15
TMAX = 20 * DIA
CARTERAS = ("spot", "futuros")


def nuevo(t, btc_px):
    def cart():
        return dict(saldo=config.SALDO_INICIAL, pos={}, ini_dia=config.SALDO_INICIAL, pausa=False)
    tv = t - t % M15                      # cierre de la última vela de 15 min
    # la última vela de 4 h cerrada se da por vista, salvo que acabe de cerrar justo ahora (se decide ya)
    ultima = (tv - tv % TF) - TF - (TF if tv % TF == 0 else 0)
    return dict(inicio_ms=t, btc_inicio=btc_px, univ=[], univ_ms=0, ultima_4h_ms=ultima,
                dia=None, spot=cart(), futuros=cart(), ops=[], curva=[], ultimo={}, decisiones=[])


# ---------------- cálculo puro (sin red) ----------------

def lado_btc(btc4):
    """btc4 = velas de 4 h de BTC hasta la vela que se decide (incluida)."""
    c = [v[4] for v in btc4[-SMA_BTC:]]
    if len(c) < SMA_BTC:
        return None
    return "largo" if c[-1] > sum(c) / len(c) else "corto"


def senal(v4, lado):
    """v4 = velas de 4 h de la moneda hasta la vela que se decide (incluida). Devuelve el plan o None."""
    j = len(v4) - 1
    if j - 1 < DON:
        return None
    mx = max(v[2] for v in v4[j - DON:j]); mx0 = max(v[2] for v in v4[j - 1 - DON:j - 1])
    mn = min(v[3] for v in v4[j - DON:j]); mn0 = min(v[3] for v in v4[j - 1 - DON:j - 1])
    c, c0 = v4[j][4], v4[j - 1][4]
    rompe = (c > mx and c0 <= mx0) if lado == "largo" else (c < mn and c0 >= mn0)
    if not rompe:
        return None
    a = calc_atr(v4)[j]
    k = 1 if lado == "largo" else -1
    dist = max(TRAIL_ATR * a, c * STOP_MIN)
    if dist / c > STOP_MAX:
        return None
    return dict(valido=True, lado=lado, entrada=c, stop=c - k * dist, objetivo=None, riesgo_pct=dist / c,
                dist_trail=TRAIL_ATR * a, maximo=mx, minimo=mn)


def valor(est, cartera):
    c, u = est[cartera], est["ultimo"]
    if cartera == "spot":
        return c["saldo"] + sum(p["cantidad"] * u.get(s, p["entrada"]) for s, p in c["pos"].items())
    return c["saldo"] + sum(p["margen"] + p["k"] * p["cantidad"] * (u.get(s, p["entrada"]) - p["entrada"])
                            - p["financiacion"] for s, p in c["pos"].items())


def _cerrar(est, cartera, s, precio, t, motivo):
    c = est[cartera]
    p = c["pos"].pop(s); k = p["k"]
    if cartera == "spot":
        px = precio * (1 - config.DESLIZAMIENTO)
        neto = p["cantidad"] * px * (1 - config.COMISION)
        c["saldo"] += neto; res = neto - p["coste"]
    else:
        px = precio * (1 - k * config.DESLIZAMIENTO)
        com = p["cantidad"] * px * config.COMISION_FUT
        neto = max(0.0, p["margen"] + k * p["cantidad"] * (px - p["entrada"]) - com - p["financiacion"])
        c["saldo"] += neto; res = neto - p["margen"] - p["comision"]
    op = dict(cartera=cartera, simbolo=s, lado="largo" if k == 1 else "corto", entrada_t=p["t"], salida_t=t,
              entrada=p["entrada"], salida=round(px, 8), resultado=round(res, 2), r=round(res / p["riesgo_usd"], 3),
              motivo=motivo, financiacion=round(p.get("financiacion", 0.0), 4))
    est["ops"].append(op)
    return op


def vigilar(est, velas15, t_hasta, tasas=None):
    """Recorre vela a vela (15 min) las posiciones abiertas hasta t_hasta. Igual que el laboratorio.
    velas15: {símbolo: velas de 15 min}. Devuelve las operaciones cerradas."""
    cerradas = []
    for cartera in CARTERAS:
        for s in list(est[cartera]["pos"]):
            p = est[cartera]["pos"][s]; k = p["k"]
            for t, o, h, l, cl, _ in velas15.get(s, []):
                if t < p["revisado"]:
                    continue
                if t + M15 > t_hasta:
                    break
                p["revisado"] = t + M15; est["ultimo"][s] = cl
                contra, favor = (l, h) if k == 1 else (h, l)
                motivo = None
                if k * (o - p["stop"]) <= 0: motivo, px = "stop (hueco)", o
                elif k * (contra - p["stop"]) <= 0: motivo, px = "stop", p["stop"]
                elif t + M15 - p["t"] >= TMAX: motivo, px = "tiempo (20 días)", cl
                if cartera == "futuros" and (t + M15) % H8 == 0:
                    tasa = (tasas or {}).get(s)
                    p["financiacion"] += k * p["cantidad"] * cl * (config.FINANCIACION_DEFECTO if tasa is None else tasa)
                if motivo:
                    cerradas.append(_cerrar(est, cartera, s, px, t + M15, motivo)); break
                p["mejor"] = max(p["mejor"], favor) if k == 1 else min(p["mejor"], favor)
                nuevo_stop = p["mejor"] - k * p["dist"]
                if k * (nuevo_stop - p["stop"]) > 0:
                    p["stop"] = nuevo_stop
    return cerradas


def decidir(est, T, v4, btc4):
    """Decisión al cierre de la vela de 4 h que termina en T.
    v4: {símbolo: velas de 4 h hasta esa vela incluida}; btc4: igual para BTC. Devuelve las entradas."""
    from datetime import datetime, timezone
    est["ultimo"]["BTCUSDT"] = btc4[-1][4]
    for s in est["univ"]:
        if s in v4 and v4[s]:
            est["ultimo"][s] = v4[s][-1][4]
    d = datetime.fromtimestamp(T / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
    vs, vf = valor(est, "spot"), valor(est, "futuros")
    if d != est.get("dia"):
        est["dia"] = d
        est["spot"].update(ini_dia=vs, pausa=False); est["futuros"].update(ini_dia=vf, pausa=False)
    lado = lado_btc(btc4)
    sp, fu = est["spot"], est["futuros"]
    puede_spot = lado == "largo" and not sp["pausa"] and len(sp["pos"]) < config.MAX_POSICIONES
    if vs < sp["ini_dia"] * (1 - config.PERDIDA_DIARIA_MAX): sp["pausa"] = True; puede_spot = False
    puede_fut = lado is not None and not fu["pausa"] and len(fu["pos"]) < config.MAX_POSICIONES
    if vf < fu["ini_dia"] * (1 - config.PERDIDA_DIARIA_MAX): fu["pausa"] = True; puede_fut = False
    entradas, senales = [], []
    for s in est["univ"] if lado else []:
        vv = v4.get(s)
        if not vv or vv[-1][0] != T - TF:
            continue
        pl = senal(vv, lado)
        if not pl:
            continue
        senales.append(s)
        k = 1 if lado == "largo" else -1
        base = dict(t=T, k=k, stop=pl["stop"], stop_ini=pl["stop"], revisado=T, mejor=pl["entrada"], dist=pl["dist_trail"])
        if puede_spot and s not in sp["pos"]:
            tam, _ = riesgo.dimensionar(pl, vs, sp["saldo"])
            if tam:
                sp["saldo"] -= tam["coste"]
                sp["pos"][s] = dict(base, k=1, entrada=tam["precio"], cantidad=tam["cantidad"], coste=tam["coste"],
                                    riesgo_usd=tam["riesgo_usd"])
                puede_spot = len(sp["pos"]) < config.MAX_POSICIONES
                entradas.append(dict(cartera="spot", simbolo=s, lado="largo", entrada=tam["precio"], stop=pl["stop"]))
        if puede_fut and s not in fu["pos"]:
            usado = sum(p["margen"] for p in fu["pos"].values())
            tam, _ = riesgo.dimensionar_futuros(pl, vf, vf - usado)
            if tam:
                fu["saldo"] -= tam["margen"] + tam["comision"]
                fu["pos"][s] = dict(base, entrada=tam["precio"], cantidad=tam["cantidad"], margen=tam["margen"],
                                    comision=tam["comision"], financiacion=0.0, riesgo_usd=tam["riesgo_usd"])
                puede_fut = len(fu["pos"]) < config.MAX_POSICIONES
                entradas.append(dict(cartera="futuros", simbolo=s, lado=lado, entrada=tam["precio"], stop=pl["stop"]))
    est["lado"] = lado
    est["decisiones"] = (est.get("decisiones", []) + [dict(t=T, lado=lado, senales=senales,
                                                           entradas=[f"{e['simbolo'][:-4]} {e['cartera']}" for e in entradas])])[-30:]
    return entradas


def apuntar_curva(est, t, btc_px):
    """Un punto por hora: [t_ms, spot, futuros, btc] (BTC = 1.000 USDT comprados al empezar)."""
    est["ultimo"]["BTCUSDT"] = btc_px
    vs, vf = round(valor(est, "spot"), 2), round(valor(est, "futuros"), 2)
    vb = round(config.SALDO_INICIAL * btc_px / est["btc_inicio"], 2)
    est.update(valor_spot=vs, valor_futuros=vf, btc_valor=vb)
    if not est["curva"] or t - est["curva"][-1][0] >= H1:
        est["curva"].append([t, vs, vf, vb])
    else:
        est["curva"][-1] = [est["curva"][-1][0], vs, vf, vb]


# ---------------- ciclo (con red) ----------------

def _vol_30d(s):
    d = mercado.velas(s, "1d", 31)
    return sum(v[5] for v in d[-30:])


def renovar_universo(est, T, univ30, vol_30d=_vol_30d):
    vols = {}
    for s in univ30:
        try:
            vols[s] = vol_30d(s)
        except Exception as e:
            print(f"donchian10: sin volumen de {s}: {e}")
    est["univ"] = [s for s, _ in sorted(vols.items(), key=lambda x: -x[1])[:TOP]]
    est["univ_ms"] = T


def ciclo(estado, datos, t, univ30, velas4=None, velas15=None, tasas=None, vol_30d=_vol_30d):
    """Se llama al final de cada ciclo de la mesa. Nunca debe pararla (el que llama lo protege con try).
    datos: velas de 15 min que ya ha descargado la mesa (se reutilizan). velas4(s, limite) / velas15(s, desde)
    se pueden sustituir en las pruebas."""
    velas4 = velas4 or (lambda s, n: mercado.velas(s, "4h", n))
    velas15 = velas15 or (lambda s, desde: mercado.velas_desde(s, desde))
    btc_px = datos["BTCUSDT"][-1][4]
    est = estado.get("donchian10")
    if est is None:
        est = estado["donchian10"] = nuevo(t, btc_px)
    if not est["univ"]:   # cuenta los 7 días desde el último cierre de 4 h, como el laboratorio
        renovar_universo(est, t - t % TF, univ30, vol_30d)

    def d15():
        out = {}
        for c in CARTERAS:
            for s, p in est[c]["pos"].items():
                if s in out:
                    continue
                v = datos.get(s)
                if not v or v[0][0] > p["revisado"]:
                    v = velas15(s, p["revisado"])
                out[s] = v
        return out

    if tasas is None:
        tasas = {s: mercado.financiacion(s) for s in est["futuros"]["pos"]}
    cerradas, entradas = [], []
    ultima_cerrada = (t - t % TF) - TF          # apertura de la última vela de 4 h ya cerrada
    pendientes = [x for x in range(est["ultima_4h_ms"] + TF, ultima_cerrada + 1, TF)][-6:]
    if pendientes:
        btc4 = velas4("BTCUSDT", SMA_BTC + 100)
        for apertura in pendientes:
            T = apertura + TF
            cerradas += vigilar(est, d15(), T, tasas)
            if not est["univ"] or T - est["univ_ms"] >= 7 * DIA:
                renovar_universo(est, T, univ30, vol_30d)
            v4 = {}
            for s in est["univ"]:
                try:
                    v4[s] = [v for v in velas4(s, 200) if v[0] <= apertura]
                except Exception as e:
                    print(f"donchian10: sin velas de 4 h de {s}: {e}")
            b = [v for v in btc4 if v[0] <= apertura]
            if b and b[-1][0] == apertura:
                entradas += decidir(est, T, v4, b)
            est["ultima_4h_ms"] = apertura
    cerradas += vigilar(est, d15(), t, tasas)
    for c in CARTERAS:
        for s in est[c]["pos"]:
            if s in datos:
                est["ultimo"][s] = datos[s][-1][4]
    apuntar_curva(est, t, btc_px)
    for op in cerradas:
        print(f"donchian10 {op['cartera']}: cierra {op['simbolo']} ({op['motivo']}) {op['resultado']:+.2f} USDT")
    for e in entradas:
        print(f"donchian10 {e['cartera']}: abre {e['lado']} {e['simbolo']} a {e['entrada']:.6g}, stop {e['stop']:.6g}")
    return cerradas, entradas
