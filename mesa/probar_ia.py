"""Prueba rápida de la IA (una sola candidata ficticia, sin tocar la base de datos).
Sirve para comprobar que la clave funciona y que el bot entiende las respuestas. Coste < 0,05 $.

Uso: python -m mesa.probar_ia
"""
from . import config, mercado
from .agentes import charts, esceptico, jefe, news, scout, sentimiento
from .ia import IA


def main():
    print("Proveedor:", config.IA_PROVEEDOR, "| modelo:", config.XAI_MODELO, "|", config.diagnostico_clave(config.XAI_API_KEY))
    v = mercado.velas("SOLUSDT", limite=config.VELAS)
    cand = dict(simbolo="SOLUSDT", motivo="prueba de conexión", puntos=0, **scout.medir(v))
    plan = charts.plan(v)
    estado = {}
    ia = IA(estado)
    n = news.analizar(ia, cand, plan, "")
    print("NEWS:", news.mensaje("SOLUSDT", n), "| modo", n["modo"], "| coste", n.get("coste"))
    s = sentimiento.analizar(ia, cand, plan, "")
    print("SENTIMIENTO:", sentimiento.mensaje("SOLUSDT", s), "| modo", s["modo"], "| coste", s.get("coste"))
    e = esceptico.analizar(ia, cand, plan, n, s, "")
    print("ESCÉPTICO:", esceptico.mensaje("SOLUSDT", e), "| modo", e["modo"])
    j = jefe.decidir(ia, cand, plan, n, s, e, "")
    print("JEFE:", jefe.mensaje("SOLUSDT", j), "| modo", j["modo"])
    print(f"Gasto total de la prueba: {estado['gasto_ia']['total_usd']:.4f} $ en {estado['gasto_ia']['llamadas']} llamadas")
    if "ia" not in (n["modo"], s["modo"], e["modo"], j["modo"]):
        raise SystemExit("La IA no respondió: revisa la clave XAI_API_KEY o el saldo.")


if __name__ == "__main__":
    main()
