"""Un ciclo de la mesa (se ejecuta cada 15 min en GitHub Actions).

Uso:
  python -m mesa.ciclo                      # producción (Supabase)
  MESA_ALMACEN_LOCAL=prueba python -m mesa.ciclo   # prueba local en archivos JSON
"""
import sys, time
from datetime import datetime, timezone

from zoneinfo import ZoneInfo

from . import avisos, config, donchian, evaluador, mercado, sombra
from .agentes import AGENTES, charts, ejecucion, esceptico, jefe, news, riesgo, scout, sentimiento
from .almacen import abrir, iso
from .ia import IA


class Mesa:
    """Recoge lo que dice cada agente (chat) y su estado (tarjetas del panel)."""

    def __init__(self, t_ms):
        self.t = t_ms
        self.chat = []
        self.avisos = []  # lo que se manda al móvil al final del ciclo
        self.tarjetas = {a: ("en espera", "") for a in AGENTES}

    def decir(self, agente, texto, simbolo=None, estado="activo"):
        self.chat.append(dict(t=iso(self.t + len(self.chat)), agente=agente, mensaje=texto, simbolo=simbolo))
        if agente == "EJECUCIÓN" and estado in ("compró", "vendió"):
            icono = "🟢" if estado == "compró" else ("✅" if "+" in texto.split("USDT")[0][-12:] else "🔴")
            self.avisos.append(f"{icono} {texto}")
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
    abiertas = list((estado or {}).get("posiciones", {})) + list((estado or {}).get("futuros", {}).get("posiciones", {}))
    abiertas += sombra.simbolos_abiertos(estado or {})
    simbolos = list(dict.fromkeys(["BTCUSDT"] + univ + abiertas))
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
    if config.FUTUROS_ACTIVOS and "futuros" not in estado:
        estado["futuros"] = ejecucion.nueva_cartera_futuros()
        estado["futuros"].update(inicio_ms=t, btc_inicio=precios["BTCUSDT"])
        mesa.decir("JEFE", f"Abrimos también una cartera de FUTUROS x{config.APALANCAMIENTO} con "
                           f"{config.SALDO_INICIAL:,.0f} USDT ficticios: largos con BTC alcista y cortos con BTC bajista. "
                           "Mismo riesgo por operación (1 %).".replace(",", "."))
    fut = estado.get("futuros")
    ia = IA(estado)
    hechos = estado.setdefault("reinicios_cupo_hechos", [])
    for dia, motivo in config.REINICIOS_CUPO.items():
        if dia not in hechos:
            antes = ia.gasto["debates_dia"].get(dia, 0)
            ia.gasto["debates_dia"][dia] = 0
            hechos.append(dia)
            mesa.decir("RIESGO", f"Cupo de debates del {dia} reiniciado ({antes} → 0): {motivo}. "
                                 f"El gasto real de IA se mantiene ({ia.gasto['total_usd']:.2f} $ de "
                                 f"{config.PRESUPUESTO_IA_USD:.0f} $).", estado="ok")

    # 1) EJECUCIÓN vigila las posiciones abiertas vela a vela
    cerradas = ejecucion.vigilar(estado, datos)
    for op in cerradas:
        mesa.decir("EJECUCIÓN", ejecucion.mensaje_venta(op), op["simbolo"], "vendió")
    if cerradas:
        alm.guardar_estado(estado)  # primero el estado: si algo falla después, no se cierra dos veces
        alm.anadir("operaciones", [dict(op, cartera="spot", lado="largo", entrada_t=iso(op["entrada_t"]),
                                        salida_t=iso(op["salida_t"])) for op in cerradas])
    cerradas_fut = []
    tasas = {}
    if fut:
        tasas = {s: mercado.financiacion(s) for s in fut["posiciones"]}
        cerradas_fut = ejecucion.vigilar_futuros(fut, datos, tasas)
        for op in cerradas_fut:
            mesa.decir("EJECUCIÓN", ejecucion.mensaje_cierre_futuros(op), op["simbolo"], "vendió")
        if cerradas_fut:
            alm.guardar_estado(estado)
            alm.anadir("operaciones", [dict(op, entrada_t=iso(op["entrada_t"]), salida_t=iso(op["salida_t"])) for op in cerradas_fut])
    if not cerradas and not cerradas_fut:
        nombres = [s[:-4] + " (spot)" for s in estado["posiciones"]]
        if fut:
            nombres += [s[:-4] + (" (largo x" if p["lado"] == "largo" else " (corto x") + f"{p['apalancamiento']})"
                        for s, p in fut["posiciones"].items()]
        mesa.tarjeta("EJECUCIÓN", "vigilando" if nombres else "en espera",
                     ("Vigilo: " + ", ".join(nombres) + ".") if nombres else "Sin posiciones abiertas.")

    # 1b) Cartera sombra «sin IA»: vigila sus posiciones (nunca para la mesa)
    _sombra(estado, "vigilar", datos=datos, precios=precios,
            dia=datetime.fromtimestamp(t / 1000, tz=timezone.utc).strftime("%Y-%m-%d"),
            tasa=lambda s: tasas[s] if s in tasas else tasas.setdefault(s, mercado.financiacion(s)))

    # 2) RIESGO mira el mercado y los límites
    valor = ejecucion.valor_cartera(estado, precios)
    riesgo.nuevo_dia(estado, datetime.fromtimestamp(t / 1000, tz=timezone.utc).strftime("%Y-%m-%d"), valor)
    mercado_ok, btc_txt = riesgo.mercado(datos["BTCUSDT"])
    lado = riesgo.direccion(mercado_ok)
    dia = datetime.fromtimestamp(t / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
    # spot: solo largos
    puede_spot, motivo_spot = riesgo.puede_abrir(estado, valor, mercado_ok) if lado == "largo" else (False, "en spot no se va en corto")
    puede_fut, motivo_fut = False, "cartera de futuros desactivada"
    if fut:
        valor_fut = ejecucion.valor_futuros(fut, precios)
        riesgo.nuevo_dia(fut, dia, valor_fut)
        puede_fut, motivo_fut = riesgo.puede_abrir_futuros(fut, valor_fut, lado, mercado_ok)
    puede = puede_spot or puede_fut
    motivo = "; ".join(m for m in (motivo_spot if not puede_spot else "", motivo_fut if not puede_fut else "") if m)
    if mercado_ok != estado.get("mercado_ok"):
        extra = "" if mercado_ok or not fut else " En futuros se buscan CORTOS."
        mesa.decir("RIESGO", btc_txt + extra, "BTCUSDT", "ok" if mercado_ok else "alerta")
        estado["mercado_ok"] = mercado_ok
    else:
        dondes = [n for n, ok in (("spot", puede_spot), ("futuros", puede_fut)) if ok]
        mesa.tarjeta("RIESGO", "ok" if puede else "alerta",
                     f"{btc_txt} Se puede abrir en: {', '.join(dondes)} ({'largos' if lado == 'largo' else 'cortos'})."
                     if puede else f"No se abre nada: {motivo}.")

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
    cands = scout.buscar({s: datos[s] for s in univ if s in datos}, lado)
    if cands:
        mesa.decir("SCOUT", scout.mensaje(cands, len(univ), lado), estado="propone")
    else:
        mesa.tarjeta("SCOUT", "buscando", scout.mensaje(cands, len(univ), lado))

    # 5) Debate de cada candidata (si RIESGO deja abrir)
    debates = 0
    observacion = not puede  # no se puede abrir en ninguna cartera, pero se debate igual para medir a los agentes
    if cands and observacion:
        mesa.decir("RIESGO", f"No se abre nada ({motivo}). La mesa debate en modo observación: "
                             "se apunta qué habría pasado, sin operar.", estado="veto")
    for c in cands:
        s = c["simbolo"]
        if debates >= config.MAX_DEBATES_CICLO:
            break
        try:
            debates += _debatir(alm, mesa, ia, estado, c, datos, precios, t, btc_txt, mercado_ok, observacion, motivo,
                                lado, puede_spot, puede_fut)
        except Exception as e:  # una candidata problemática no debe parar la mesa
            mesa.decir("SISTEMA", f"Error al debatir {s[:-4]}: {str(e)[:160]}", s, "alerta")

    # 6) Curva de la cartera frente a mantener BTC, tarjetas y estado
    valor = ejecucion.valor_cartera(estado, precios)
    punto = dict(t=iso(t), valor=round(valor, 2),
                 btc=round(config.SALDO_INICIAL * precios["BTCUSDT"] / estado["btc_inicio"], 2))
    if fut:
        fut["valor"] = round(ejecucion.valor_futuros(fut, precios), 2)
        fut["precios_pos"] = {s: precios.get(s) for s in fut["posiciones"]}
        punto["futuros"] = fut["valor"]
    alm.anadir("curva", [punto])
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
    estado["btc_valor"] = punto["btc"]
    _sombra(estado, "cierre", precios=precios, t_ms=t, valor_spot_mesa=valor,
            valor_fut_mesa=fut["valor"] if fut else config.SALDO_INICIAL)
    _donchian10(estado, datos, t, univ)
    _avisar(alm, mesa, estado, t)
    alm.anadir("chat", mesa.chat)
    alm.actualizar_agentes(mesa.filas_agentes())
    alm.guardar_estado(estado)
    if fut:
        print(f"Futuros: {fut['valor']:.2f} USDT, {len(fut['posiciones'])} posiciones")
    print(f"Ciclo {estado['ciclos']}: cartera {valor:.2f} USDT, {len(estado['posiciones'])} posiciones, "
          f"{debates} debates, gasto IA {estado['gasto_ia']['total_usd']:.3f} $")
    return estado


def _debatir(alm, mesa, ia, estado, c, datos, precios, t, btc_txt, mercado_ok, observacion, motivo,
             lado="largo", puede_spot=True, puede_fut=False):
    """Debate de una candidata. Devuelve 1 si llegó a debate (cuenta para el cupo) o 0."""
    s = c["simbolo"]
    plan = charts.plan(datos[s], lado)
    mesa.decir("CHARTS", charts.mensaje(s, plan), s, "ok" if plan["valido"] else "descarta")
    ok, mot = riesgo.prefiltro(estado, s, plan, t)
    if not ok:
        mesa.decir("RIESGO", f"Descarto {s[:-4]}: {mot}.", s, "veto")
        return 0
    # la sombra «sin IA» entra en todo lo que pasa el prefiltro, sin esperar al debate
    ent_sombra = _sombra(estado, "entrar", simbolo=s, plan=plan, precios=precios, t_ms=t, lado=lado,
                         mercado_ok=mercado_ok, motivo_scout=c.get("motivo", ""))
    con_ia = ia.disponible()
    if con_ia and not ia.cupo_disponible(datetime.fromtimestamp(t / 1000, tz=timezone.utc)):
        if ia.debates_hoy() >= config.MAX_DEBATES_DIA:
            txt = f"{s[:-4]} pasaría a debate, pero el cupo de {config.MAX_DEBATES_DIA} debates con IA de hoy está agotado."
        else:
            txt = (f"{s[:-4]} pasaría a debate, pero los debates con IA se reparten a lo largo del día "
                   f"(1 cada {config.HORAS_POR_DEBATE} h): toca esperar al siguiente tramo.")
        mesa.decir("RIESGO", txt, s, "en espera")
        if ent_sombra:
            ent_sombra["jefe"] = "SIN DEBATE"
        return 0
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
    if ent_sombra:
        ent_sombra["jefe"] = j["decision"]
    if con_ia:
        _contar_rechazo(mesa, estado, t, j["decision"] in ("COMPRAR", "VENDER"))
    horas = config.ESPERA_TRAS_ESPERAR_H if j["decision"] == "ESPERAR" else config.ESPERA_TRAS_DEBATE_H
    estado.setdefault("enfriamiento", {})[s] = t + horas * 3_600_000

    prop = dict(t=iso(t), t_ms=t, simbolo=s, lado=lado, observacion=observacion, entrada=plan["entrada"], stop=plan["stop"], objetivo=plan["objetivo"],
                rr=plan["rr"], motivo_scout=c["motivo"], tecnico=plan["tec"], news=n, sentimiento=se,
                esceptico=es, jefe=j, modo_ia=con_ia, ejecutada=False)
    try:
        filas = alm.anadir("propuestas", [prop])
        pid = filas[0]["id"] if filas else None
    except Exception as e:  # sin registro de la propuesta se puede seguir operando
        pid = None
        mesa.decir("SISTEMA", f"No pude guardar la propuesta de {s[:-4]}: {str(e)[:120]}", s, "alerta")

    entra = j["decision"] in ("COMPRAR", "VENDER")
    if entra and observacion:
        mesa.decir("RIESGO", f"{s[:-4]}: el JEFE entraría, pero estamos en observación ({motivo}). Solo se apunta.", s, "veto")
    elif entra:
        ejecutada = False
        if lado == "largo" and puede_spot:  # cartera de spot
            valor = ejecucion.valor_cartera(estado, precios)
            puede2, mot2 = riesgo.puede_abrir(estado, valor, mercado_ok)
            tam, veto = riesgo.dimensionar(plan, valor, estado["saldo"]) if puede2 else (None, mot2)
            if tam:
                mesa.decir("RIESGO", f"{s[:-4]} (spot): OK. Arriesgo {tam['riesgo_usd']:.2f} USDT hasta el stop "
                                     f"({tam['riesgo_usd'] / valor:.1%} del capital; posición {tam['peso']:.0%}).", s, "ok")
                mesa.decir("EJECUCIÓN", ejecucion.comprar(estado, s, plan, tam, t, pid), s, "compró")
                ejecutada = True
            else:
                mesa.decir("RIESGO", f"Veto a {s[:-4]} en spot: {veto}.", s, "veto")
        fut = estado.get("futuros")
        if fut and puede_fut:  # cartera de futuros
            vf = ejecucion.valor_futuros(fut, precios)
            puede3, mot3 = riesgo.puede_abrir_futuros(fut, vf, lado, mercado_ok)
            tam, veto = riesgo.dimensionar_futuros(plan, vf, fut["saldo"]) if puede3 else (None, mot3)
            if tam:
                mesa.decir("RIESGO", f"{s[:-4]} (futuros x{config.APALANCAMIENTO}): OK. Arriesgo {tam['riesgo_usd']:.2f} USDT "
                                     f"hasta el stop ({tam['riesgo_usd'] / vf:.1%}); garantía {tam['margen']:.0f} USDT; "
                                     f"liquidación a {tam['liquidacion']:.6g}, más allá del stop.", s, "ok")
                mesa.decir("EJECUCIÓN", ejecucion.abrir_futuros(fut, s, plan, tam, t, pid), s, "compró")
                ejecutada = True
            else:
                mesa.decir("RIESGO", f"Veto a {s[:-4]} en futuros: {veto}.", s, "veto")
        if ejecutada:
            alm.guardar_estado(estado)
            if pid is not None:
                alm.actualizar_propuesta(pid, dict(ejecutada=True))
    return 1


def _contar_rechazo(mesa, estado, t, entra):
    """Alarma: si la IA rechaza casi todo en un día, la mesa no está midiendo nada. Avisa una vez al día en el chat."""
    dia = datetime.fromtimestamp(t / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
    r = estado.get("rechazo_ia")
    if not r or r.get("dia") != dia:
        r = estado["rechazo_ia"] = dict(dia=dia, debates=0, entra=0, avisado=False)
    r["debates"] += 1
    r["entra"] += 1 if entra else 0
    rechazo = 1 - r["entra"] / r["debates"]
    if r["debates"] >= config.ALARMA_RECHAZO_MIN and rechazo >= config.ALARMA_RECHAZO_PCT and not r["avisado"]:
        r["avisado"] = True
        mesa.decir("SISTEMA", f"Alarma: hoy la IA ha rechazado {r['debates'] - r['entra']} de {r['debates']} propuestas "
                              f"({rechazo:.0%}). Un filtro que lo rechaza casi todo no aporta: revisar las instrucciones.",
                   estado="alerta")


def _sombra(estado, que, **kw):
    """Cartera sombra «sin IA» (mesa/sombra.py). Un fallo se apunta en estado.sombra.error y la mesa sigue."""
    if not config.SOMBRA_ACTIVA:
        return None
    try:
        if estado.get("sombra") and que == "vigilar":  # el error se ve hasta el ciclo siguiente
            estado["sombra"].pop("error", None)
        r = getattr(sombra, que)(estado, **kw)
        return r
    except Exception as e:
        print(f"sombra ({que}): error (la mesa sigue): {e}")
        if estado.get("sombra") is not None:
            estado["sombra"]["error"] = f"{iso(kw.get('t_ms') or mercado.ahora_ms())[:16]} {que}: {str(e)[:160]}"
        return None


def _donchian10(estado, datos, t, univ):
    """Cartera aparte donchian10 (sin IA). No habla en el chat de la mesa ni toca sus carteras.
    Un fallo aquí se apunta y la mesa sigue."""
    if not config.DONCHIAN10_ACTIVO:
        return
    try:
        donchian.ciclo(estado, datos, t, univ)
        estado.get("donchian10", {}).pop("error", None)
    except Exception as e:
        print(f"donchian10: error (la mesa sigue): {e}")
        if "donchian10" in estado:
            estado["donchian10"]["error"] = f"{iso(t)[:16]} {str(e)[:160]}"


def _avisar(alm, mesa, estado, t):
    """Avisos al móvil: operaciones de este ciclo y, a partir de las 23:00 (hora de Madrid), el resumen del día."""
    if not avisos.activos():
        return
    try:
        if mesa.avisos:
            avisos.enviar("\n\n".join(mesa.avisos))
        local = datetime.fromtimestamp(t / 1000, tz=ZoneInfo("Europe/Madrid"))
        hoy = local.strftime("%Y-%m-%d")
        if local.hour >= 23 and estado.get("ultimo_resumen") != hoy:
            inicio = local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).isoformat()
            ops = [o for o in alm.tabla("operaciones") if str(o.get("salida_t", "")) >= inicio[:19]]
            props = [p for p in alm.tabla("propuestas") if str(p.get("t", "")) >= inicio[:19]]
            if avisos.enviar(avisos.resumen_dia(estado, ops, props)):
                estado["ultimo_resumen"] = hoy
    except Exception as e:  # un aviso nunca debe parar la mesa
        print(f"Aviso no enviado: {e}")


if __name__ == "__main__":
    inicio = time.time()
    print("Clave Supabase:", config.diagnostico_clave(config.SUPABASE_SECRET_KEY))
    print("Clave IA:", config.IA_PROVEEDOR, config.diagnostico_clave(config.XAI_API_KEY or config.ANTHROPIC_API_KEY))
    ejecutar()
    print(f"Hecho en {time.time() - inicio:.1f} s")
    sys.exit(0)
