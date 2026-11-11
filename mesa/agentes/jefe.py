"""JEFE (IA): lee lo que dicen todos y decide COMPRAR, ESPERAR o PASAR, con una frase que lo justifique."""
from ..ia import preguntar_json
from .comun import MATEMATICA, SISTEMA_BASE, VERSION_PROMPT, ficha, recortar

SISTEMA = SISTEMA_BASE + MATEMATICA + (
    " Tu papel: JEFE de la mesa. Lees a todos y decides. La propuesta ya ha pasado los filtros de SCOUT, CHARTS "
    "y RIESGO, así que por defecto ENTRA: di COMPRAR si es un largo o VENDER si es un corto. "
    "Di PASAR solo si alguien ha dado un motivo concreto de esta moneda y de ahora (una noticia o evento en contra, "
    "un fallo claro del plan); la opinión del ESCÉPTICO es una alerta, no un veto: pesa sus motivos, no su veredicto. "
    "Di ESPERAR solo si hay algo concreto que se resolverá en la próxima hora (p. ej. un dato macro). "
    "La confianza es tu probabilidad estimada de que llegue al objetivo antes que al stop (40-60 es lo normal "
    "en una buena operación). "
    'Formato: {"decision": "COMPRAR" | "VENDER" | "ESPERAR" | "PASAR", "confianza": entero 0-100, '
    '"frase": "una frase que justifique la decisión"}'
)


def _reglas(plan, news, sent, esc):
    k = 1 if plan.get("lado", "largo") == "largo" else -1
    puntos = k * (news.get("puntuacion", 0) + sent.get("puntuacion", 0))  # a favor de la operación
    entrar = "COMPRAR" if k == 1 else "VENDER"
    if esc["veredicto"] == "PASA":
        return "PASAR", 70, "El escéptico tiene motivos de peso; prefiero no arriesgar."
    if plan["rr"] >= 1.8 and puntos >= 0 and len(esc.get("alertas", [])) == 0:
        return entrar, 55, f"Plan limpio, beneficio/riesgo {plan['rr']} y nadie ve problemas serios."
    if puntos < 0:
        return "PASAR", 60, "Noticias o redes en contra."
    return "ESPERAR", 50, "No está mal, pero tampoco es clara; la vuelvo a mirar en una hora."


def decidir(ia, cand, plan, news, sent, esc, btc_txt):
    if ia.disponible():
        usuario = (ficha(cand, plan, btc_txt)
                   + f"NEWS: {news['resumen']} (nota {news['puntuacion']:+d}).\n"
                   + f"SENTIMIENTO: {sent['resumen']} (nota {sent['puntuacion']:+d}).\n"
                   + f"ESCÉPTICO: {esc['veredicto']}"
                   + (f" (preocupación {esc['preocupacion']}/100)" if "preocupacion" in esc else "")
                   + f" — {esc['mensaje']} Motivos: {'; '.join(esc['motivos']) or 'ninguno'}.\n"
                   + "RIESGO ya ha validado tamaño y stop; tú decides si merece la pena.")
        datos, coste = preguntar_json(ia, SISTEMA, usuario, max_tokens=1200)
        dec = str(datos.get("decision", "")).upper()
        validas = ("COMPRAR", "ESPERAR", "PASAR") if plan.get("lado", "largo") == "largo" else ("VENDER", "ESPERAR", "PASAR")
        if dec in ("COMPRAR", "VENDER") and dec not in validas:  # entra, pero con el verbo del otro lado
            dec = validas[0]
        if "error" not in datos and dec in validas:
            try:
                conf = max(0, min(100, int(datos.get("confianza", 50))))
            except (TypeError, ValueError):
                conf = 50
            return dict(decision=dec, confianza=conf, frase=recortar(datos.get("frase", "")), modo="ia",
                        coste=round(coste, 4), version=VERSION_PROMPT)
        aviso = f" (IA no disponible: {datos.get('error', 'respuesta no válida')[:60]}; decido por reglas)"
    else:
        aviso = ""
    d, c, f = _reglas(plan, news, sent, esc)
    return dict(decision=d, confianza=c, frase=f + aviso, modo="reglas" if not aviso else "error")


def mensaje(simbolo, r):
    dec = "VENDER EN CORTO" if r["decision"] == "VENDER" else r["decision"]
    return f"{simbolo[:-4]}: {dec} ({r['confianza']} %). {r['frase']}"
