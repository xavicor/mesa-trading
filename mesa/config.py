"""Parámetros de la mesa. Todo lo ajustable está aquí.

Las claves secretas NUNCA se escriben en el código: llegan por variables de entorno
(en GitHub Actions, desde los "secrets" del repositorio).
"""
import os, re


def _limpiar_clave(valor, prefijo):
    """Al pegar una clave a veces se cuelan espacios, saltos de línea o texto alrededor.
    Si aparece el prefijo conocido, nos quedamos solo con la clave; si no, quitamos espacios."""
    valor = re.sub(r"\s+", "", valor or "")  # al copiar se cuelan saltos de línea, incluso en medio
    m = re.search(re.escape(prefijo) + r"[A-Za-z0-9_\-\.]+", valor)
    return m.group(0) if m else re.sub(r"\s+", "", valor)


def diagnostico_clave(valor):
    """Describe una clave SIN revelarla (para los registros)."""
    return (f"longitud {len(valor)}, prefijo '{valor[:10] if valor.startswith("sb_secret_") else valor[:4]}', solo ASCII: {valor.isascii()}, "
            f"espacios: {any(c.isspace() for c in valor)}")

# --- Conexiones (las públicas pueden ir aquí; las secretas, solo por entorno) ---
SUPABASE_URL = os.getenv("SUPABASE_URL", "https://kjnsxmhjupvywhxmcutt.supabase.co")
SUPABASE_SECRET_KEY = _limpiar_clave(os.getenv("SUPABASE_SECRET_KEY"), "sb_secret_")
ALMACEN_LOCAL = os.getenv("MESA_ALMACEN_LOCAL", "")  # carpeta para guardar en JSON (pruebas)

# IA: "xai", "anthropic" o "ninguna" (modo reglas). Si hay clave de xAI se usa xAI.
XAI_API_KEY = _limpiar_clave(os.getenv("XAI_API_KEY"), "xai-")
ANTHROPIC_API_KEY = _limpiar_clave(os.getenv("ANTHROPIC_API_KEY"), "sk-ant-")
IA_PROVEEDOR = os.getenv("IA_PROVEEDOR") or ("xai" if XAI_API_KEY else "anthropic" if ANTHROPIC_API_KEY else "ninguna")
XAI_MODELO = os.getenv("XAI_MODELO", "grok-4.3")
XAI_MODELO_RESERVA = os.getenv("XAI_MODELO_RESERVA", "grok-4.20-0309-non-reasoning")  # si el principal está saturado
ANTHROPIC_MODELO = os.getenv("ANTHROPIC_MODELO", "claude-haiku-5-5")

# Precio aproximado (USD) para el control de gasto. Se usa para frenar, no para facturar.
PRECIO_TOKENS = {  # (entrada, salida) por millón de tokens
    "grok-4.3": (1.25, 2.50), "grok-4.20-0309-non-reasoning": (1.25, 2.50), "grok-4.7": (2.0, 6.0), "grok-4.5": (2.0, 6.0),
    "claude-haiku-5-5": (1.0, 5.0),
}
PRECIO_BUSQUEDA_WEB = 0.005      # por búsqueda
PRECIO_POST_X = 0.005            # x_search se cobra por post devuelto
POSTS_X_SUPUESTOS = 10           # si la respuesta no dice cuántos, suponemos 10

# --- Presupuesto de IA ---
PRESUPUESTO_IA_USD = float(os.getenv("PRESUPUESTO_IA_USD", "9.0"))  # total de la prueba
MAX_DEBATES_DIA = int(os.getenv("MAX_DEBATES_DIA", "12"))           # candidatas que pasan a la IA por día
MAX_DEBATES_CICLO = 2                                               # por ciclo de 15 min
# Reinicios del contador de debates de un día, autorizados por Curti. Solo el contador: el gasto en $ se mantiene.
REINICIOS_CUPO = {"2026-11-09": "los 8 debates de la madrugada fueron de prueba, antes de repartir el cupo"}
HORAS_POR_DEBATE = 2   # reparto del cupo: se gana 1 debate cada 2 h (00, 02, 04... UTC; 12/11 21:05, antes 3 h y 8/día); lo no usado se acumula en el día

# --- Cartera simulada ---
SALDO_INICIAL = 1_000.0  # USDT simulados (≈ capital previsto para pasar a real)
COMISION = 0.001        # 0,1 % por lado
DESLIZAMIENTO = 0.0005  # 0,05 % por lado

# --- Cartera de FUTUROS (simulada, en paralelo a la de spot) ---
FUTUROS_ACTIVOS = True
APALANCAMIENTO = 5                 # x5: cada posición inmoviliza el 20 % de su valor como garantía
COMISION_FUT = 0.0005              # 0,05 % por lado (tomador, USDT-M)
MARGEN_MANTENIMIENTO = 0.005       # 0,5 %: con x5 se liquida si el precio va ~19,5 % en contra
FINANCIACION_DEFECTO = 0.0001      # 0,01 % cada 8 h si no se puede leer la real
NOCIONAL_MAX_FUT = 1.0             # tamaño máximo de una posición = 100 % del capital (garantía 20 %)
PERMITIR_CORTOS = True             # con BTC bajista, la mesa busca caídas para ir en corto (solo futuros)

# --- SCOUT ---
UNIVERSO_N = 30             # pares USDT con más volumen
VELAS = 300                 # velas de 15 min que se descargan (75 h)
VOL_RARO = 3.0              # volumen de la última vela > 3x la mediana de 24 h
MOV_FUERTE_1H = 0.025       # subida > 2,5 % en la última hora
MOV_FUERTE_4H = 0.05        # o > 5 % en 4 h (en cortos, lo mismo pero a la baja)
MAX_CANDIDATAS = 5

# --- CHARTS ---
STOP_MIN_ATR, STOP_MAX_ATR = 1.0, 3.0
STOP_MIN_PCT = 0.012        # stop a no menos de un 1,2 %: con 0,3 % de costes ida y vuelta, más cerca no compensa
RIESGO_MAX_PCT = 0.08       # stop a más de un 8 % del precio = demasiado lejos
EXIGIR_TENDENCIA_PROPIA = True  # la candidata debe estar sobre su media de 50 h y con media de 12,5 h > 50 h
RSI_MAX_LARGO, RSI_MIN_CORTO = 70, 30   # ni comprar sobrecompra ni ir en corto en sobreventa
ESTIRAMIENTO_MAX_ATR = 3.5              # distancia máx. a la media de 50 velas, en ATR
RR_MIN = 1.5                # beneficio/riesgo mínimo, NETO de comisiones y deslizamiento

# --- RIESGO ---
RIESGO_POR_OPERACION = 0.01  # se arriesga el 1 % del capital hasta el stop
PESO_MAX = 0.25              # máximo 25 % del capital en una moneda
MAX_POSICIONES = 4
PERDIDA_DIARIA_MAX = 0.03    # -3 % en el día: no se abre nada más hasta mañana
ESPERA_TRAS_DEBATE_H = 4     # no volver a debatir la misma moneda en 4 h (1 h si fue ESPERAR)
ESPERA_TRAS_ESPERAR_H = 1

# --- EJECUCIÓN ---
MAX_HORAS_POSICION = 48      # salida por tiempo
BREAKEVEN_R = 1.0            # al ganar 1R, el stop sube a precio de entrada

# --- Cartera aparte donchian10 (sin IA, hacia delante desde el 10/11/2026; reglas fijas en mesa/donchian.py) ---
DONCHIAN10_ACTIVO = os.getenv("DONCHIAN10_ACTIVO", "1") != "0"
# Cartera sombra «sin IA» (mesa/sombra.py): entra en todo lo que pasa el prefiltro de RIESGO, sin debate.
SOMBRA_ACTIVA = os.getenv("SOMBRA_ACTIVA", "1") != "0"

# --- Alarma de rechazo de la IA (11/11/2026: v1 rechazó 27 de 27) ---
ALARMA_RECHAZO_MIN = 6       # debates con IA en el día antes de juzgar
ALARMA_RECHAZO_PCT = 0.90    # si rechaza el 90 % o más, avisa en el chat (una vez al día)

# --- Evaluación de propuestas (para medir a cada agente) ---
HORIZONTE_EVAL_H = 48
