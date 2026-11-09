"""Reproduce la mesa reunión a reunión (cada 15 min) sobre datos pasados, en modo reglas (sin IA).
En cada reunión solo ve las velas cerradas hasta ese momento (sin mirar el futuro)."""
import copy, json, os, sys, time
os.environ["IA_PROVEEDOR"] = "ninguna"
for k in ("CALLMEBOT_TELEFONO", "CALLMEBOT_APIKEY", "SUPABASE_SECRET_KEY", "XAI_API_KEY"):
    os.environ.pop(k, None)
sys.path.insert(0, ".")
from mesa import ciclo, config, mercado, avisos
from mesa.almacen import AlmacenLocal

class AlmacenMemoria(AlmacenLocal):
    def __init__(self): self.mem = {}
    def _leer(self, n, d): return self.mem.get(n, d)
    def _escribir(self, n, d): self.mem[n] = d

os.makedirs("herramientas/datos_mes", exist_ok=True)
D = json.load(open("herramientas/datos_mes/velas.json"))
univ, datos = D["univ"], D["datos"]
avisos.activos = lambda: False
mercado.financiacion = lambda s: None          # financiación por defecto (0,01 % cada 8 h)
ahora = {"t": 0}
def velas_desde(s, desde_ms, intervalo="15m"):   # solo pasado: nada posterior a la reunión actual
    return [v for v in datos.get(s, []) if desde_ms <= v[0] and v[0] + 900_000 <= ahora["t"]]
mercado.velas_desde = velas_desde
config.REINICIOS_CUPO = {}

btc = datos["BTCUSDT"]
idx = {s: {v[0]: i for i, v in enumerate(vs)} for s, vs in datos.items()}
alm = AlmacenMemoria()
import io, contextlib
inicio = config.VELAS
n = len(btc) - inicio
t0 = time.time()
for k, i in enumerate(range(inicio, len(btc))):
    t_vela = btc[i][0]
    ahora["t"] = t_vela + 900_000
    ventana = {}
    for s, vs in datos.items():
        j = idx[s].get(t_vela)
        if j is not None and j + 1 >= config.VELAS:
            ventana[s] = vs[j + 1 - config.VELAS:j + 1]
    with contextlib.redirect_stdout(io.StringIO()):
        ciclo.ejecutar(alm, ventana, univ, ahora["t"])
    if k % 288 == 0:
        print(f"{k}/{n} reuniones ({time.time()-t0:.0f} s)", flush=True)
json.dump(alm.mem, open("herramientas/datos_mes/resultado.json", "w"), ensure_ascii=False)
print("hecho", time.time() - t0)
