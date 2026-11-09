"""Avisos al móvil por WhatsApp (CallMeBot, gratuito para uso personal).

Necesita dos secretos en GitHub: CALLMEBOT_TELEFONO (+34...) y CALLMEBOT_APIKEY.
Sin ellos, no hace nada. Un fallo al avisar nunca para la mesa.
Uso: python -m mesa.avisos "texto"   (mensaje de prueba)
"""
import os, re, sys, urllib.parse, urllib.request

from . import config


def _limpiar(valor):
    return re.sub(r"\s+", "", valor or "")


def _telefono(valor):
    """Deja solo dígitos con '+' delante (CallMeBot asocia la clave a ese número exacto)."""
    d = re.sub(r"\D", "", valor or "")
    if d.startswith("00"):
        d = d[2:]
    if len(d) == 9:  # número español sin prefijo
        d = "34" + d
    return "+" + d if d else ""


TELEFONO = _telefono(os.getenv("CALLMEBOT_TELEFONO"))
APIKEY = re.sub(r"\D", "", os.getenv("CALLMEBOT_APIKEY") or "")


def diagnostico():
    """Describe teléfono y clave sin revelarlos."""
    import hashlib
    h = lambda v: hashlib.sha256(v.encode()).hexdigest()[:8]
    return (f"teléfono: {len(TELEFONO)} caracteres, empieza por {TELEFONO[:3]!r}, huella {h(TELEFONO)}; "
            f"clave: {len(APIKEY)} dígitos, huella {h(APIKEY)}")


def activos():
    return bool(TELEFONO and APIKEY)


def enviar(texto):
    """Envía un WhatsApp. Devuelve True si el servicio lo aceptó."""
    if not activos() or not texto:
        return False
    url = "https://api.callmebot.com/whatsapp.php?" + urllib.parse.urlencode(
        {"phone": TELEFONO, "text": texto[:1500], "apikey": APIKEY})
    try:
        with urllib.request.urlopen(url, timeout=25) as r:
            cuerpo = re.sub(r"<[^>]+>", " ", r.read().decode("utf-8", "ignore"))
            cuerpo = re.sub(r"\s+", " ", cuerpo).strip()
            ok = r.status == 200 and ("queued" in cuerpo.lower() or "sent" in cuerpo.lower()
                                      or "enviado" in cuerpo.lower())
            if not ok:
                print(f"[{diagnostico()}] Respuesta de CallMeBot ({r.status}): {cuerpo.replace(APIKEY, '***')[:300]}")
            return ok
    except Exception as e:
        print(f"Aviso de WhatsApp no enviado: {str(e).replace(APIKEY, '***')}")
        return False


def resumen_dia(estado, ops_hoy, propuestas_hoy):
    """Texto del resumen diario."""
    ini = config.SALDO_INICIAL
    vs, vf = estado.get("valor", ini), (estado.get("futuros") or {}).get("valor", ini)
    btc = estado.get("btc_valor", ini)
    res = sum(o.get("resultado", 0) for o in ops_hoy)
    g = sum(1 for o in ops_hoy if o.get("resultado", 0) > 0)
    lineas = [
        "📊 *Mesa · resumen del día*",
        f"Spot: {vs:,.2f} USDT ({(vs / ini - 1):+.2%})".replace(",", "X").replace(".", ",").replace("X", "."),
        f"Futuros x5: {vf:,.2f} USDT ({(vf / ini - 1):+.2%})".replace(",", "X").replace(".", ",").replace("X", "."),
        f"Mantener BTC: {btc:,.2f} USDT ({(btc / ini - 1):+.2%})".replace(",", "X").replace(".", ",").replace("X", "."),
        f"Operaciones cerradas hoy: {len(ops_hoy)} ({g} ganadas) · resultado {res:+.2f} USDT".replace(".", ","),
        f"Debates hoy: {len(propuestas_hoy)} · gasto IA total {estado.get('gasto_ia', {}).get('total_usd', 0):.2f} $".replace(".", ","),
        "Panel: https://mesa-trading-six.vercel.app",
    ]
    return "\n".join(lineas)


if __name__ == "__main__":
    texto = " ".join(sys.argv[1:]) or "✅ Prueba de avisos de la Mesa: si lees esto, los avisos por WhatsApp funcionan."
    print("Avisos activos:", activos(), "| enviado:", enviar(texto))
