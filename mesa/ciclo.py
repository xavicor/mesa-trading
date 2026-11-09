"""Un ciclo de la mesa (se ejecuta cada 15 min en GitHub Actions).

Uso:
  python -m mesa.ciclo                      # producción (Supabase)
  MESA_ALMACEN_LOCAL=prueba python -m mesa.ciclo   # prueba local en archivos JSON
"""
import sys, time
from datetime import datetime, timezone

from . import config, evaluador, mercado
from .agentes import AGENTES, charts, ejecucion, esceptico, jefe, news, riesgo, scout, sentimiento
from .almacen import abrir, iso
from .ia import IA


class Mesa:
    """Recoge lo que dice cada agente (chat) y su estado (tarjetas del panel)."""

    def __init__(self, t_ms):
        self.t = t_ms
        self.chat = []
        self.tarjetas = {a: ("en espera", "") for a in AGENTES}

    def decir(self, agente, texto, simbolo=None, estado="activo"):
        self.chat.append(dict(t=iso(self.t + len(self.chat)), agente=agente, mensaje=texto, simbolo=simbolo))
        self.tarjetas[agente] = (estado, texto)
        print(f"[{agente}] {texto}")

    def tarjeta(self, agente, estado, texto):
        self.tarjetas[agente] = (estado, texto)

    def filas_agentes(self):
        return [dict(nombre=a, orden=i, estado=e, mensaje=m, actualizado=iso(self.t))
                for i, (a, (e, m)) in enumerate(self.tarjetas.items())]


def estado_inicial(t_ms, btc):
    return dict(inicio_ms=t_ms, saldo=config.SALDO_INICIAL, posiciones={}, btc_inicio=btc, dia=None,
                valor_inicio_dia=config.SALDO_INICIAL, pausa_dia=False, enfriamiento={}, mercado_ok=None,
                ciclos=0, ultimo_ciclo_ms=t_ms)


def cargar_datos(simbolos):
    datos = {}
    for s in simbolos:
        try:
            v = mercado.velas(s, limite=config.VELAS)
            if v:
                datos[s] = v
        except Exception as e:
            print(f"Sin datos de {s}: {e}")
    return datos


def ejecutar(alm=None, datos=None, univ=None, ahora_ms=None):
    alm = alm or abrir()
    t = ahora_ms or mercado.ahora_ms()
    if univ is None:
        univ = [u["simbolo"] for u in mercado.universo(config.UNIVERSO_N)]
    estado = alm.leer_estado()
    simbolos = list(dict.fromkeys(["BTCUSDT"] + univ + list((estado or {}).get("posiciones", {}))))
    datos = datos if datos is not None else cargar_datos(simbolos)
    if "BTCUSDT" not in datos:
        raise SystemExit("Sin datos de BTC: no se puede decidir nada este ciclo.")
    t = max(t, datos["BTCUSDT"][-1][0] + 900_000)  # hora = cierre de la última vela
    if estado and estado.get("ultima_vela_ms") == datos["BTCUSDT"][-1][0]:
        print("Esta vela ya se procesó (dos relojes a la vez): no se repite la reunión.")
        return estado
    precios = {s: v[-1][4] for s, v in datos.items()}
    mesa = Mesa(t)
    ia = None

    if estado is None:
        estado = estado_inicial(t, precios["BTCUSDT"])
        mesa.decir("JEFE", f"Arranca la mesa con {config.SALDO_INICIAL:,.0f} USDT ficticios. Comparamos contra mantener BTC.".replace(",", "."))
    ia = IA(estado)

    # 1) EJECUCIÓN vigila las posiciones abiertas vela a vela
    cerradas = ejecucion.vigilar(estado, datos)
    for op in cerradas:
        mesa.decir("EJECUCIÓN", ejecucion.mensaje_venta(op), op["simbolo"], "vendió")
    if cerradas:
        alm.guardar_estado(estado)  # primero el estado: si algo falla después, no se cierra dos veces
        alm.anadir("operaciones", [dict(op, entrada_t=iso(op["entrada_t"]), salida_t=iso(op["salida_t"])) for op in cerradas])
    if not cerradas:
        n = len(estado["posiciones"])
        mesa.tarjeta("EJECUCIÓN", "vigilando" if n else "en espera",
                     f"Vigilo {n} posición(es): " + ", ".join(s[:-4] for s in estado["posiciones"]) if n else "Sin posiciones abiertas.")

    # 2) RIESGO mira el mercado y los límites
    valor = ejecucion.valor_cartera(estado, precios)
    riesgo.nuevo_dia(estado, datetime.fromtimestamp(t / 1000, tz=timezone.utc).strftime("%Y-%m-%d"), valor)
    mercado_ok, btc_txt = riesgo.mercado(datos["BTCUSDT"])
    puede, motivo = riesgo.puede_abrir(estado, valor, mercado_ok)
    if mercado_ok != estado.get("mercado_ok"):
        mesa.decir("RIESGO", btc_txt, "BTCUSDT", "ok" if mercado_ok else "alerta")
        estado["mercado_ok"] = mercado_ok
    else:
        mesa.tarjeta("RIESGO", "ok" if puede else "alerta", btc_txt if puede else f"No se abre nada: {motivo}.")

    # 3) Revisar propuestas antiguas (¿qué habría pasado?) para medir a cada agente
    try:
        pendientes = alm.propuestas_pendientes()
    except Exception as e:
        pendientes = []
        print(f"No pude leer propuestas pendientes: {e}")
    for p in pendientes:
        try:
            v = datos.get(p["simbolo"]) or mercado.velas_desde(p["simbolo"], p["t_ms"])
            if v and v[0][0] > p["t_ms"]:
                v = mercado.velas_desde(p["simbolo"], p["t_ms"])
            r = evaluador.evaluar(p, v)
            if r:
                alm.actualizar_propuesta(p["id"], dict(resultado=r["resultado"], r=r["r"], cerrada=iso(r["cerrada_ms"])))
        except Exception as e:
            print(f"No pude evaluar la propuesta {p.get('id')}: {e}")

    # 4) SCOUT busca candidatas
    cands = scout.buscar({s: datos[s] for s in univ if s in datos})
    if cands:
        mesa.decir("SCOUT", scout.mensaje(cands, len(univ)), estado="propone")
    else:
        mesa.tarjeta("SCOUT", "buscando", scout.mensaje(cands, len(univ)))

    # 5) Debate de cada candidata (si RIESGO deja abrir)
    debates = 0
    observacion = not puede  # no se puede comprar, pero se debate igual para medir a los agentes
    if cands and observacion:
        mesa.decir("RIESGO", f"No se compra nada ({motivo}). La mesa debate en modo observación: "
                             "se apunta qué habría pasado, sin operar.", estado="veto")
    for c in cands:
        s = c["simbolo"]
        if debates >= config.MAX_DEBATES_CICLO:
            break
        if ia.disponible() and ia.debates_hoy() >= config.MAX_DEBATES_DIA:
            mesa.decir("RIESGO", f"Cupo de {config.MAX_DEBATES_DIA} debates con IA de hoy agotado: hasta mañana.", estado="alerta")
            break
        try:
            debates += _debatir(alm, mesa, ia, estado, c, datos, precios, t, btc_txt, mercado_ok, observacion, motivo)
        except Exception as e:  # una candidata problemática no debe parar la mesa
            mesa.decir("SISTEMA", f"Error al debatir {s[:-4]}: {str(e)[:160]}", s, "alerta")

    # 6) Curva de la cartera frente a mantener BTC, tarjetas y estado
    valor = ejecucion.valor_cartera(estado, precios)
    alm.anadir("curva", [dict(t=iso(t), valor=round(valor, 2),
                              btc=round(config.SALDO_INICIAL * precios["BTCUSDT"] / estado["btc_inicio"], 2))])
    for a in ("NEWS", "SENTIMIENTO", "ESCÉPTICO", "JEFE"):
        if mesa.tarjetas[a][0] == "en espera":
            modo = "con IA" if ia.disponible() else "en modo reglas (sin IA)"
            mesa.tarjeta(a, "en espera", f"Esperando candidatas ({modo}). Gasto IA: {estado['gasto_ia']['total_usd']:.2f} $ "
                                         f"de {config.PRESUPUESTO_IA_USD:.0f} $.")
    if mesa.tarjetas["CHARTS"][0] == "en espera":
        mesa.tarjeta("CHARTS", "en espera", "Sin candidatas que analizar.")
    estado["enfriamiento"] = {k: v for k, v in estado.get("enfriamiento", {}).items() if v > t}
    estado["ultimo_ciclo_ms"] = t
    estado["ultima_vela_ms"] = datos["BTCUSDT"][-1][0]
    estado["ciclos"] = estado.get("ciclos", 0) + 1
    estado["valor"] = round(valor, 2)
    estado["precios_pos"] = {s: precios.get(s) for s in estado["posiciones"]}
    estado["modo_ia"] = config.IA_PROVEEDOR if ia.disponible() else "reglas"
    alm.anadir("chat", mesa.chat)
    alm.actualizar_agentes(mesa.filas_agentes())
    alm.guardar_estado(estado)
    print(f"Ciclo {estado['ciclos']}: cartera {valor:.2f} USDT, {len(estado['posiciones'])} posiciones, "
          f"{debates} debates, gasto IA {estado['gasto_ia']['total_usd']:.3f} $")
    return estado


def _debatir(alm, mesa, ia, estado, c, datos, precios, t, btc_txt, mercado_ok, observacion, motivo):
    """Debate de una candidata. Devuelve 1 si llegó a debate (cuenta para el cupo) o 0."""
    s = c["simbolo"]
    plan = charts.plan(datos[s])
    mesa.decir("CHARTS", charts.mensaje(s, plan), s, "ok" if plan["valido"] else "descarta")
    ok, mot = riesgo.prefiltro(estado, s, plan, t)
    if not ok:
        mesa.decir("RIESGO", f"Descarto {s[:-4]}: {mot}.", s, "veto")
        return 0
    con_ia = ia.disponible()
    if con_ia:
        ia.contar_debate()
    n = news.analizar(ia, c, plan, btc_txt)
    mesa.decir("NEWS", news.mensaje(s, n), s)
    se = sentimiento.analizar(ia, c, plan, btc_txt)
    mesa.decir("SENTIMIENTO", sentimiento.mensaje(s, se), s)
    es = esceptico.analizar(ia, c, plan, n, se, btc_txt)
    mesa.decir("ESCÉPTICO", esceptico.mensaje(s, es), s, "pasa" if es["veredicto"] == "PASA" else "ok")
    j = jefe.decidir(ia, c, plan, n, se, es, btc_txt)
    mesa.decir("JEFE", jefe.mensaje(s, j), s, j["decision"].lower())
    horas = config.ESPERA_TRAS_ESPERAR_H if j["decision"] == "ESPERAR" else config.ESPERA_TRAS_DEBATE_H
    estado.setdefault("enfriamiento", {})[s] = t + horas * 3_600_000

    prop = dict(t=iso(t), t_ms=t, simbolo=s, observacion=observacion, entrada=plan["entrada"], stop=plan["stop"], objetivo=plan["objetivo"],
                rr=plan["rr"], motivo_scout=c["motivo"], tecnico=plan["tec"], news=n, sentimiento=se,
                esceptico=es, jefe=j, modo_ia=con_ia, ejecutada=False)
    try:
        filas = alm.anadir("propuestas", [prop])
        pid = filas[0]["id"] if filas else None
    except Exception as e:  # sin registro de la propuesta se puede seguir operando
        pid = None
        mesa.decir("SISTEMA", f"No pude guardar la propuesta de {s[:-4]}: {str(e)[:120]}", s, "alerta")

    if j["decision"] == "COMPRAR" and observacion:
        mesa.decir("RIESGO", f"{s[:-4]}: el JEFE compraría, pero estamos en observación ({motivo}). Solo se apunta.", s, "veto")
    elif j["decision"] == "COMPRAR":
        valor = ejecucion.valor_cartera(estado, precios)
        puede2, mot2 = riesgo.puede_abrir(estado, valor, mercado_ok)
        tam, veto = riesgo.dimensionar(plan, valor, estado["saldo"]) if puede2 else (None, mot2)
        if tam:
            mesa.decir("RIESGO", f"{s[:-4]}: OK. Arriesgo {tam['riesgo_usd']:.2f} USDT hasta el stop "
                                 f"({tam['riesgo_usd'] / valor:.1%} del capital; posición {tam['peso']:.0%}).", s, "ok")
            mesa.decir("EJECUCIÓN", ejecucion.comprar(estado, s, plan, tam, t, pid), s, "compró")
            alm.guardar_estado(estado)
            if pid is not None:
                alm.actualizar_propuesta(pid, dict(ejecutada=True))
        else:
            mesa.decir("RIESGO", f"Veto a {s[:-4]}: {veto}.", s, "veto")
    return 1


if __name__ == "__main__":
    inicio = time.time()
    print("Clave Supabase:", config.diagnostico_clave(config.SUPABASE_SECRET_KEY))
    print("Clave IA:", config.IA_PROVEEDOR, config.diagnostico_clave(config.XAI_API_KEY or config.ANTHROPIC_API_KEY))
    ejecutar()
    print(f"Hecho en {time.time() - inicio:.1f} s")
    sys.exit(0)
