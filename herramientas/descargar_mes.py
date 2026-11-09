"""Descarga velas de 15 min de los últimos ~33 días (30 de prueba + calentamiento) del universo actual."""
import json, sys, time
sys.path.insert(0, ".")
from mesa import mercado, config
DIAS = 30
fin = mercado.ahora_ms()
desde = fin - DIAS * 86_400_000 - config.VELAS * 900_000
univ = [u["simbolo"] for u in mercado.universo(config.UNIVERSO_N)]
datos = {}
for s in ["BTCUSDT"] + univ:
    if s in datos: continue
    datos[s] = mercado.velas_desde(s, desde)
    print(s, len(datos[s]), flush=True)
import os; os.makedirs("herramientas/datos_mes", exist_ok=True)
json.dump(dict(univ=univ, datos=datos, desde=desde, fin=fin), open("herramientas/datos_mes/velas.json", "w"))
