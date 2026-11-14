"""Pruebas de la cartera sombra «sin IA» (python -m unittest discover -s tests -t .)."""
import tempfile, unittest
from unittest import mock

from mesa import ciclo, config, sombra
from mesa.agentes import jefe
from mesa.almacen import AlmacenLocal
from tests.test_mesa import H, TestCicloCompleto, scout_fijo, sin_filtro_tarde

config.DONCHIAN10_ACTIVO = False

PASAR = dict(decision="PASAR", confianza=60, frase="prueba", modo="reglas")
COMPRAR = dict(decision="COMPRAR", confianza=80, frase="prueba", modo="reglas")


class TestSombra(unittest.TestCase):
    datos = TestCicloCompleto.datos

    def correr(self, decision, segundo=True):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "IA_PROVEEDOR", "ninguna"), \
             mock.patch.object(config, "SOMBRA_ACTIVA", True), mock.patch("mesa.mercado.financiacion", return_value=None), \
             mock.patch.object(jefe, "decidir", return_value=decision), sin_filtro_tarde(), scout_fijo("XUSDT"):
            alm = AlmacenLocal(d)
            datos = self.datos()
            e = ciclo.ejecutar(alm, datos, ["XUSDT"], datos["BTCUSDT"][-1][0] + H)
            if segundo:
                datos2 = self.datos(extra_velas=4, objetivo_tocado=True)
                e = ciclo.ejecutar(alm, datos2, ["XUSDT"], datos2["BTCUSDT"][-1][0] + H)
            return e, alm.tabla("operaciones")

    def test_entra_aunque_el_jefe_pase(self):
        e, alm = self.correr(PASAR, segundo=False)
        sb = e["sombra"]
        self.assertEqual(e["posiciones"], {})                      # la mesa no entra
        self.assertIn("XUSDT", sb["spot"]["posiciones"])            # la sombra sí
        self.assertIn("XUSDT", sb["futuros"]["posiciones"])
        self.assertEqual(sb["entradas"][-1]["jefe"], "PASAR")
        self.assertEqual(sb["base"], dict(spot=1000.0, futuros=1000.0, btc=sb["base"]["btc"]))
        self.assertNotIn("error", sb)
        self.assertEqual(len(alm), 0)          # no toca las tablas de la mesa

    def test_cierra_por_objetivo_con_las_mismas_reglas(self):
        e, alm = self.correr(PASAR)
        sb = e["sombra"]
        self.assertEqual({o["motivo"] for o in sb["ops"]}, {"objetivo"})
        self.assertEqual({o["cartera"] for o in sb["ops"]}, {"spot", "futuros"})
        self.assertGreater(sb["valor_spot"], 1000)
        self.assertGreater(sb["valor_futuros"], 1000)
        self.assertEqual(e["valor"], 1000)                           # la mesa se quedó fuera
        self.assertEqual(len(sb["curva"][-1]), 5)

    def test_si_el_jefe_entra_mesa_y_sombra_coinciden(self):
        e, alm = self.correr(COMPRAR)
        sb = e["sombra"]
        self.assertAlmostEqual(sb["valor_spot"], e["valor"], places=2)
        self.assertAlmostEqual(sb["valor_futuros"], e["futuros"]["valor"], places=2)
        mesa = sorted(o["resultado"] for o in alm)
        self.assertEqual(len(mesa), 2)
        self.assertEqual(sorted(o["resultado"] for o in sb["ops"]), mesa)

    def test_un_fallo_de_la_sombra_no_para_la_mesa(self):
        with mock.patch.object(sombra, "entrar", side_effect=RuntimeError("roto")):
            e, alm = self.correr(COMPRAR, segundo=False)
        self.assertIn("XUSDT", e["posiciones"])                      # la mesa operó igual
        self.assertIn("roto", e["sombra"].get("error", ""))

    def test_interruptor(self):
        with mock.patch.object(config, "SOMBRA_ACTIVA", False), \
             mock.patch.object(config, "IA_PROVEEDOR", "ninguna"), mock.patch("mesa.mercado.financiacion", return_value=None), \
             mock.patch.object(jefe, "decidir", return_value=PASAR), sin_filtro_tarde(), scout_fijo("XUSDT"), \
             tempfile.TemporaryDirectory() as d:
            datos = self.datos()
            e = ciclo.ejecutar(AlmacenLocal(d), datos, ["XUSDT"], datos["BTCUSDT"][-1][0] + H)
        self.assertNotIn("sombra", e)


if __name__ == "__main__":
    unittest.main()
