"""SENTIMIENTO (IA): mide el ánimo en redes. Con Grok busca directamente en X (Twitter)."""
from .. import config
from ..ia import preguntar_json
from .comun import SISTEMA_BASE, ficha, recortar

SISTEMA = SISTEMA_BASE + (
    " Tu papel: SENTIMIENTO. Busca en X (Twitter) publicaciones de las últimas 24-48 h sobre esta cripto "
    "(usa su ticker con $ y su nombre). Haz como máximo 1 búsqueda. Mide el ánimo: euforia, interés sano, "
    "indiferencia, miedo o señales de 'pump and dump' (cuentas que se repiten, promesas de x10, bots). "
    'Formato: {"puntuacion": entero de -2 (muy negativo) a 2 (muy positivo), '
    '"conversacion": "baja|media|alta", "euforia": true/false (exceso de euforia, señal de techo), '
    '"resumen": "una o dos frases"}'
)


def analizar(ia, cand, plan, btc_txt):
    if not ia.disponible():
        return dict(puntuacion=0, conversacion="?", euforia=False, modo="reglas",
                    resumen="Sin IA activa: no leo redes. Neutral.")
    buscar = "x" if config.IA_PROVEEDOR == "xai" else "web"
    datos, coste = preguntar_json(ia, SISTEMA, ficha(cand, plan, btc_txt), buscar=buscar, max_tokens=1500)
    if "error" in datos:
        return dict(puntuacion=0, conversacion="?", euforia=False, modo="error",
                    resumen=f"No pude consultar: {recortar(datos['error'], 80)}")
    try:
        p = max(-2, min(2, int(datos.get("puntuacion", 0))))
    except (TypeError, ValueError):
        p = 0
    return dict(puntuacion=p, conversacion=str(datos.get("conversacion", "?")), euforia=bool(datos.get("euforia")),
                modo="ia", resumen=recortar(datos.get("resumen", "")), coste=round(coste, 4))


def mensaje(simbolo, r):
    extra = ", ¡ojo, euforia!" if r.get("euforia") else ""
    return f"{simbolo[:-4]}: {r['resumen']} (nota {r['puntuacion']:+d}, conversación {r['conversacion']}{extra})"
