"""NEWS (IA): busca noticias recientes y explica por qué se mueve la cripto."""
from ..ia import preguntar_json
from .comun import SISTEMA_BASE, ficha, recortar

SISTEMA = SISTEMA_BASE + (
    " Tu papel: NEWS. Busca en la web noticias de las últimas 48 h sobre esta cripto (listados, hackeos, "
    "desbloqueos de tokens, alianzas, regulación, actualizaciones, ballenas). Haz como máximo 2 búsquedas. "
    "Explica en una frase por qué se mueve. Si no encuentras nada concreto, dilo: no inventes. "
    'Formato: {"puntuacion": entero de -2 (muy negativo) a 2 (muy positivo), '
    '"catalizador": true/false (hay una noticia concreta que explica el movimiento), '
    '"resumen": "una o dos frases", "fuentes": ["web1", "web2"]}'
)


def analizar(ia, cand, plan, btc_txt):
    if not ia.disponible():
        return dict(puntuacion=0, catalizador=False, modo="reglas",
                    resumen="Sin IA activa: no reviso noticias. Neutral.")
    datos, coste = preguntar_json(ia, SISTEMA, ficha(cand, plan, btc_txt), buscar="web", max_tokens=1500)
    if "error" in datos:
        return dict(puntuacion=0, catalizador=False, modo="error", resumen=f"No pude consultar: {recortar(datos['error'], 80)}")
    try:
        p = max(-2, min(2, int(datos.get("puntuacion", 0))))
    except (TypeError, ValueError):
        p = 0
    return dict(puntuacion=p, catalizador=bool(datos.get("catalizador")), modo="ia",
                resumen=recortar(datos.get("resumen", "")), fuentes=datos.get("fuentes", [])[:3],
                coste=round(coste, 4))


def mensaje(simbolo, r):
    return f"{simbolo[:-4]}: {r['resumen']} (nota {r['puntuacion']:+d}{', hay catalizador' if r.get('catalizador') else ''})"
