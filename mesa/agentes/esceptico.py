"""ESCÉPTICO (IA): lleva la contraria en cada propuesta y busca motivos para no entrar."""
from ..ia import preguntar_json
from .comun import MATEMATICA, SISTEMA_BASE, VERSION_PROMPT, ficha, recortar

SISTEMA = SISTEMA_BASE + MATEMATICA + (
    " Tu papel: ESCÉPTICO. Revisas la propuesta como un auditor: buscas un fallo CONCRETO que la invalide, "
    "no excusas genéricas. Motivos válidos: noticia o evento concreto en contra (resultados, desbloqueo de tokens, "
    "hackeo, deslistado, demanda, dato macro en la próxima hora), stop dentro del ruido normal de esa moneda, "
    "volumen falso o una sola vela, o la tendencia de fondo claramente en contra. "
    "Puntúa tu preocupación de 0 (ninguna) a 100 (no entraría de ninguna manera). "
    "Di PASA solo si tienes al menos un motivo concreto y verificable de esa lista; si no, di ENTRA aunque "
    "anotes dudas menores. Lo normal es que muchas propuestas razonables sean ENTRA. "
    'Formato: {"veredicto": "PASA" o "ENTRA", "preocupacion": entero 0-100, '
    '"motivos": ["motivo corto", "..."], "mensaje": "una frase para el chat de la mesa"}'
)


def motivos_reglas(cand, plan, news, sent):
    """Motivos objetivos que el escéptico siempre tiene en cuenta (también sin IA)."""
    t, m = plan["tec"], []
    if plan.get("lado") == "corto":
        if t["rsi"] <= 25:
            m.append(f"sobreventa (RSI {t['rsi']}): puede rebotar")
        if t["dist_ema50_atr"] <= -4:
            m.append(f"caída muy estirada ({t['dist_ema50_atr']} ATR bajo su media)")
        if cand["cambio_24h"] <= -0.20:
            m.append(f"ya cae {cand['cambio_24h']:.0%} en 24 h")
        if t.get("mecha_inf", 0) >= 0.5:
            m.append("mecha inferior larga (compran en la caída)")
        if t["tendencia"] == "alcista":
            m.append("tendencia de fondo alcista")
        if news.get("puntuacion", 0) > 0 or sent.get("puntuacion", 0) > 0:
            m.append("noticias o redes a favor de la subida")
    else:
        if t["rsi"] >= 75:
            m.append(f"sobrecompra (RSI {t['rsi']})")
        if t["dist_ema50_atr"] >= 4:
            m.append(f"precio muy estirado ({t['dist_ema50_atr']} ATR sobre su media)")
        if cand["cambio_24h"] >= 0.20:
            m.append(f"ya sube {cand['cambio_24h']:.0%} en 24 h")
        if t["mecha_sup"] >= 0.5:
            m.append("mecha superior larga (venden en la subida)")
        if t["tendencia"] == "bajista":
            m.append("tendencia de fondo bajista")
        if sent.get("euforia"):
            m.append("euforia en redes")
        if news.get("puntuacion", 0) < 0 or sent.get("puntuacion", 0) < 0:
            m.append("noticias o redes en contra")
    if plan["rr"] < 2:
        m.append(f"beneficio/riesgo justo ({plan['rr']})")
    return m


def analizar(ia, cand, plan, news, sent, btc_txt):
    reglas = motivos_reglas(cand, plan, news, sent)
    if ia.disponible():
        usuario = (ficha(cand, plan, btc_txt)
                   + f"NEWS dice: {news['resumen']} (nota {news['puntuacion']:+d}).\n"
                   + f"SENTIMIENTO dice: {sent['resumen']} (nota {sent['puntuacion']:+d}).\n"
                   + f"Alertas técnicas automáticas: {', '.join(reglas) or 'ninguna'}.")
        datos, coste = preguntar_json(ia, SISTEMA, usuario, max_tokens=1200)
        if "error" not in datos and str(datos.get("veredicto", "")).upper() in ("PASA", "ENTRA"):
            motivos = [recortar(str(x), 90) for x in (datos.get("motivos") or [])][:4]
            try:
                preoc = max(0, min(100, int(datos.get("preocupacion", 50))))
            except (TypeError, ValueError):
                preoc = 50
            return dict(veredicto=datos["veredicto"].upper(), preocupacion=preoc, motivos=motivos, modo="ia",
                        mensaje=recortar(datos.get("mensaje", "")), alertas=reglas, coste=round(coste, 4),
                        version=VERSION_PROMPT)
        aviso = f" (IA no disponible: {datos.get('error', 'respuesta no válida')[:60]}; uso reglas)"
    else:
        aviso = ""
    # modo reglas: pasa si hay 2 o más alertas
    v = "PASA" if len(reglas) >= 2 else "ENTRA"
    msg = ("Yo no entraría: " + "; ".join(reglas) + ".") if v == "PASA" else \
          ("Veo algo flojo (" + reglas[0] + "), pero no basta para frenar." if reglas else "No encuentro motivos serios para frenar.")
    return dict(veredicto=v, motivos=reglas, modo="reglas" if not aviso else "error", mensaje=msg + aviso, alertas=reglas)


def mensaje(simbolo, r):
    preoc = f" (preocupación {r['preocupacion']}/100)" if "preocupacion" in r else ""
    return f"{simbolo[:-4]}: {r['veredicto']}{preoc}. {r['mensaje']}"
