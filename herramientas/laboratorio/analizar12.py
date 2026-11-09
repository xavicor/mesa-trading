# Uso (desde la raíz): python3 herramientas/laboratorio/descargar.py ; python3 herramientas/laboratorio/simular12.py VARIANTE ; python3 herramientas/laboratorio/analizar12.py
import json, sys
CORTE = "2026-07-10"   # antes: prueba (8 meses aprox.) · después: examen (4 meses)
VARS = sys.argv[1:] or ["actual", "btc_estable", "btc_lento", "sin_be", "be_15"]
def caida(xs):
    m = c = 0
    for x in xs: m = max(m, x); c = max(c, 1 - x / m)
    return c
def tramo(curva, ops, a, b):
    cv = [p for p in curva if a <= p["t"][:10] < b]
    o = [x for x in ops if a <= str(x["salida_t"])[:10] < b]
    r = {}
    for k in ("valor", "futuros", "btc"):
        r[k] = 100 * (cv[-1][k] / cv[0][k] - 1); r["dd_" + k] = 100 * caida([p[k] for p in cv])
    r["n"] = len(o); r["gan"] = 100 * sum(x["resultado"] > 0 for x in o) / max(1, len(o))
    r["R"] = sum(x.get("r") or 0 for x in o) / max(1, len(o))
    r["largos"] = sum(x["resultado"] for x in o if x.get("lado", "largo") == "largo")
    r["cortos"] = sum(x["resultado"] for x in o if x.get("lado") == "corto")
    return r, cv[0]["t"][:10], cv[-1]["t"][:10]
print(f"{'variante':12} {'tramo':8} {'Spot':>7} {'Fut x5':>7} {'BTC':>7} | {'caída S/F':>11} | {'ops':>4} {'gan%':>5} {'R med':>6} | {'$ largos':>9} {'$ cortos':>9}")
for v in VARS:
    try: R = json.load(open(f"herramientas/laboratorio/datos/res_{v}.json"))
    except FileNotFoundError: continue
    for nom, a, b in (("prueba", "0000", CORTE), ("examen", CORTE, "9999")):
        r, d, h = tramo(R["curva"], R["operaciones"], a, b)
        print(f"{v:12} {nom:8} {r['valor']:+6.1f}% {r['futuros']:+6.1f}% {r['btc']:+6.1f}% | {r['dd_valor']:4.0f}%/{r['dd_futuros']:3.0f}% | {r['n']:4} {r['gan']:5.0f} {r['R']:+6.2f} | {r['largos']:+9.0f} {r['cortos']:+9.0f}")
print("Fechas:", d if False else "", "corte", CORTE)
