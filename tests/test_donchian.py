"""Pruebas de la cartera aparte donchian10 (python -m unittest discover -s tests -t .)."""
import unittest

from mesa import config, donchian as d

TF, M15 = d.TF, d.M15
T0 = 1_760_000_000_000 - 1_760_000_000_000 % TF


def velas4(n, precio=100.0, paso=0.0, rango=0.01):
    out, p = [], precio
    for i in range(n):
        c = p + paso
        out.append([T0 + i * TF, p, max(p, c) * (1 + rango), min(p, c) * (1 - rango), c, 1e6])
        p = c
    return out


def velas15(t0, precios):
    """Una vela de 15 min por precio: [t, o, h, l, c, v] con apertura = cierre anterior."""
    out, prev = [], precios[0]
    for i, c in enumerate(precios):
        out.append([t0 + i * M15, prev, max(prev, c), min(prev, c), c, 1.0]); prev = c
    return out


class TestSenal(unittest.TestCase):
    def test_ruptura_largo(self):
        v = velas4(200, 100)            # plano con máximos 101
        v[-1][4] = v[-1][2] = 103.0     # la última cierra sobre el máximo de 20 días
        pl = d.senal(v, "largo")
        self.assertIsNotNone(pl)
        self.assertEqual(pl["entrada"], 103.0)
        self.assertLess(pl["stop"], 103 * (1 - d.STOP_MIN) + 1e-9)   # stop mínimo del 3 %
        self.assertIsNone(d.senal(v, "corto"))

    def test_no_repite_si_ya_rompia(self):
        v = velas4(200, 100)
        v[-2][4] = v[-2][2] = 103.0
        v[-1][4] = v[-1][2] = 104.0     # la anterior ya rompía su máximo: no es ruptura nueva
        self.assertIsNone(d.senal(v, "largo"))

    def test_stop_demasiado_lejos(self):
        v = velas4(200, 100, rango=0.08)   # ATR enorme: 3 ATR > 15 %
        v[-1][4] = v[-1][2] = 120.0
        self.assertIsNone(d.senal(v, "largo"))

    def test_lado_btc(self):
        self.assertEqual(d.lado_btc(velas4(300, 100, 0.1)), "largo")
        self.assertEqual(d.lado_btc(velas4(300, 100, -0.1)), "corto")
        self.assertIsNone(d.lado_btc(velas4(100, 100)))


class TestCartera(unittest.TestCase):
    def preparar(self, lado="largo"):
        est = d.nuevo(T0, 100.0)
        est["univ"], est["univ_ms"] = ["XUSDT"], T0
        btc = velas4(301, 100, 0.1 if lado == "largo" else -0.1)
        x = velas4(301, 100)
        if lado == "largo":
            x[-1][4] = x[-1][2] = 103.0
        else:
            x[-1][4] = x[-1][3] = 97.0
        T = x[-1][0] + TF
        ent = d.decidir(est, T, {"XUSDT": x}, btc)
        return est, ent, T

    def test_abre_en_las_dos_carteras(self):
        est, ent, T = self.preparar("largo")
        self.assertEqual({e["cartera"] for e in ent}, {"spot", "futuros"})
        p = est["futuros"]["pos"]["XUSDT"]
        self.assertAlmostEqual(p["riesgo_usd"], config.SALDO_INICIAL * config.RIESGO_POR_OPERACION, delta=1.0)

    def test_corto_solo_futuros(self):
        est, ent, T = self.preparar("corto")
        self.assertEqual([e["cartera"] for e in ent], ["futuros"])
        self.assertEqual(est["futuros"]["pos"]["XUSDT"]["k"], -1)

    def test_stop_sigue_al_precio_y_cierra(self):
        est, ent, T = self.preparar("largo")
        p = est["futuros"]["pos"]["XUSDT"]
        stop0, dist = p["stop"], p["dist"]
        sube = [103 + i for i in range(1, 11)]              # sube hasta 113
        v = velas15(T, sube + [113 - dist - 1])             # y cae por debajo del stop que siguió
        cerr = d.vigilar(est, {"XUSDT": v}, T + len(v) * M15)
        self.assertEqual(len(cerr), 2)                      # spot y futuros
        self.assertGreater(est["ops"][-1]["salida"], stop0)  # salió por encima del stop inicial
        self.assertTrue(all(o["resultado"] > 0 for o in cerr))
        self.assertTrue(all(o["motivo"].startswith("stop") for o in cerr))

    def test_salida_por_tiempo(self):
        est, ent, T = self.preparar("largo")
        n = int(d.TMAX / M15) + 2
        v = velas15(T, [103.0] * n)
        cerr = d.vigilar(est, {"XUSDT": v}, T + n * M15)
        self.assertTrue(cerr and all(o["motivo"].startswith("tiempo") for o in cerr))
        self.assertEqual(cerr[0]["salida_t"] - cerr[0]["entrada_t"], d.TMAX)

    def test_no_vigila_velas_sin_cerrar(self):
        est, ent, T = self.preparar("largo")
        v = velas15(T, [50.0])                               # se hundiría, pero la vela aún no ha cerrado
        self.assertEqual(d.vigilar(est, {"XUSDT": v}, T + M15 - 1), [])

    def test_curva_un_punto_por_hora(self):
        est, ent, T = self.preparar("largo")
        for i in range(8):
            d.apuntar_curva(est, T + i * M15, 100.0)
        self.assertEqual(len(est["curva"]), 2)


class TestCiclo(unittest.TestCase):
    def test_arranque_justo_al_cerrar_4h(self):
        T = T0 + 10 * TF
        self.assertEqual(d.nuevo(T + 2 * 60_000, 1.0)["ultima_4h_ms"], T - 2 * TF)    # decide la que acaba de cerrar
        self.assertEqual(d.nuevo(T + 20 * 60_000, 1.0)["ultima_4h_ms"], T - TF)       # ya pasó: espera a la siguiente

    def test_ciclo_completo_sin_red(self):
        """Simula el ciclo de 15 min: decide una vez por vela de 4 h y no repite."""
        x = velas4(301, 100); x[-1][4] = x[-1][2] = 103.0
        btc = velas4(301, 100, 0.1)
        T = x[-1][0] + TF
        series4 = {"XUSDT": x, "BTCUSDT": btc}
        llamadas = []

        def v4(s, n):
            llamadas.append(s); return series4[s][-n:]
        estado = {}
        estado["donchian10"] = d.nuevo(T - TF + 20 * 60_000, 100.0)
        datos = {"BTCUSDT": velas15(T - M15, [btc[-1][4]]), "XUSDT": velas15(T - M15, [103.0])}
        kw = dict(univ30=["XUSDT"], velas4=v4, velas15=lambda s, desde: [], tasas={}, vol_30d=lambda s: 1.0)
        cerr, ent = d.ciclo(estado, datos, T + 2 * 60_000, **kw)
        self.assertEqual(len(ent), 2)
        n = len(llamadas)
        cerr, ent = d.ciclo(estado, datos, T + 17 * 60_000, **kw)   # mismo tramo de 4 h: no decide otra vez
        self.assertEqual(ent, [])
        self.assertEqual(len(llamadas), n)
        self.assertIn("valor_futuros", estado["donchian10"])


if __name__ == "__main__":
    unittest.main()
