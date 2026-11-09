"""Aplica el criterio de éxito decidido el 09/11/2026 ANTES de ver resultados.
Uso (desde la raíz): python3 herramientas/laboratorio/criterio_tendencia.py [variantes...] [--virgen]

Una cartera (spot o futuros) pasa un tramo si cumple las 4 condiciones:
  1. R neto medio por operación > 0 (comisiones, deslizamiento y financiación incluidos)
  2. resultado > 0 % y mejor que el percentil 95 del control aleatorio de esa cartera
  3. caída máxima < 25 %
  4. al menos 60 operaciones cerradas en el tramo
Una variante pasa si la MISMA cartera pasa la prueba y el examen. Solo entonces se abre el tramo virgen
(jun–nov 2025), que debe pasar igual.
"""
import json, sys
LAB = "herramientas/laboratorio/datos"
virgen = "--virgen" in sys.argv
VARS = [a for a in sys.argv[1:] if not a.startswith("--")] or ["h4_ref", "h4_trail", "donchian", "donchian10"]


def p95(xs):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(0.95 * len(xs)))] if xs else None


def revisar(t, azar, tramo, cart):
    c = t[cart]
    ref = p95([a[tramo][cart]["pct"] for a in azar if tramo in a])
    conds = [c["r"] > 0, c["pct"] > 0 and (ref is None or c["pct"] > ref), c["caida"] < 25, c["ops"] >= 60]
    return all(conds), conds, ref


print(f"{'variante':11} {'tramo':7} {'cartera':8} {'result.':>8} {'p95 azar':>8} {'BTC':>7} {'caída':>6} "
      f"{'ops':>4} {'gan%':>5} {'R neto':>7}  1 2 3 4")
veredicto = {}
for v in VARS:
    try:
        R = json.load(open(f"{LAB}/tend_{v}{'_virgen' if virgen else ''}.json"))
    except FileNotFoundError:
        print(f"{v:11} (sin resultados)"); continue
    pasa = {"spot": True, "futuros": True}
    for tramo, t in R["tramos"].items():
        for cart in ("spot", "futuros"):
            ok, conds, ref = revisar(t, R["azar"], tramo, cart)
            pasa[cart] &= ok
            c = t[cart]
            print(f"{v:11} {tramo:7} {cart:8} {c['pct']:+7.1f}% {('%+7.1f%%' % ref) if ref is not None else '     —  '} "
                  f"{t['btc']:+6.1f}% {c['caida']:5.0f}% {c['ops']:4} {c['gan']:5.0f} {c['r']:+7.2f}  "
                  + " ".join("✓" if x else "✗" for x in conds))
    veredicto[v] = [k for k, x in pasa.items() if x]
print()
for v, carts in veredicto.items():
    print(f"{v}: {'PASA en ' + ' y '.join(carts) if carts else 'NO PASA'}")
