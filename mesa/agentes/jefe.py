"""JEFE (IA): lee lo que dicen todos y decide COMPRAR, ESPERAR o PASAR, con una frase que lo justifique."""
from ..ia import preguntar_json
from .comun import SISTEMA_BASE, ficha, recortar

SISTEMA = SISTEMA_BASE + (
    " Tu papel: JEFE de la mesa. Lees a todos y decides. Recuerda: la mayoría de rupturas fallan y las "
    "comisiones cuestan; solo entra cuando el conjunto sea claramente favorable. Si hay dudas razonables, "
    "PASAR o ESPERAR es una buena decisión (ESPERAR = volver a mirarla en 1 h). "
    "Para entrar di COMPRAR si la propuesta es un largo, o VENDER si es un corto. "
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
                   + f"ESCÉPTICO: {esc['veredicto']} — {esc['mensaje']} Motivos: {'; '.join(esc['motivos']) or 'ninguno'}.\n"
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
                        coste=round(coste, 4))
        aviso = f" (IA no disponible: {datos.get('error', 'respuesta no válida')[:60]}; decido por reglas)"
    else:
        aviso = ""
    d, c, f = _reglas(plan, news, sent, esc)
    return dict(decision=d, confianza=c, frase=f + aviso, modo="reglas" if not aviso else "error")


def mensaje(simbolo, r):
    dec = "VENDER EN CORTO" if r["decision"] == "VENDER" else r["decision"]
    return f"{simbolo[:-4]}: {dec} ({r['confianza']} %). {r['frase']}"
