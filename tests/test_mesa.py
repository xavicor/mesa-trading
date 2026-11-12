"""Pruebas de la mesa. Ejecutar con:  python -m unittest -v"""
import json, os, tempfile, unittest
from unittest import mock

from mesa import config, evaluador, ia as ia_mod
from mesa.agentes import charts, ejecucion, esceptico, jefe, riesgo, scout
from mesa.almacen import AlmacenLocal
from mesa import ciclo

config.DONCHIAN10_ACTIVO = False  # la cartera aparte tiene sus pruebas (test_donchian.py) y usaría la red

SIN_FILTRO_TARDE = dict(RSI_MAX_LARGO=101, RSI_MIN_CORTO=-1, ESTIRAMIENTO_MAX_ATR=1e9)


def sin_filtro_tarde():
    return mock.patch.multiple(config, **SIN_FILTRO_TARDE)


def scout_fijo(simbolo):
    """SCOUT simulado que siempre propone `simbolo` en el lado pedido."""
    def _buscar(datos, lado="largo"):
        if simbolo not in datos:
            return []
        return [dict(simbolo=simbolo, lado=lado, motivo="prueba", puntos=1, **scout.medir(datos[simbolo]))]
    return mock.patch("mesa.agentes.scout.buscar", side_effect=_buscar)

H = 900_000  # 15 min en ms


def serie(n, inicio=100.0, paso=0.0, vol=1000.0, t0=1_700_000_000_000):
    """Velas sintéticas: [t, o, h, l, c, vol]."""
    out, p = [], inicio
    for i in range(n):
        o = p; c = p + paso
        out.append([t0 + i * H, o, max(o, c) * 1.002, min(o, c) * 0.998, c, vol])
        p = c
    return out


class TestIndicadoresYCharts(unittest.TestCase):
    def test_plan_coherente(self):
        v = serie(300, 100, 0.05)
        p = charts.plan(v)
        self.assertLess(p["stop"], p["entrada"])
        self.assertGreater(p["objetivo"], p["entrada"])
        self.assertGreaterEqual(p["rr"], 1.5)
        a = p["tec"]["atr"]
        self.assertGreaterEqual(p["entrada"] - p["stop"], config.STOP_MIN_ATR * a - 1e-9)
        self.assertGreaterEqual((p["entrada"] - p["stop"]) / p["entrada"], config.STOP_MIN_PCT - 1e-9)


DATOS = os.path.join(os.path.dirname(__file__), "datos")


def real(nombre):
    with open(os.path.join(DATOS, nombre + ".json")) as f:
        return json.load(f)


class TestScout(unittest.TestCase):
    """Casos reales de Binance (oct-nov 2026) guardados en tests/datos."""

    def test_retroceso_y_ruptura_en_los_dos_sentidos(self):
        for tipo, texto in (("retroceso", "retroceso a su media"), ("rompe", "rompe un rango")):
            for lado in ("largo", "corto"):
                motivos = scout.senales(real(f"{tipo}_{lado}"), lado)
                self.assertTrue(any(m.startswith(texto) for m in motivos), (tipo, lado, motivos))

    def test_sin_senal(self):
        v = real("nada_largo")
        self.assertEqual(scout.senales(v, "largo"), [])
        self.assertEqual(scout.senales(v, "corto"), [])

    def test_no_se_contradice(self):
        # una señal de largo no puede ser a la vez señal de corto (exige tendencia en su sentido)
        self.assertEqual(scout.senales(real("retroceso_largo"), "corto"), [])
        self.assertEqual(scout.senales(real("retroceso_corto"), "largo"), [])

    def test_buscar_devuelve_candidata_con_lado(self):
        c = scout.buscar({"AAVEUSDT": real("retroceso_corto")}, "corto")
        self.assertEqual(len(c), 1)
        self.assertEqual(c[0]["lado"], "corto")
        self.assertIn("retroceso", c[0]["motivo"])


class TestRiesgo(unittest.TestCase):
    def test_tamano_arriesga_1_por_ciento(self):
        plan = dict(entrada=100.0, stop=95.0)
        tam, _ = riesgo.dimensionar(plan, 1000, 1000)
        self.assertAlmostEqual(tam["riesgo_usd"], 10, delta=0.2)   # 1 % de 1000
        self.assertLessEqual(tam["peso"], config.PESO_MAX + 0.001)

    def test_tope_25_por_ciento(self):
        tam, _ = riesgo.dimensionar(dict(entrada=100.0, stop=99.9), 1000, 1000)
        self.assertLessEqual(tam["coste"], 1000 * config.PESO_MAX * (1 + config.COMISION) + 0.01)

    def test_perdida_diaria_pausa(self):
        e = dict(posiciones={}, valor_inicio_dia=1000, pausa_dia=False)
        ok, _ = riesgo.puede_abrir(e, 960, True)
        self.assertFalse(ok)
        self.assertTrue(e["pausa_dia"])

    def test_mercado_bajista_bloquea(self):
        ok, _ = riesgo.puede_abrir(dict(posiciones={}, valor_inicio_dia=1000), 1000, False)
        self.assertFalse(ok)


class TestEjecucion(unittest.TestCase):
    def nueva(self):
        e = dict(saldo=1000.0, posiciones={})
        plan = dict(entrada=100.0, stop=95.0, objetivo=110.0)
        tam, _ = riesgo.dimensionar(plan, 1000, 1000)
        ejecucion.comprar(e, "XUSDT", plan, tam, 0)
        return e

    def test_stop_con_costes(self):
        e = self.nueva()
        ops = ejecucion.vigilar(e, {"XUSDT": [[0, 100, 101, 94, 96, 1]]})
        self.assertEqual(ops[0]["motivo"], "stop")
        self.assertLess(ops[0]["resultado"], -9.9)   # algo más de 1R por comisiones
        self.assertGreater(ops[0]["resultado"], -11.5)
        self.assertEqual(e["posiciones"], {})

    def test_objetivo(self):
        e = self.nueva()
        ops = ejecucion.vigilar(e, {"XUSDT": [[0, 100, 111, 99, 110, 1]]})
        self.assertEqual(ops[0]["motivo"], "objetivo")
        self.assertGreater(ops[0]["r"], 1.8)

    def test_misma_vela_stop_y_objetivo_supone_lo_peor(self):
        e = self.nueva()
        ops = ejecucion.vigilar(e, {"XUSDT": [[0, 100, 112, 90, 100, 1]]})
        self.assertTrue(ops[0]["motivo"].startswith("stop"))

    def test_breakeven(self):
        e = self.nueva()
        ejecucion.vigilar(e, {"XUSDT": [[0, 100, 105.5, 99, 105, 1]]})  # toca +1R
        self.assertGreaterEqual(e["posiciones"]["XUSDT"]["stop"], 100)
        ops = ejecucion.vigilar(e, {"XUSDT": [[H, 105, 105, 99, 99.5, 1]]})
        self.assertEqual(ops[0]["motivo"], "stop en break-even")
        self.assertGreater(ops[0]["resultado"], -0.5)

    def test_salida_por_tiempo(self):
        e = self.nueva()
        velas = [[i * H, 100, 101, 99, 100, 1] for i in range(config.MAX_HORAS_POSICION * 4 + 2)]
        ops = ejecucion.vigilar(e, {"XUSDT": velas})
        self.assertTrue(ops[0]["motivo"].startswith("tiempo"))

    def test_hueco_bajo_stop(self):
        e = self.nueva()
        ops = ejecucion.vigilar(e, {"XUSDT": [[0, 90, 91, 89, 90, 1]]})
        self.assertEqual(ops[0]["motivo"], "stop (hueco)")
        self.assertLess(ops[0]["salida"], 90.01)


class TestEvaluador(unittest.TestCase):
    def test_r_neto(self):
        # entrada 100, stop 98 (riesgo 2): costes 0,3 % de 100 = 0,3 -> 0,15R
        p = dict(entrada=100, stop=98, r=2.0, resultado="GANA")
        self.assertAlmostEqual(evaluador.r_neto(p), 1.85)
        self.assertIsNone(evaluador.r_neto(dict(entrada=100, stop=98, r=None, resultado=None)))
        res = evaluador.resumen([p, dict(entrada=100, stop=102, r=-1.0, resultado="PIERDE", lado="corto")])
        self.assertEqual(res["R"], dict(n=2, bruto=0.5, neto=0.35))

    def test_resultados(self):
        p = dict(t_ms=0, entrada=100, stop=95, objetivo=110)
        self.assertEqual(evaluador.evaluar(p, [[0, 100, 111, 99, 110, 1]])["resultado"], "GANA")
        self.assertEqual(evaluador.evaluar(p, [[0, 100, 101, 94, 96, 1]])["resultado"], "PIERDE")
        self.assertIsNone(evaluador.evaluar(p, [[0, 100, 101, 99, 100, 1]]))

    def test_acierto_esceptico(self):
        p = dict(resultado="PIERDE", esceptico=dict(veredicto="PASA"), jefe=dict(decision="COMPRAR"))
        self.assertTrue(evaluador.acierto("ESCÉPTICO", p))
        self.assertFalse(evaluador.acierto("JEFE", p))


class TestIA(unittest.TestCase):
    def test_extraer_json(self):
        self.assertEqual(ia_mod.extraer_json('Claro: ```json\n{"a": {"b": 1}}\n``` fin')["a"]["b"], 1)
        self.assertIsNone(ia_mod.extraer_json("nada"))

    def test_presupuesto(self):
        e = {}
        with mock.patch.object(config, "IA_PROVEEDOR", "xai"):
            i = ia_mod.IA(e)
            self.assertTrue(i.disponible())
            e["gasto_ia"]["total_usd"] = config.PRESUPUESTO_IA_USD
            self.assertFalse(i.disponible())

    def test_respuesta_xai(self):
        falsa = {"output": [{"type": "x_search_call"}, {"type": "web_search_call"},
                            {"type": "message", "content": [{"type": "output_text", "text": '{"puntuacion": 1, "resumen": "ok"}'}]}],
                 "usage": {"input_tokens": 1000, "output_tokens": 100}}
        with mock.patch.object(config, "IA_PROVEEDOR", "xai"), mock.patch.object(ia_mod, "_post", return_value=falsa):
            i = ia_mod.IA({})
            d, coste = ia_mod.preguntar_json(i, "s", "u", buscar="web+x")
        self.assertEqual(d["puntuacion"], 1)
        self.assertGreater(coste, 0.05)  # 1 web + 10 posts de X supuestos + tokens
        self.assertAlmostEqual(i.gasto["total_usd"], coste, places=4)

    def test_error_no_rompe(self):
        with mock.patch.object(config, "IA_PROVEEDOR", "xai"), \
             mock.patch.object(ia_mod, "_post", side_effect=RuntimeError("IA HTTP 401: mala clave")):
            d, coste = ia_mod.preguntar_json(ia_mod.IA({}), "s", "u")
        self.assertIn("error", d)


class TestCicloCompleto(unittest.TestCase):
    """Dos ciclos con datos inventados: BTC alcista, una candidata clara, compra y luego objetivo."""

    def datos(self, extra_velas=0, objetivo_tocado=False):
        btc = serie(300 + extra_velas, 60000, 20)
        x = serie(300 + extra_velas, 10, 0.0)
        for k in range(296, 300):  # ruptura con volumen en la hora 300
            x[k][1] = x[k - 1][4]; x[k][4] = x[k][1] * 1.01; x[k][2] = x[k][4] * 1.001
            x[k][3] = x[k][1] * 0.999; x[k][5] = 20_000
        for k in range(300, 300 + extra_velas):
            base = x[299][4]
            x[k] = [x[k][0], base, base * (1.2 if objetivo_tocado else 1.001), base * 0.999, base, 1000]
        return {"BTCUSDT": btc, "XUSDT": x}

    def test_dos_ciclos(self):
        comprar = dict(decision="COMPRAR", confianza=80, frase="prueba", modo="reglas")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "IA_PROVEEDOR", "ninguna"), \
             mock.patch.object(jefe, "decidir", return_value=comprar), sin_filtro_tarde(), scout_fijo("XUSDT"):
            alm = AlmacenLocal(d)
            datos = self.datos()
            t = datos["BTCUSDT"][-1][0] + H
            e = ciclo.ejecutar(alm, datos, ["XUSDT"], t)
            props = alm.tabla("propuestas")
            self.assertEqual(len(props), 1)
            chat = [c["agente"] for c in alm.tabla("chat")]
            for a in ("SCOUT", "CHARTS", "NEWS", "SENTIMIENTO", "ESCÉPTICO", "JEFE"):
                self.assertIn(a, chat)
            if True:
                self.assertTrue(alm.tabla("propuestas")[0]["ejecutada"])
                self.assertIn("XUSDT", e["posiciones"])
                datos2 = self.datos(extra_velas=4, objetivo_tocado=True)
                e2 = ciclo.ejecutar(alm, datos2, ["XUSDT"], datos2["BTCUSDT"][-1][0] + H)
                ops = alm.tabla("operaciones")
                self.assertEqual(len(ops), 2)  # una en spot y otra en futuros
                self.assertEqual({o["motivo"] for o in ops}, {"objetivo"})
                self.assertEqual({o["cartera"] for o in ops}, {"spot", "futuros"})
                self.assertGreater(e2["valor"], 1000)
                self.assertGreater(e2["futuros"]["valor"], 1000)
            self.assertEqual(len(alm.tabla("agentes")), 8)
            self.assertGreaterEqual(len(alm.tabla("curva")), 1)

class PruebaAccionesTokenizadas(unittest.TestCase):
    def test_excluye_acciones_cortas_y_deja_criptos_en_b(self):
        from mesa.mercado import es_accion_tokenizada
        pares = {"QQQBUSDT", "AMDBUSDT", "ARBUSDT", "ARBBTC", "SHIBUSDT", "SHIBTRY", "CKBUSDT", "CKBUSDC", "BTCUSDT"}
        self.assertTrue(es_accion_tokenizada("QQQB", pares))
        self.assertTrue(es_accion_tokenizada("AMDB", pares))
        for b in ("ARB", "SHIB", "CKB", "BTC"):
            self.assertFalse(es_accion_tokenizada(b, pares))


if __name__ == "__main__":
    unittest.main()


class TestObservacion(unittest.TestCase):
    def test_btc_bajista_spot_no_compra_y_futuros_va_en_corto(self):
        btc = serie(300, 60000, -20)  # BTC bajando
        y = serie(300, 10, -0.004)    # moneda en tendencia bajista...
        for k in range(296, 300):     # ...que se desploma con volumen en la última hora
            y[k][1] = y[k - 1][4]; y[k][4] = y[k][1] * 0.99; y[k][3] = y[k][4] * 0.999
            y[k][2] = y[k][1] * 1.001; y[k][5] = 20_000
        datos = {"BTCUSDT": btc, "YUSDT": y}
        vender = dict(decision="VENDER", confianza=80, frase="prueba", modo="reglas")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "IA_PROVEEDOR", "ninguna"), \
             mock.patch.object(jefe, "decidir", return_value=vender), sin_filtro_tarde(), scout_fijo("YUSDT"), \
             mock.patch("mesa.mercado.financiacion", return_value=0.0001):
            alm = AlmacenLocal(d)
            e = ciclo.ejecutar(alm, datos, ["YUSDT"], btc[-1][0] + H)
            props = alm.tabla("propuestas")
            self.assertEqual(len(props), 1)
            self.assertEqual(props[0]["lado"], "corto")
            self.assertEqual(e["posiciones"], {})                      # spot no va en corto
            self.assertEqual(e["futuros"]["posiciones"]["YUSDT"]["lado"], "corto")
            self.assertTrue(props[0]["ejecutada"])


class TestFuturos(unittest.TestCase):
    def abrir(self, lado):
        fut = ejecucion.nueva_cartera_futuros()
        plan = dict(lado=lado, entrada=100.0, stop=95.0 if lado == "largo" else 105.0,
                    objetivo=110.0 if lado == "largo" else 90.0)
        tam, _ = riesgo.dimensionar_futuros(plan, 1000, 1000)
        ejecucion.abrir_futuros(fut, "XUSDT", plan, tam, 0)
        return fut, tam

    def test_tamano_y_garantia(self):
        fut, tam = self.abrir("largo")
        self.assertAlmostEqual(tam["riesgo_usd"], 10, delta=0.2)          # 1 % del capital
        self.assertAlmostEqual(tam["margen"], tam["nocional"] / config.APALANCAMIENTO, places=6)
        self.assertLess(tam["liquidacion"], 95)                          # liquidación más allá del stop
        self.assertAlmostEqual(ejecucion.valor_futuros(fut, {"XUSDT": 100.0}), 1000 - tam["comision"]
                               + tam["cantidad"] * (100 - tam["precio"]), places=4)

    def test_corto_gana_si_baja(self):
        fut, tam = self.abrir("corto")
        ops = ejecucion.vigilar_futuros(fut, {"XUSDT": [[0, 100, 101, 89, 90, 1]]})
        self.assertEqual(ops[0]["motivo"], "objetivo")
        self.assertGreater(ops[0]["resultado"], 15)
        self.assertGreater(fut["saldo"], 1000)

    def test_corto_stop_si_sube(self):
        fut, tam = self.abrir("corto")
        ops = ejecucion.vigilar_futuros(fut, {"XUSDT": [[0, 100, 106, 99, 104, 1]]})
        self.assertEqual(ops[0]["motivo"], "stop")
        self.assertAlmostEqual(ops[0]["resultado"], -10.6, delta=0.8)  # ~1R más costes

    def test_liquidacion_con_hueco(self):
        fut, tam = self.abrir("largo")
        ops = ejecucion.vigilar_futuros(fut, {"XUSDT": [[0, 70, 71, 69, 70, 1]]})  # abre un 30 % abajo
        self.assertEqual(ops[0]["motivo"], "LIQUIDACIÓN")
        self.assertAlmostEqual(ops[0]["resultado"], -(tam["margen"] + tam["comision"]), places=2)

    def test_financiacion_cada_8_horas(self):
        fut, tam = self.abrir("largo")
        velas = [[i * H, 100, 100.5, 99.5, 100, 1] for i in range(33)]  # 8 h y cuarto, sin tocar nada
        ejecucion.vigilar_futuros(fut, {"XUSDT": velas}, {"XUSDT": 0.0001})
        pagado = fut["posiciones"]["XUSDT"]["financiacion"]
        self.assertAlmostEqual(pagado, tam["cantidad"] * 100 * 0.0001, places=6)  # un pago (el largo paga)

    def test_evaluador_corto(self):
        p = dict(t_ms=0, entrada=100, stop=105, objetivo=90, lado="corto")
        self.assertEqual(evaluador.evaluar(p, [[0, 100, 101, 89, 90, 1]])["resultado"], "GANA")
        self.assertEqual(evaluador.evaluar(p, [[0, 100, 106, 99, 104, 1]])["resultado"], "PIERDE")
        self.assertTrue(evaluador.acierto("NEWS", dict(resultado="GANA", lado="corto", news=dict(puntuacion=-1))))
        self.assertTrue(evaluador.acierto("JEFE", dict(resultado="GANA", jefe=dict(decision="VENDER"))))

    def test_scout_corto_detecta_temprano(self):
        v = real("retroceso_corto")
        c = scout.buscar({"XUSDT": v}, "corto")
        plan = charts.plan(v, "corto")
        ok, mot = riesgo.prefiltro(dict(posiciones={}, enfriamiento={}), "XUSDT", plan, 0)
        self.assertEqual(len(c), 1)
        self.assertNotIn("demasiado tarde", mot)  # la señal temprana no llega tarde


class TestRobustez(unittest.TestCase):
    def test_fallo_en_un_debate_no_para_el_ciclo(self):
        datos = TestCicloCompleto().datos()
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "IA_PROVEEDOR", "ninguna"), \
             mock.patch("mesa.agentes.news.analizar", side_effect=RuntimeError("caída de prueba")), sin_filtro_tarde(), \
             scout_fijo("XUSDT"):
            alm = AlmacenLocal(d)
            e = ciclo.ejecutar(alm, datos, ["XUSDT"], datos["BTCUSDT"][-1][0] + H)
            agentes = [c["agente"] for c in alm.tabla("chat")]
            self.assertIn("SISTEMA", agentes)
            self.assertEqual(e["ciclos"], 1)           # el ciclo terminó y guardó el estado
            self.assertEqual(len(alm.tabla("curva")), 1)

    def test_moneda_bajista_no_se_compra(self):
        e = dict(posiciones={}, enfriamiento={})
        plan = dict(valido=True, rr=2.0, tec=dict(tendencia="bajista", sobre_ema200=False))
        ok, mot = riesgo.prefiltro(e, "XUSDT", plan, 0)
        self.assertFalse(ok)
        self.assertIn("tendencia", mot)


class TestDosRelojes(unittest.TestCase):
    def test_misma_vela_no_repite(self):
        datos = TestCicloCompleto().datos()
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "IA_PROVEEDOR", "ninguna"):
            alm = AlmacenLocal(d)
            t = datos["BTCUSDT"][-1][0] + H
            ciclo.ejecutar(alm, datos, ["XUSDT"], t)
            n = len(alm.tabla("chat"))
            e = ciclo.ejecutar(alm, datos, ["XUSDT"], t + 60_000)
            self.assertEqual(len(alm.tabla("chat")), n)
            self.assertEqual(e["ciclos"], 1)



class TestFiltroTarde(unittest.TestCase):
    def plan(self, lado, rsi, dist):
        return dict(valido=True, lado=lado, rr=2.0, tec=dict(tendencia="alcista" if lado == "largo" else "bajista",
                    sobre_ema200=lado == "largo", rsi=rsi, dist_ema50_atr=dist))

    def test_sobrecompra_y_sobreventa(self):
        e = dict(posiciones={}, enfriamiento={})
        self.assertFalse(riesgo.prefiltro(e, "X", self.plan("largo", 78, 2), 0)[0])
        self.assertFalse(riesgo.prefiltro(e, "X", self.plan("corto", 22, -2), 0)[0])
        self.assertFalse(riesgo.prefiltro(e, "X", self.plan("corto", 40, -4.2), 0)[0])
        self.assertTrue(riesgo.prefiltro(e, "X", self.plan("largo", 62, 2.5), 0)[0])
        self.assertTrue(riesgo.prefiltro(e, "X", self.plan("corto", 36, -3.0), 0)[0])


class TestRepartoCupo(unittest.TestCase):
    def test_un_debate_cada_2_horas(self):
        from datetime import datetime, timezone
        with mock.patch.object(config, "IA_PROVEEDOR", "xai"):
            i = ia_mod.IA({})
            hoy = datetime.now(timezone.utc).replace(hour=1)
            self.assertTrue(i.cupo_disponible(hoy))
            i.contar_debate()
            self.assertFalse(i.cupo_disponible(hoy))                 # a la 01 h ya se usó el de 00-02 h
            self.assertTrue(i.cupo_disponible(hoy.replace(hour=2)))  # a las 02 h ya hay otro
            for _ in range(10):
                i.contar_debate()
            self.assertTrue(i.cupo_disponible(hoy.replace(hour=23)))   # 11 usados: a las 23 h aún queda el 12.º
            i.contar_debate()
            self.assertFalse(i.cupo_disponible(hoy.replace(hour=23)))  # 12 en el día: no hay más


class TestReinicioCupo(unittest.TestCase):
    def test_reinicia_solo_una_vez_y_sin_tocar_el_gasto(self):
        datos = TestCicloCompleto().datos()
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "IA_PROVEEDOR", "ninguna"), \
             mock.patch.object(config, "REINICIOS_CUPO", {"2020-01-01": "prueba"}):
            alm = AlmacenLocal(d)
            alm.guardar_estado(dict(ciclo.estado_inicial(0, 60000), gasto_ia=dict(total_usd=0.59, llamadas=32,
                                    debates_dia={"2020-01-01": 8})))
            t = datos["BTCUSDT"][-1][0] + H
            e = ciclo.ejecutar(alm, datos, ["XUSDT"], t)
            self.assertEqual(e["gasto_ia"]["debates_dia"]["2020-01-01"], 0)
            self.assertEqual(e["gasto_ia"]["total_usd"], 0.59)
            e["gasto_ia"]["debates_dia"]["2020-01-01"] = 3
            alm.guardar_estado(e)
            datos2 = TestCicloCompleto().datos(extra_velas=1)
            e2 = ciclo.ejecutar(alm, datos2, ["XUSDT"], datos2["BTCUSDT"][-1][0] + H)
            self.assertEqual(e2["gasto_ia"]["debates_dia"]["2020-01-01"], 3)  # no se repite


class TestAvisos(unittest.TestCase):
    def test_avisa_al_abrir_y_resumen_nocturno_una_vez(self):
        from mesa import avisos
        enviados = []
        datos = TestCicloCompleto().datos()
        comprar = dict(decision="COMPRAR", confianza=80, frase="prueba", modo="reglas")
        t = datos["BTCUSDT"][-1][0] + H
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "IA_PROVEEDOR", "ninguna"), \
             mock.patch.object(jefe, "decidir", return_value=comprar), sin_filtro_tarde(), scout_fijo("XUSDT"), \
             mock.patch.object(avisos, "activos", return_value=True), \
             mock.patch.object(avisos, "enviar", side_effect=lambda x: enviados.append(x) or True):
            alm = AlmacenLocal(d)
            ciclo.ejecutar(alm, datos, ["XUSDT"], t)
        self.assertTrue(any("🟢" in e and "XUSDT"[:-4] in e for e in enviados))

    def test_sin_configurar_no_hace_nada(self):
        from mesa import avisos
        with mock.patch.object(avisos, "TELEFONO", ""), mock.patch.object(avisos, "APIKEY", ""):
            self.assertFalse(avisos.enviar("hola"))



class TestInstruccionesV2(unittest.TestCase):
    """Ajuste del 11/11/2026: la IA v1 rechazó 27 de 27 propuestas."""

    def test_prompts_sin_sesgo_a_pasar(self):
        from mesa.agentes import esceptico, jefe
        self.assertNotIn("buena decisión", jefe.SISTEMA)
        self.assertNotIn("la mayoría de rupturas fallan", jefe.SISTEMA)
        for txt in (jefe.SISTEMA, esceptico.SISTEMA):
            self.assertIn("4 de cada 10", txt)
            self.assertIn("NO son motivos para frenar", txt)
        self.assertIn("preocupacion", esceptico.SISTEMA)

    def _ia_falsa(self, respuesta):
        class IAFalsa:
            def disponible(self):
                return True
        return IAFalsa(), respuesta

    def test_esceptico_y_jefe_guardan_version_y_preocupacion(self):
        from mesa.agentes import esceptico, jefe
        cand = dict(simbolo="ARBUSDT", cambio_1h=-0.01, cambio_4h=-0.03, cambio_24h=-0.05, vol_ratio=2.0, motivo="prueba")
        plan = dict(lado="corto", entrada=1.0, stop=1.02, objetivo=0.96, rr=2.0,
                    tec=dict(rsi=45, dist_ema50_atr=-1.0, tendencia="bajista", mecha_sup=0.1, mecha_inf=0.1))
        nota = dict(resumen="nada", puntuacion=0)
        ia = self._ia_falsa(None)[0]
        with mock.patch.object(esceptico, "preguntar_json",
                               return_value=({"veredicto": "entra", "preocupacion": 30, "motivos": ["menor"], "mensaje": "ok"}, 0.001)):
            es = esceptico.analizar(ia, cand, plan, nota, nota, "")
        self.assertEqual((es["veredicto"], es["preocupacion"], es["version"]), ("ENTRA", 30, 2))
        self.assertIn("preocupación 30/100", esceptico.mensaje("ARBUSDT", es))
        with mock.patch.object(jefe, "preguntar_json",
                               return_value=({"decision": "VENDER", "confianza": 50, "frase": "plan válido"}, 0.001)) as m:
            j = jefe.decidir(ia, cand, plan, nota, nota, es, "")
        self.assertEqual((j["decision"], j["version"]), ("VENDER", 2))
        self.assertIn("preocupación 30/100", m.call_args[0][2])

    def test_alarma_rechazo_una_vez_al_dia(self):
        from mesa import ciclo

        class Mesa:
            def __init__(self):
                self.msgs = []

            def decir(self, agente, texto, simbolo=None, estado="activo"):
                self.msgs.append((agente, texto))
        mesa, estado, t = Mesa(), {}, 1794355200000
        for _ in range(5):
            ciclo._contar_rechazo(mesa, estado, t, False)
        self.assertEqual(mesa.msgs, [])                      # menos de 6 debates: no juzga
        ciclo._contar_rechazo(mesa, estado, t, False)
        self.assertEqual(len(mesa.msgs), 1)
        self.assertIn("6 de 6", mesa.msgs[0][1])
        ciclo._contar_rechazo(mesa, estado, t, False)
        self.assertEqual(len(mesa.msgs), 1)                  # solo una vez al día
        ciclo._contar_rechazo(mesa, estado, t + 86_400_000, True)
        self.assertEqual(estado["rechazo_ia"]["debates"], 1) # día nuevo, contador nuevo

    def test_sin_alarma_si_entra_lo_suficiente(self):
        from mesa import ciclo

        class Mesa:
            msgs = []

            def decir(self, *a, **k):
                self.msgs.append(a)
        mesa, estado = Mesa(), {}
        for i in range(8):
            ciclo._contar_rechazo(mesa, estado, 1794355200000, i == 0)  # 7 de 8 rechazadas = 88 %
        self.assertEqual(mesa.msgs, [])
