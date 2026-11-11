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


# Versión de las instrucciones de ESCÉPTICO y JEFE (se guarda en cada propuesta para comparar antes/después).
# v1: hasta el 11/11/2026 07:45 (27 de 27 PASAR). v2: desde el 11/11/2026 (ajuste acordado con Curti).
VERSION_PROMPT = 2

MATEMATICA = (
    " La mesa NO necesita certeza: el objetivo está a unas 2 veces el riesgo (beneficio/riesgo NETO de comisiones "
    "mínimo 1,5), así que ganando 4 de cada 10 ya se gana dinero, y el stop limita cada pérdida al 1 % del capital. "
    "RIESGO ya ha descartado sin IA lo sobrecomprado (RSI > 70), lo sobrevendido (RSI < 30) y lo muy estirado "
    "(> 3,5 ATR de su media): no repitas esos argumentos. Un RSI entre 30 y 70 es normal, no es motivo para frenar. "
    "'Puede rebotar', 'puede corregir', 'falta confirmación' o 'mercado volátil' valen para cualquier operación: "
    "NO son motivos para frenar. Solo cuentan motivos concretos de ESTA moneda y de AHORA."
)


def recortar(txt, n=220):
    txt = (txt or "").strip().replace("\n", " ")
    return txt if len(txt) <= n else txt[: n - 1] + "…"
