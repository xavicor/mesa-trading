# Uso (desde la raíz del repo): python3 herramientas/descargar_mes.py && python3 herramientas/simular_mes.py && python3 herramientas/analizar_mes.py
import json, collections
from datetime import datetime, timezone
R = json.load(open("herramientas/datos_mes/resultado.json"))
D = json.load(open("herramientas/datos_mes/velas.json"))
e, curva, ops, props, chat = R["estado"], R["curva"], R.get("operaciones", []), R.get("propuestas", []), R["chat"]
f = lambda ms: datetime.fromtimestamp(ms/1000, tz=timezone.utc).strftime("%d/%m")
print("Periodo:", curva[0]["t"][:16], "→", curva[-1]["t"][:16], "| reuniones:", e["ciclos"])
print("Final: spot", curva[-1]["valor"], "| futuros", curva[-1].get("futuros"), "| BTC", curva[-1]["btc"])
def caida(xs):
    m, c = 0, 0
    for x in xs: m = max(m, x); c = max(c, 1 - x/m)
    return c
print("Caída máx: spot %.1f%% futuros %.1f%% BTC %.1f%%" % (100*caida([p["valor"] for p in curva]), 100*caida([p["futuros"] for p in curva]), 100*caida([p["btc"] for p in curva])))
print("Errores SISTEMA:", sum(1 for m in chat if m["agente"]=="SISTEMA"), [m["mensaje"][:80] for m in chat if m["agente"]=="SISTEMA"][:3])
print("\nOPERACIONES:", len(ops))
for cart in ("spot", "futuros"):
    o = [x for x in ops if x.get("cartera", "spot") == cart]
    if not o: print(cart, "0"); continue
    g = [x for x in o if x["resultado"] > 0]
    print(f"{cart}: {len(o)} ops, {len(g)} ganadoras ({100*len(g)/len(o):.0f} %), total {sum(x['resultado'] for x in o):+.2f} $, R medio {sum(x.get('r',0) or 0 for x in o)/len(o):+.2f}")
    print("   motivos:", collections.Counter(x.get("motivo") for x in o).most_common())
    print("   lados:", collections.Counter(x.get("lado") for x in o).most_common())
abiertas = list(e["posiciones"]) + list(e.get("futuros", {}).get("posiciones", {}))
print("abiertas al final:", abiertas)
print("\nPROPUESTAS debatidas:", len(props), "| observación:", sum(p["observacion"] for p in props))
dec = collections.Counter(p["jefe"]["decision"] for p in props); print("JEFE:", dict(dec))
print("ESCÉPTICO:", dict(collections.Counter(p["esceptico"]["veredicto"] for p in props)))
res = [p for p in props if p.get("resultado")]
print("resueltas:", len(res), dict(collections.Counter(p["resultado"] for p in res)))
for d in ("COMPRAR","VENDER","ESPERAR","PASAR"):
    rr = [p["r"] for p in res if p["jefe"]["decision"]==d]
    if rr: print(f"  JEFE {d}: {len(rr)} resueltas, ganarían {sum(r>0 for r in rr)} ({100*sum(r>0 for r in rr)/len(rr):.0f} %), media {sum(rr)/len(rr):+.2f}R")
for v in ("PASA","ENTRA"):
    rr = [p["r"] for p in res if p["esceptico"]["veredicto"]==v]
    if rr: print(f"  ESCÉPTICO {v}: {len(rr)}, habrían ganado {sum(r>0 for r in rr)} ({100*sum(r>0 for r in rr)/len(rr):.0f} %), media {sum(rr)/len(rr):+.2f}R")
for l in ("largo","corto"):
    rr = [p["r"] for p in res if p["lado"]==l]
    if rr: print(f"  todas las {l}s: {len(rr)}, ganarían {100*sum(r>0 for r in rr)/len(rr):.0f} %, media {sum(rr)/len(rr):+.2f}R")
print("\nPOR SEMANA (valor al final de cada semana)")
for k in range(0, len(curva), 672):
    p = curva[min(k+671, len(curva)-1)]; print(" ", p["t"][:10], "spot", p["valor"], "fut", p["futuros"], "btc", p["btc"])
print("\nRIESGO descartes:", collections.Counter(m["mensaje"].split(":")[1].strip()[:30] for m in chat if m["agente"]=="RIESGO" and m["mensaje"].startswith("Descarto")).most_common(6))
print("BTC alcista en % de reuniones:", round(100*sum(1 for m in chat if m['agente']=='RIESGO' and 'alcista' in m['mensaje'])/1,0), "(cambios)")
