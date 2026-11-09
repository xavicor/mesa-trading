"""Laboratorio: la mesa en modo reglas sobre 12 meses, con una variante. Uso: python3 simular12.py VARIANTE
Variantes (decididas ANTES de ver resultados):
  actual       tal cual está la mesa
  btc_estable  el régimen de BTC solo cambia si la condición nueva se mantiene 8 velas seguidas (2 h)
  btc_lento    régimen con velas de 1 h: precio > media de 200 h y media 50 h > media 200 h (~8 días)
  sin_be       sin stop a break-even
  be_15        break-even al ganar 1,5R (ahora 1R)
"""
import io, contextlib, json, os, sys, time
os.environ["IA_PROVEEDOR"] = "ninguna"
for k in ("CALLMEBOT_TELEFONO", "CALLMEBOT_APIKEY", "SUPABASE_SECRET_KEY", "XAI_API_KEY"):
    os.environ.pop(k, None)
sys.path.insert(0, ".")
from mesa import ciclo, config, mercado, avisos
from mesa.agentes import riesgo
from mesa.indicadores import ema
from mesa.almacen import AlmacenLocal

VAR = sys.argv[1]
LAB = "herramientas/laboratorio/datos"
meta = json.load(open(os.getenv("META", f"{LAB}/meta.json")))
datos = {}
for s in meta["pool"]:
    try:
        v = json.load(open(f"{LAB}/velas/{s}.json"))
        if len(v) > 1000: datos[s] = v
    except FileNotFoundError: pass
btc = datos["BTCUSDT"]
idx = {s: {v[0]: i for i, v in enumerate(vs)} for s, vs in datos.items()}

# --- universo de cada momento: las 30 con más volumen en los 30 días anteriores (se recalcula cada 7 días)
def universo_en(t):
    vol = {}
    for s, vs in datos.items():
        j = idx[s].get(t)
        if j is None or j < 2880: continue
        vol[s] = sum(x[5] for x in vs[j - 2880:j])
    return [s for s, _ in sorted(vol.items(), key=lambda x: -x[1])[:config.UNIVERSO_N]]

# --- almacén en memoria, rápido
class Alm(AlmacenLocal):
    def __init__(self): self.mem = {"curva": [], "operaciones": [], "propuestas": []}; self.n = 0; self.pend = {}
    def leer_estado(self): return self.mem.get("estado")
    def guardar_estado(self, e): self.mem["estado"] = e
    def anadir(self, tabla, filas):
        if tabla in ("chat",): return []
        out = []
        for f in filas:
            self.n += 1; f = dict(f, id=self.n); self.mem[tabla].append(f); out.append(f)
            if tabla == "propuestas": self.pend[f["id"]] = f
        return out
    def actualizar_agentes(self, filas): pass
    def propuestas_pendientes(self): return list(self.pend.values())
    def actualizar_propuesta(self, pid, campos):
        for p in self.mem["propuestas"][::-1]:
            if p["id"] == pid: p.update(campos); break
        if campos.get("resultado"): self.pend.pop(pid, None)
    def tabla(self, n): return self.mem.get(n, [])

avisos.activos = lambda: False
mercado.financiacion = lambda s: None
ahora = {"t": 0}
mercado.velas_desde = lambda s, d, i="15m": [v for v in datos.get(s, []) if d <= v[0] and v[0] + 900_000 <= ahora["t"]]
config.REINICIOS_CUPO = {}

# --- variantes
mercado_orig = riesgo.mercado
if VAR == "btc_estable":
    reg = {"ok": None}
    def m(velas):
        c = [v[4] for v in velas]; e50, e200 = ema(c, 50), ema(c, 200)
        crudo = [c[k] > e200[k] and e50[k] > e200[k] for k in range(-8, 0)]
        if reg["ok"] is None or all(x == crudo[-1] for x in crudo): reg["ok"] = crudo[-1]
        ok, txt = mercado_orig(velas)
        return reg["ok"], txt.replace("alcista", "@").replace("bajista", "alcista" if reg["ok"] else "bajista").replace("@", "alcista" if reg["ok"] else "bajista")
    riesgo.mercado = m
elif VAR == "btc_lento":
    h1 = [(btc[k][0], btc[k + 3][4]) for k in range(len(btc) - 3) if btc[k][0] % 3_600_000 == 0 and btc[k + 3][0] == btc[k][0] + 2_700_000]
    tiempos = [x[0] for x in h1]; cierres = [x[1] for x in h1]
    E50, E200 = ema(cierres, 50), ema(cierres, 200)
    import bisect
    def m(velas):
        t = velas[-1][0] + 900_000
        k = bisect.bisect_right(tiempos, t - 3_600_000) - 1   # última vela de 1 h ya cerrada
        ok = k >= 200 and cierres[k] > E200[k] and E50[k] > E200[k]
        return ok, f"BTC {velas[-1][4]:.0f}: {'alcista' if ok else 'bajista'} (1 h)"
    riesgo.mercado = m
elif VAR == "sin_be":
    config.BREAKEVEN_R = 1e9
elif VAR == "be_15":
    config.BREAKEVEN_R = 1.5
elif VAR != "actual":
    raise SystemExit("variante desconocida")

alm = Alm()
inicio = 2880 + config.VELAS
univ, t_univ = None, 0
t0 = time.time()
FIN = min(len(btc), inicio + int(os.getenv("LIMITE", "10000000")))
for i in range(inicio, FIN):
    t_vela = btc[i][0]
    ahora["t"] = t_vela + 900_000
    if univ is None or t_vela - t_univ >= 7 * 86_400_000:
        univ, t_univ = universo_en(t_vela), t_vela
    e = alm.mem.get("estado") or {}
    abiertas = list(e.get("posiciones", {})) + list(e.get("futuros", {}).get("posiciones", {}))
    ventana = {}
    for s in dict.fromkeys(["BTCUSDT"] + univ + abiertas):
        j = idx.get(s, {}).get(t_vela)
        if j is not None and j + 1 >= config.VELAS:
            ventana[s] = datos[s][j + 1 - config.VELAS:j + 1]
    with contextlib.redirect_stdout(io.StringIO()):
        ciclo.ejecutar(alm, ventana, [s for s in univ if s in ventana], ahora["t"])
    if (i - inicio) % 2880 == 0:
        print(f"{VAR}: {i-inicio}/{len(btc)-inicio} ({time.time()-t0:.0f} s)", flush=True)
salida = {k: alm.mem[k] for k in ("curva", "operaciones", "propuestas")}
salida["estado"] = alm.mem["estado"]
json.dump(salida, open(f"{LAB}/res_{VAR}.json", "w"), ensure_ascii=False)
print(VAR, "hecho", round(time.time() - t0))
