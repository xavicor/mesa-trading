"""Utilidades compartidas por los agentes de IA."""


def ficha(cand, plan, btc_txt=""):
    """Resumen de la candidata que se pasa a la IA (corto, para gastar pocos tokens)."""
    t = plan["tec"]
    base = cand["simbolo"][:-4]
    if plan.get("lado") == "corto":
        que = ("PROPUESTA: abrir un CORTO (apostar a que BAJA) en futuros x5. Para esta propuesta, "
               "las noticias y el ánimo NEGATIVOS son favorables.\n")
    else:
        que = "PROPUESTA: COMPRAR (largo, apostar a que SUBE).\n"
    return (
        que +
        f"Cripto: {base} (par {cand['simbolo']} en Binance).\n"
        f"Precio {plan['entrada']:.6g} USDT. Cambios: 1 h {cand['cambio_1h']:+.1%}, 4 h {cand['cambio_4h']:+.1%}, "
        f"24 h {cand['cambio_24h']:+.1%}. Volumen de la última vela de 15 min: x{cand['vol_ratio']:.1f} su mediana.\n"
        f"Por qué la propone SCOUT: {cand['motivo']}.\n"
        f"Plan de CHARTS: entrada {plan['entrada']:.6g}, stop {plan['stop']:.6g} ({plan['stop'] / plan['entrada'] - 1:+.1%}), "
        f"objetivo {plan['objetivo']:.6g} ({plan['objetivo'] / plan['entrada'] - 1:+.1%}), beneficio/riesgo neto {plan['rr']}.\n"
        f"Técnico: RSI(14, 15 min) {t['rsi']}, distancia a la media de 50 velas {t['dist_ema50_atr']} ATR, "
        f"tendencia de 50 h {t['tendencia']}, mecha superior de la última vela {t['mecha_sup']:.0%} del rango, "
        f"mecha inferior {t.get('mecha_inf', 0):.0%}.\n"
        + (f"Mercado: {btc_txt}\n" if btc_txt else "")
    )


SISTEMA_BASE = (
    "Eres un agente de una mesa de trading de criptomonedas en SIMULACIÓN (dinero ficticio). "
    "Se opera en plazos de horas a 2 días: en largo (comprar para vender más caro) y, en la cartera de "
    "futuros, también en corto (vender primero para recomprar más barato). "
    "Responde SIEMPRE en español y SOLO con un objeto JSON válido, sin texto antes ni después. "
    "Sé concreto y breve: tus frases se leen en un chat de grupo."
)


def recortar(txt, n=220):
    txt = (txt or "").strip().replace("\n", " ")
    return txt if len(txt) <= n else txt[: n - 1] + "…"
