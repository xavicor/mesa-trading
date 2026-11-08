"""La mesa de agentes. Cada agente vive en su propio módulo para poder mejorarlo o cambiarlo por separado.

Orden de la mesa en cada ciclo de 15 min:
  EJECUCIÓN vigila stops/objetivos -> RIESGO mira el mercado -> SCOUT busca candidatas
  -> CHARTS pone entrada/stop/objetivo -> RIESGO filtra (sin gastar IA)
  -> NEWS + SENTIMIENTO (IA) -> ESCÉPTICO (IA) -> JEFE (IA) decide
  -> RIESGO dimensiona (o veta) -> EJECUCIÓN compra en simulación.
"""
AGENTES = ["SCOUT", "CHARTS", "NEWS", "SENTIMIENTO", "ESCÉPTICO", "RIESGO", "JEFE", "EJECUCIÓN"]

DESCRIPCION = {
    "SCOUT": "Busca volumen raro y movimientos fuertes (reglas, cada 15 min)",
    "CHARTS": "Calcula entrada, stop y objetivo en el gráfico (reglas)",
    "NEWS": "Busca noticias y explica por qué se mueve (IA)",
    "SENTIMIENTO": "Mide el ánimo en X/Twitter (IA)",
    "ESCÉPTICO": "Lleva la contraria y busca motivos para no entrar (IA)",
    "RIESGO": "Tamaño, stop, pérdida diaria, nº de posiciones y filtro BTC (reglas, con veto)",
    "JEFE": "Escucha a todos y decide COMPRAR, ESPERAR o PASAR (IA)",
    "EJECUCIÓN": "Opera en simulación con comisión y deslizamiento, vigila stops (reglas)",
}
