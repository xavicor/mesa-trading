"""Dónde se guarda todo: Supabase (en producción) o archivos JSON (pruebas en local).

Ambos tienen los mismos métodos, así el resto del código no sabe ni le importa cuál se usa."""
import json, os, urllib.error, urllib.request
from datetime import datetime, timezone

from . import config


def iso(ms):
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat()


class AlmacenLocal:
    TABLAS = ("chat", "agentes", "operaciones", "curva", "propuestas")

    def __init__(self, carpeta):
        self.carpeta = carpeta
        os.makedirs(carpeta, exist_ok=True)

    def _ruta(self, nombre):
        return os.path.join(self.carpeta, nombre + ".json")

    def _leer(self, nombre, defecto):
        try:
            with open(self._ruta(nombre)) as f:
                return json.load(f)
        except FileNotFoundError:
            return defecto

    def _escribir(self, nombre, datos):
        with open(self._ruta(nombre), "w") as f:
            json.dump(datos, f, ensure_ascii=False, indent=1)

    def leer_estado(self):
        return self._leer("estado", None)

    def guardar_estado(self, estado):
        self._escribir("estado", estado)

    def anadir(self, tabla, filas):
        if not filas:
            return []
        datos = self._leer(tabla, [])
        sig = max([d.get("id", 0) for d in datos] + [0]) + 1
        for f in filas:
            if tabla in ("chat", "operaciones", "propuestas"):
                f = dict(f, id=sig); sig += 1
            datos.append(f)
        self._escribir(tabla, datos)
        return datos[-len(filas):]

    def actualizar_agentes(self, filas):
        datos = {d["nombre"]: d for d in self._leer("agentes", [])}
        for f in filas:
            datos[f["nombre"]] = f
        self._escribir("agentes", list(datos.values()))

    def propuestas_pendientes(self):
        return [p for p in self._leer("propuestas", []) if not p.get("resultado")]

    def actualizar_propuesta(self, pid, campos):
        datos = self._leer("propuestas", [])
        for p in datos:
            if p["id"] == pid:
                p.update(campos)
        self._escribir("propuestas", datos)

    def tabla(self, nombre):
        return self._leer(nombre, [])


class AlmacenSupabase:
    def __init__(self, url, clave):
        self.base = url.rstrip("/") + "/rest/v1/"
        self.cab = {"apikey": clave, "Content-Type": "application/json"}
        if not clave.startswith("sb_"):  # claves antiguas tipo JWT
            self.cab["Authorization"] = "Bearer " + clave

    def _pedir(self, metodo, ruta, cuerpo=None, extra=None):
        cab = dict(self.cab, **(extra or {}))
        datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
        req = urllib.request.Request(self.base + ruta, data=datos, method=metodo, headers=cab)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                txt = r.read().decode()
                return json.loads(txt) if txt else None
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Supabase {metodo} {ruta}: {e.code} {e.read().decode()[:300]}")

    def leer_estado(self):
        r = self._pedir("GET", "estado?id=eq.1&select=datos")
        return r[0]["datos"] if r else None

    def guardar_estado(self, estado):
        self._pedir("POST", "estado", [{"id": 1, "datos": estado, "actualizado": iso(estado["ultimo_ciclo_ms"])}],
                    {"Prefer": "resolution=merge-duplicates"})

    def anadir(self, tabla, filas):
        if not filas:
            return []
        extra = {"Prefer": "return=representation"}
        if tabla == "curva":
            extra["Prefer"] += ",resolution=merge-duplicates"
        return self._pedir("POST", tabla, filas, extra)

    def actualizar_agentes(self, filas):
        self._pedir("POST", "agentes", filas, {"Prefer": "resolution=merge-duplicates"})

    def propuestas_pendientes(self):
        return self._pedir("GET", "propuestas?resultado=is.null&select=*&order=id") or []

    def actualizar_propuesta(self, pid, campos):
        self._pedir("PATCH", f"propuestas?id=eq.{int(pid)}", campos)

    def tabla(self, nombre):
        return self._pedir("GET", f"{nombre}?select=*") or []


def abrir():
    if config.ALMACEN_LOCAL:
        return AlmacenLocal(config.ALMACEN_LOCAL)
    if config.SUPABASE_SECRET_KEY:
        if len(config.SUPABASE_SECRET_KEY) < 30:
            # salida "limpia" (código 0) para no llenar el correo de avisos de fallo cada 15 min
            print("AVISO: la clave SUPABASE_SECRET_KEY parece incompleta (demasiado corta). Cópiala con el "
                  "botón de copiar de Supabase, no seleccionando el texto oculto. Ciclo omitido.")
            raise SystemExit(0)
        return AlmacenSupabase(config.SUPABASE_URL, config.SUPABASE_SECRET_KEY)
    raise SystemExit("Falta SUPABASE_SECRET_KEY (o MESA_ALMACEN_LOCAL para pruebas).")
