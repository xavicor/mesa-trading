# Uso (desde la raíz): python3 herramientas/laboratorio/analizar_largo.py [variantes...]
import json, sys, statistics as st
CORTE = "2026-07-10"   # antes: prueba · después: examen (igual que analizar12.py)
VARS = sys.argv[1:] or ["m15", "h1", "h4", "h1_sin_be", "h4_sin_be"]
def caida(xs):
    m = c = 0
    for x in xs: m = max(m, x); c = max(c, 1 - x / m)
    return c
def fecha(ms):
    import time; return time.strftime("%Y-%m-%d", time.gmtime(ms / 1000))
def med(xs): return sum(xs) / len(xs) if xs else 0
print(f"{'variante':10} {'tramo':7} {'Spot':>7} {'Fut x5':>7} {'BTC':>7} | {'caída S/F':>9} | {'ops':>4} {'gan%':>4} {'R neto':>6} | "
      f"{'$ larg':>6} {'$ cort':>6} || {'prop':>5} {'stop%':>5} | {'Rbruto L/C':>11} | {'Rneto L(spot)/C(fut)':>20}")
for v in VARS:
    try: R = json.load(open(f"herramientas/laboratorio/datos/largo_{v}.json"))
    except FileNotFoundError: continue
    for nom, a, b in (("prueba", "0000", CORTE), ("examen", CORTE, "9999")):
        cv = [p for p in R["curva"] if a <= p["t"] < b]
        if nom == "examen": cv = [x for x in R["curva"] if x["t"] < CORTE][-1:] + cv   # empieza donde acaba la prueba
        r = {k: 100 * (cv[-1][k] / cv[0][k] - 1) for k in ("valor", "futuros", "btc")}
        o = [x for x in R["operaciones"] if a <= fecha(x["salida_t"]) < b]
        pr = [x for x in R["propuestas"] if a <= fecha(x["t"]) < b and "r_bruto" in x]
        L = [x for x in pr if x["lado"] == "largo"]; C = [x for x in pr if x["lado"] == "corto"]
        print(f"{v:10} {nom:7} {r['valor']:+6.1f}% {r['futuros']:+6.1f}% {r['btc']:+6.1f}% | "
              f"{100*caida([p['valor'] for p in cv]):3.0f}%/{100*caida([p['futuros'] for p in cv]):3.0f}% | "
              f"{len(o):4} {100*med([x['resultado']>0 for x in o]):4.0f} {med([x['r'] for x in o]):+6.2f} | "
              f"{sum(x['resultado'] for x in o if x['lado']=='largo'):+6.0f} {sum(x['resultado'] for x in o if x['lado']=='corto'):+6.0f} || "
              f"{len(pr):5} {100*st.median([x['riesgo_pct'] for x in pr]) if pr else 0:5.2f} | "
              f"{med([x['r_bruto'] for x in L]):+5.2f}/{med([x['r_bruto'] for x in C]):+5.2f} | "
              f"{med([x['r_neto_spot'] for x in L]):+9.2f}/{med([x['r_neto_fut'] for x in C]):+5.2f}")
print("Prueba hasta", CORTE, "· examen después. R neto = con comisiones y deslizamiento. Propuestas = todas las que llegan a debate (se compren o no).")
