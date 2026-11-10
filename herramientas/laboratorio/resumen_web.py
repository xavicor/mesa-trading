"""Genera panel/laboratorio.json (datos ligeros de la página Laboratorio) a partir del simulador de tendencia.py.
No cambia nada de la estrategia: ejecuta tendencia.py tal cual (donchian10) y guarda curvas diarias y percentiles.

Uso (desde la raíz; antes: DIAS=740 python3 herramientas/laboratorio/descargar.py):
  python3 herramientas/laboratorio/resumen_web.py completo 200    # prueba + examen (02/12/2025 → hoy)
  INICIO_MS=1748736000000 FIN_MS=1764633600000 python3 herramientas/laboratorio/resumen_web.py virgen 200
  python3 herramientas/laboratorio/resumen_web.py juntar          # escribe panel/laboratorio.json
"""
import json, os, random, runpy, sys, time

LAB = "herramientas/laboratorio/datos"
modo = sys.argv[1]


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def cortar(curva, a_, b_):
    """Como por_tramo de tendencia.py: el último día antes del tramo + los días del tramo."""
    return [x for x in curva if x["t"] < a_][-1:] + [x for x in curva if a_ <= x["t"] < b_]


if modo in ("completo", "virgen"):
    n_azar = int(sys.argv[2]) if len(sys.argv) > 2 else 200
    sys.argv = ["tendencia.py", "donchian10", "0"]
    L = runpy.run_path("herramientas/laboratorio/tendencia.py", run_name="lab")
    t0 = time.time()
    R = L["simular"]()
    prob = R["entradas"] / max(1, R["reuniones_libres"])
    print(f"real en {time.time() - t0:.0f} s, {len(R['operaciones'])} operaciones", flush=True)
    azar = []
    for semilla in range(n_azar):
        azar.append(L["simular"](random.Random(semilla), prob))
        if semilla % 20 == 19:
            print(f"  azar {semilla + 1}/{n_azar} ({time.time() - t0:.0f} s)", flush=True)
    stats_real, stats_azar = L["por_tramo"](R), [L["por_tramo"](a) for a in azar]
    out = {}
    for nom, a, b in L["TRAMOS"]:
        a_, b_ = L["fecha"](a), L["fecha"](min(b, 10 ** 13))
        cv = cortar(R["curva"], a_, b_)
        tr = dict(dias=[x["t"] for x in cv], stats=stats_real[nom])
        for cart, k in (("spot", "valor"), ("futuros", "futuros"), ("btc", "btc")):
            tr[cart] = [round(1000 * x[k] / cv[0][k], 1) for x in cv]
        for cart, k in (("spot", "valor"), ("futuros", "futuros")):
            series = []
            for A in azar:
                ca = cortar(A["curva"], a_, b_)
                series.append([1000 * x[k] / ca[0][k] for x in ca])
            n = min(len(s) for s in series)
            tr[f"azar_{cart}"] = {q: [round(pct([s[i] for s in series], v), 1) for i in range(n)]
                                  for q, v in (("p5", .05), ("p50", .5), ("p95", .95))}
            finales = [sa[nom][cart]["pct"] for sa in stats_azar if nom in sa]
            tr["stats"][cart]["p95_azar"] = round(pct(finales, .95), 2)
            tr["stats"][cart]["supera_azar"] = round(100 * sum(f < stats_real[nom][cart]["pct"] for f in finales) / len(finales), 1)
        if nom == "virgen":
            tr["operaciones"] = [dict(o, entrada_t=L["fecha"](o["entrada_t"]), salida_t=L["fecha"](o["salida_t"]))
                                 for o in R["operaciones"] if a <= o["salida_t"] < b]
        out[nom] = tr
    json.dump(dict(azar=n_azar, tramos=out, generado=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())),
              open(f"{LAB}/web_{modo}.json", "w"), ensure_ascii=False)
    print("hecho", modo, round(time.time() - t0), "s")

elif modo == "juntar":
    tramos = {}
    for m in ("virgen", "completo"):
        tramos.update(json.load(open(f"{LAB}/web_{m}.json"))["tramos"])
    datos = dict(generado=time.strftime("%Y-%m-%d", time.gmtime()), azar=200,
                 tramos={k: tramos[k] for k in ("virgen", "prueba", "examen") if k in tramos})
    with open("panel/laboratorio.json", "w") as f:
        json.dump(datos, f, ensure_ascii=False, separators=(",", ":"))
    print("panel/laboratorio.json:", os.path.getsize("panel/laboratorio.json") // 1024, "KB")
