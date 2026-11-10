"""Comprueba que mesa/donchian.py (la cartera que corre hacia delante) hace EXACTAMENTE lo mismo que la variante
donchian10 de tendencia.py. Pasa por el código de la mesa, hora a hora, el tramo pedido con los datos del
laboratorio, y compara operación a operación con el resultado del laboratorio.
Uso (desde la raíz):
  INICIO_MS=1748736000000 FIN_MS=1764633600000 python3 herramientas/laboratorio/tendencia.py donchian10 0
  INICIO_MS=1748736000000 FIN_MS=1764633600000 python3 herramientas/laboratorio/repetir_donchian.py
Prueba + examen: python3 herramientas/laboratorio/tendencia.py donchian10 0
                 INICIO_MS=1764633600000 python3 herramientas/laboratorio/repetir_donchian.py
Resultado 10/11/2026: virgen 97 de 97 operaciones idénticas; prueba + examen: ver CLAUDE.md.
"""
import bisect, json, os, sys
os.environ["IA_PROVEEDOR"] = "ninguna"
sys.path.insert(0, ".")
from mesa import donchian as d

LAB = "herramientas/laboratorio/datos"
INICIO = int(os.environ["INICIO_MS"])
FIN = int(os.getenv("FIN_MS") or json.load(open(f"{LAB}/meta.json"))["fin"])
DIA, M15, TF = d.DIA, d.M15, d.TF
meta = json.load(open(f"{LAB}/meta.json"))
d15, t15 = {}, {}
for s in meta["pool"]:
    try:
        v = [x for x in json.load(open(f"{LAB}/velas/{s}.json")) if INICIO - 70 * DIA <= x[0] < FIN]
    except FileNotFoundError:
        continue
    if len(v) > 1000:
        d15[s], t15[s] = v, [x[0] for x in v]


def agrupar(vs):   # igual que tendencia.py: solo velas de 4 h completas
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


d4 = {s: agrupar(v) for s, v in d15.items()}
t4 = {s: [x[0] for x in v] for s, v in d4.items()}
ahora = [0]


def velas4(s, n):     # velas de 4 h ya cerradas en el momento simulado
    k = bisect.bisect_left(t4[s], ahora[0] - TF + 1)
    return d4[s][max(0, k - n):k]


def velas15(s, desde):
    a = bisect.bisect_left(t15[s], desde); b = bisect.bisect_left(t15[s], ahora[0] - M15 + 1)
    return d15[s][a:b]


def vol_30d(s):
    j = bisect.bisect_left(t15[s], ahora[0] - ahora[0] % M15)
    return sum(x[5] for x in d15[s][j - 2880:j]) if j >= 2880 else 0.0


def univ30(T):        # como universo_en de tendencia.py
    vol = {s: vol_30d(s) for s in d15}
    return [s for s, v in sorted(vol.items(), key=lambda x: -x[1]) if v > 0][:30]


estado, t = {}, INICIO + 2 * 60_000
while t <= FIN + 2 * 60_000:
    ahora[0] = t
    btc = velas15("BTCUSDT", t - 2 * M15)
    hace_falta = not estado or t - estado["donchian10"]["univ_ms"] >= 7 * DIA - TF   # el universo solo se mira cada 7 días
    d.ciclo(estado, {"BTCUSDT": btc}, t, univ30(t) if hace_falta else [], velas4=velas4, velas15=velas15, tasas={}, vol_30d=vol_30d)
    t += 3_600_000
est = estado["donchian10"]
mesa_ops = sorted((o["cartera"], o["simbolo"], o["entrada_t"], o["salida_t"], round(o["resultado"], 2)) for o in est["ops"])
lab = json.load(open(f"{LAB}/tend_donchian10{'_virgen' if INICIO < 1764633600000 else ''}.json"))   # antes del 02/12/2025 = virgen
lab_ops = sorted((o["cartera"], o["simbolo"], o["entrada_t"], o["salida_t"], round(o["resultado"], 2))
                 for o in lab["operaciones"] if o["salida_t"] <= FIN)
iguales = set(mesa_ops) & set(lab_ops)
print(f"Operaciones: mesa {len(mesa_ops)}, laboratorio {len(lab_ops)}, idénticas {len(iguales)}")
for o in sorted(set(mesa_ops) ^ set(lab_ops))[:20]:
    print("  distinta:", "mesa" if o in mesa_ops else "lab ", o)
for c in ("spot", "futuros"):
    print(f"{c}: mesa {sum(o[4] for o in mesa_ops if o[0] == c):+.2f} $ en cerradas; "
          f"lab {sum(o[4] for o in lab_ops if o[0] == c):+.2f} $")
