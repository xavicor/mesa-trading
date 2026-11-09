import json, os, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, ".")
from mesa import mercado, config
os.makedirs("herramientas/laboratorio/datos/velas", exist_ok=True)
DIAS = int(os.getenv("DIAS", 365 + 7))   # el marco largo usa 432 (60 días más para calentar las medias de 4 h)
fin = mercado.ahora_ms()
desde = fin - DIAS * 86_400_000 - config.VELAS * 900_000
pool = [u["simbolo"] for u in mercado.universo(80)]
extra = "OP APT FIL DOT ATOM SEI TIA JUP WIF BONK FLOKI ORDI RUNE ETC XLM HBAR ICP RENDER TRUMP VIRTUAL PENGU BERA IP KAITO LAYER S EIGEN ENS CRV LDO PNUT MOVE ONDO POL TON NOT JTO PYTH STRK W ARKM FET TAO WLD".split()
pool = list(dict.fromkeys(["BTCUSDT"] + pool + [e + "USDT" for e in extra]))
def bajar(s):
    ruta = f"herramientas/laboratorio/datos/velas/{s}.json"
    if os.path.exists(ruta): return s, -1
    try: v = mercado.velas_desde(s, desde)
    except Exception as e: return s, str(e)[:60]
    json.dump(v, open(ruta, "w")); return s, len(v)
with ThreadPoolExecutor(4) as ex:
    for s, n in ex.map(bajar, pool): print(s, n, flush=True)
json.dump(dict(desde=desde, fin=fin, pool=pool), open("herramientas/laboratorio/datos/meta.json", "w"))
print("FIN")
