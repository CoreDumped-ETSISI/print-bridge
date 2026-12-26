"""Web de la impresora PrintBridge con autenticación Supabase, RBAC y auditoría de cola."""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import requests
import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import auth  # noqa: E402
import creality  # noqa: E402
from cola import LARGA, leer_gcode, planificar  # noqa: E402
from historial import inicializar_historial, listar_eventos, registrar_evento  # noqa: E402

# En producción (por defecto True) comprueba el estado real en Moonraker antes de confirmar libre / iniciar.
COMPROBAR_IMPRESION = os.getenv("COMPROBAR_IMPRESION", "true").lower() in ("1", "true", "yes")
ROOT_PATH = os.getenv("ROOT_PATH", "").rstrip("/")
LOGIN_URL = os.getenv("LOGIN_URL", "/login?redirect=/impresora/")
MAX_GCODE_BYTES = int(os.getenv("MAX_GCODE_MB", "100")) * 1024 * 1024

STATIC = BASE / "static"
DATA_DIR = Path(os.getenv("DATA_DIR", str(BASE / "data"))).resolve()
PEDIDOS = DATA_DIR / "pedidos"
ACEPTADOS = DATA_DIR / "pedidos_aceptados"
IMPRIMIENDO = DATA_DIR / "pedidos_imprimiendo"
IMPRESOS = DATA_DIR / "pedidos_impresos"
FILAMENTO = DATA_DIR / "filamento.json"
ESTADO = DATA_DIR / "estado.json"
HISTORIAL_DB = DATA_DIR / "historial.db"

ORDENES_LECTURA = {"info", "extruder", "bed"}
ORDENES_AUTOR = {"pause", "resume", "cancel"}
ORDENES_ADMIN = {"stop", "restart"}
ORDENES = ORDENES_LECTURA | ORDENES_AUTOR | ORDENES_ADMIN

TELEMETRIA_TTL_SEG = 3.0
_telemetria_lock = threading.Lock()
_telemetria_cache: dict[str, tuple[float, tuple[bool, str]]] = {}


def configurar_rutas(data_dir: Path | None = None) -> None:
    """Inicializa directorios de datos y la base de datos SQLite del historial."""
    global DATA_DIR, PEDIDOS, ACEPTADOS, IMPRIMIENDO, IMPRESOS, FILAMENTO, ESTADO, HISTORIAL_DB
    if data_dir is not None:
        DATA_DIR = Path(data_dir).resolve()
    PEDIDOS = DATA_DIR / "pedidos"
    ACEPTADOS = DATA_DIR / "pedidos_aceptados"
    IMPRIMIENDO = DATA_DIR / "pedidos_imprimiendo"
    IMPRESOS = DATA_DIR / "pedidos_impresos"
    FILAMENTO = DATA_DIR / "filamento.json"
    ESTADO = DATA_DIR / "estado.json"
    HISTORIAL_DB = DATA_DIR / "historial.db"
    for carpeta in (DATA_DIR, PEDIDOS, ACEPTADOS, IMPRIMIENDO, IMPRESOS):
        carpeta.mkdir(parents=True, exist_ok=True)
    inicializar_historial(HISTORIAL_DB)
    with _telemetria_lock:
        _telemetria_cache.clear()


configurar_rutas()


class SubpathStripMiddleware:
    """Permite operar bajo ROOT_PATH (p. ej. /impresora) tanto detrás de Nginx como directamente en local."""

    def __init__(self, asgi_app):
        self.asgi_app = asgi_app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and ROOT_PATH:
            path = scope.get("path", "")
            if path == ROOT_PATH:
                resp = RedirectResponse(url=f"{ROOT_PATH}/", status_code=307)
                await resp(scope, receive, send)
                return
            if path.startswith(f"{ROOT_PATH}/"):
                scope = dict(scope)
                scope["root_path"] = ROOT_PATH
                scope["path"] = path[len(ROOT_PATH):] or "/"
        await self.asgi_app(scope, receive, send)


app = FastAPI()
app.add_middleware(SubpathStripMiddleware)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def _ident_valido(ident: str) -> bool:
    return bool(re.fullmatch(r"[\d-]+", ident))


def _nombre_seguro(archivo: str) -> str:
    limpio = re.sub(r"[^\w.-]", "_", os.path.basename(archivo or "pieza.gcode"))
    return limpio or "pieza.gcode"


def _registrar(actor: auth.Actor | None, accion: str, detalle: dict[str, Any] | None = None) -> None:
    if actor is None:
        registrar_evento(HISTORIAL_DB, None, "sistema", "system", accion, detalle)
    else:
        registrar_evento(HISTORIAL_DB, actor.id, actor.etiqueta, actor.rol_principal, accion, detalle)


def cargado() -> str:
    if FILAMENTO.is_file():
        return json.loads(FILAMENTO.read_text(encoding="utf-8"))["filamento"]
    return "PLA Blanco"


def estado() -> dict[str, Any]:
    if ESTADO.is_file():
        data = json.loads(ESTADO.read_text(encoding="utf-8"))
        return {
            "libre": bool(data.get("libre", False)),
            "noche": data.get("noche"),
            "pedido_activo": data.get("pedido_activo"),
        }
    return {"libre": False, "noche": None, "pedido_activo": None}


def guardar_estado(e: dict[str, Any]) -> None:
    ESTADO.write_text(json.dumps(e, ensure_ascii=False), encoding="utf-8")


def _leer_pedido_imprimiendo() -> tuple[str, Path, dict[str, Any]] | None:
    e = estado()
    activo_id = e.get("pedido_activo")
    if activo_id and _ident_valido(str(activo_id)):
        carpeta = IMPRIMIENDO / str(activo_id)
        datos_f = carpeta / "datos.json"
        if datos_f.is_file():
            return str(activo_id), carpeta, json.loads(datos_f.read_text(encoding="utf-8"))
    for datos_f in sorted(IMPRIMIENDO.glob("*/datos.json"), reverse=True):
        return datos_f.parent.name, datos_f.parent, json.loads(datos_f.read_text(encoding="utf-8"))
    return None


def _archivar_impresion_activa(ident: str, carpeta: Path, datos: dict[str, Any], motivo: str) -> None:
    IMPRESOS.mkdir(parents=True, exist_ok=True)
    destino = IMPRESOS / ident
    if destino.exists():
        shutil.rmtree(destino)
    if carpeta.is_dir():
        shutil.move(str(carpeta), str(destino))
    e = estado()
    e["pedido_activo"] = None
    guardar_estado(e)
    _registrar(
        None,
        "impresion_finalizada",
        {"archivo": datos.get("archivo", ""), "autor": datos.get("autor_nombre", ""), "estado": motivo},
    )


def reconciliar_impresion_activa() -> dict[str, Any] | None:
    """Devuelve la impresión activa verificada contra Moonraker (o la archiva si ya terminó)."""
    actual = _leer_pedido_imprimiendo()
    if actual is None:
        return None
    ident, carpeta, datos = actual
    esperado = datos.get("moonraker_filename") or _nombre_seguro(datos.get("archivo", ""))

    if not COMPROBAR_IMPRESION:
        return {
            "id": ident,
            "carpeta": carpeta,
            "datos": datos,
            "estado_moonraker": "printing",
            "progreso": 0.0,
            "duracion": 0.0,
        }

    try:
        m = creality.recibir_estado_impresion()
    except requests.RequestException:
        return None

    m_state = str(m.get("state", "unknown")).lower()
    m_file = os.path.basename(str(m.get("filename", "") or ""))

    if m_state in ("printing", "paused") and m_file == esperado:
        return {
            "id": ident,
            "carpeta": carpeta,
            "datos": datos,
            "estado_moonraker": m_state,
            "progreso": float(m.get("progress", 0.0) or 0.0),
            "duracion": float(m.get("total_duration", 0.0) or 0.0),
        }

    if m_state in ("complete", "cancelled") or (m_state == "standby" and m_file != esperado):
        _archivar_impresion_activa(ident, carpeta, datos, m_state)
        return None

    return None


def impresora_parada() -> bool:
    """True solo si Moonraker confirma que la impresora no está imprimiendo, pausada ni en error."""
    if not COMPROBAR_IMPRESION:
        return True
    try:
        m = creality.recibir_estado_impresion()
    except requests.RequestException:
        return False
    m_state = str(m.get("state", "unknown")).lower()
    if m_state in ("printing", "paused", "error"):
        return False
    return m_state in ("standby", "complete", "cancelled")


def _ejecutar_orden(orden: str) -> tuple[bool, str]:
    try:
        if orden == "extruder":
            temp, target, power = creality.recibir_info_cabezal()
            return True, f"Extruder: {temp:.1f} °C / objetivo {target:.1f} °C ({power * 100:.0f}%)"
        if orden == "bed":
            temp, target, power = creality.recibir_info_camilla()
            return True, f"Cama: {temp:.1f} °C / objetivo {target:.1f} °C ({power * 100:.0f}%)"
        if orden == "info":
            m = creality.recibir_estado_impresion()
            archivo = f" · {os.path.basename(m['filename'])}" if m["filename"] else ""
            return True, f"Estado: {m['state']} · {m['progress'] * 100:.1f}% · {int(m['total_duration'])} s{archivo}"
        if orden == "pause":
            creality.pausa()
            return True, "Orden de pausa enviada a Moonraker."
        if orden == "resume":
            creality.resume()
            return True, "Orden de reanudación enviada a Moonraker."
        if orden == "cancel":
            creality.cancel()
            return True, "Orden de cancelación enviada a Moonraker."
        if orden == "stop":
            creality.stop()
            return True, "Parada de emergencia enviada a Moonraker."
        if orden == "restart":
            creality.restart()
            return True, "Reinicio de firmware enviado a Moonraker."
    except requests.RequestException as exc:
        return False, f"Error comunicando con Moonraker ({creality.obtener_url()}): {exc}"
    except Exception as exc:
        return False, f"Error ejecutando {orden}: {exc}"
    return False, f"Orden desconocida: {orden}"


def _telemetria_con_cache(orden: str) -> tuple[bool, str]:
    ahora = time.monotonic()
    with _telemetria_lock:
        en_cache = _telemetria_cache.get(orden)
        if en_cache and en_cache[0] > ahora:
            return en_cache[1]
    res = _ejecutar_orden(orden)
    with _telemetria_lock:
        _telemetria_cache[orden] = (ahora + TELEMETRIA_TTL_SEG, res)
    return res


@app.middleware("http")
async def seguridad_y_cabeceras(request: Request, call_next):
    origen = request.headers.get("origin")
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and origen:
        host_origen = origen.split("//", 1)[-1].split("/", 1)[0]
        if host_origen != request.headers.get("host"):
            return JSONResponse({"detail": "Petición rechazada.", "salida": "Petición rechazada."}, status_code=403)

    respuesta = await call_next(request)
    respuesta.headers["X-Content-Type-Options"] = "nosniff"
    respuesta.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    respuesta.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "font-src 'self'; "
        f"connect-src 'self' {auth.supabase_url()}; "
        "frame-ancestors 'self'"
    )
    if request.url.path.startswith("/api/") or request.url.path in ("/", "/visor", "/cola"):
        respuesta.headers["Cache-Control"] = "no-store"
    return respuesta


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/")
def inicio():
    return FileResponse(STATIC / "index.html")


@app.get("/visor")
def visor():
    return FileResponse(STATIC / "visor.html")


@app.get("/visor/")
def visor_barra():
    return RedirectResponse(url="../visor", status_code=307)


@app.get("/cola")
def pagina_cola():
    return FileResponse(STATIC / "cola.html")


@app.get("/cola/")
def cola_barra():
    return RedirectResponse(url="../cola", status_code=307)


@app.get("/api/config")
def api_config():
    return {
        "supabase_url": auth.supabase_url(),
        "supabase_anon_key": auth.supabase_anon_key(),
        "login_url": LOGIN_URL,
        "root_path": ROOT_PATH,
    }


@app.get("/api/sesion")
def api_sesion(actor: auth.Actor | None = Depends(auth.obtener_actor_suave)):
    activa = reconciliar_impresion_activa()
    resumen_activa: dict[str, Any] | None = None
    if activa is not None:
        es_autor = bool(actor and activa["datos"].get("autor_id") == actor.id)
        if actor and (actor.es_admin or es_autor):
            resumen_activa = {
                "en_curso": True,
                "id": activa["id"],
                "archivo": activa["datos"].get("archivo", ""),
                "estado": activa["estado_moonraker"],
                "progreso": round(activa["progreso"] * 100, 1),
                "es_autor": es_autor,
            }
        else:
            resumen_activa = {
                "en_curso": True,
                "estado": activa["estado_moonraker"],
                "es_autor": False,
            }

    return {
        "autenticado": actor is not None,
        "login_url": LOGIN_URL,
        "usuario": (
            {
                "id": actor.id,
                "nombre": actor.etiqueta,
                "display_name": actor.display_name,
                "roles": list(actor.roles),
                "es_admin": actor.es_admin,
            }
            if actor
            else None
        ),
        "impresion_activa": resumen_activa,
    }


@app.post("/api/impresora/{orden}")
def impresora(orden: str, request: Request):
    if orden not in ORDENES:
        raise HTTPException(404)

    if orden in ORDENES_LECTURA:
        ok, salida = _telemetria_con_cache(orden)
        return {"ok": ok, "salida": salida}

    actor = auth.requerir_miembro(request)
    activa = reconciliar_impresion_activa()

    if orden in ORDENES_ADMIN:
        if not actor.es_admin:
            raise HTTPException(403, "Solo un administrador puede ejecutar esta acción crítica.")
    elif orden in ORDENES_AUTOR:
        es_autor = bool(activa and activa["datos"].get("autor_id") == actor.id)
        if not (actor.es_admin or es_autor):
            raise HTTPException(
                403,
                "Solo un administrador o el autor de la impresión en curso puede usar este control.",
            )

    ok, salida = _ejecutar_orden(orden)
    mapa_evento = {
        "pause": "impresion_pausada",
        "resume": "impresion_reanudada",
        "cancel": "impresion_cancelada",
        "stop": "impresora_stop",
        "restart": "impresora_restart",
    }
    detalle: dict[str, Any] = {"ok": ok}
    if activa:
        detalle["archivo"] = activa["datos"].get("archivo", "")
    _registrar(actor, mapa_evento[orden], detalle)

    if orden == "cancel" and ok and activa and not COMPROBAR_IMPRESION:
        _archivar_impresion_activa(activa["id"], activa["carpeta"], activa["datos"], "cancelled")

    return {"ok": ok, "salida": salida}


@app.post("/api/pedidos")
async def crear(request: Request, actor: auth.Actor = Depends(auth.requerir_miembro)):
    form = await request.form()
    datos = dict(form)
    archivo = datos.pop("archivo", None)
    nombre = getattr(archivo, "filename", "") or ""
    if not nombre.lower().endswith(".gcode"):
        raise HTTPException(400, "Solo se admiten archivos .gcode")

    ident = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    carpeta = PEDIDOS / ident
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / "pieza.gcode"

    total = 0
    try:
        with destino.open("wb") as f:
            while True:
                trozo = await archivo.read(1024 * 1024)
                if not trozo:
                    break
                total += len(trozo)
                if total > MAX_GCODE_BYTES:
                    raise HTTPException(413, f"El archivo supera el límite de {MAX_GCODE_BYTES // (1024 * 1024)} MB.")
                f.write(trozo)
    except HTTPException:
        shutil.rmtree(carpeta, ignore_errors=True)
        raise
    finally:
        await archivo.close()

    datos.pop("avanzado", None)
    datos_guardados = {
        "archivo": os.path.basename(nombre),
        "fecha": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "autor_id": actor.id,
        "autor_nombre": actor.etiqueta,
        **{k: str(v) for k, v in datos.items()},
    }
    (carpeta / "datos.json").write_text(json.dumps(datos_guardados, ensure_ascii=False), encoding="utf-8")
    _registrar(
        actor,
        "pedido_enviado",
        {
            "archivo": datos_guardados["archivo"],
            "filamento": f'{datos_guardados.get("material", "")} {datos_guardados.get("color", "")}'.strip(),
            "urgencia": datos_guardados.get("urgencia", "Normal"),
        },
    )
    return {"id": ident}


@app.get("/api/pedidos")
def listar(_admin: auth.Actor = Depends(auth.requerir_admin)):
    return [
        {"id": p.parent.name, "datos": json.loads(p.read_text(encoding="utf-8"))}
        for p in sorted(PEDIDOS.glob("*/datos.json"), reverse=True)
    ]


@app.get("/api/pedidos/{ident}/gcode")
def gcode(ident: str, _admin: auth.Actor = Depends(auth.requerir_admin)):
    ruta = PEDIDOS / ident / "pieza.gcode"
    if not _ident_valido(ident) or not ruta.is_file():
        raise HTTPException(404)
    return FileResponse(ruta)


@app.post("/api/pedidos/{ident}/aceptar")
def aceptar(ident: str, admin: auth.Actor = Depends(auth.requerir_admin)):
    origen = PEDIDOS / ident
    if not _ident_valido(ident) or not origen.is_dir():
        raise HTTPException(404)
    datos = json.loads((origen / "datos.json").read_text(encoding="utf-8"))
    nombre_remoto = f"{ident}_{_nombre_seguro(datos['archivo'])}"

    ok = True
    salida = "Archivo subido a Moonraker."
    try:
        creality.subir_impresion(str(origen / "pieza.gcode"), imprimir=False, nombre_remoto=nombre_remoto)
    except requests.RequestException as exc:
        ok = False
        salida = f"No se pudo subir el archivo a Moonraker: {exc}"
        if COMPROBAR_IMPRESION:
            raise HTTPException(502, salida) from exc

    datos["moonraker_filename"] = nombre_remoto
    datos["aceptado_por"] = admin.etiqueta
    (origen / "datos.json").write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    shutil.move(str(origen), str(ACEPTADOS / ident))
    _registrar(
        admin,
        "pedido_aceptado",
        {"archivo": datos["archivo"], "autor": datos.get("autor_nombre", "")},
    )
    return {"ok": ok, "salida": salida, "moonraker_filename": nombre_remoto}


@app.delete("/api/pedidos/{ident}")
def rechazar(ident: str, admin: auth.Actor = Depends(auth.requerir_admin)):
    origen = PEDIDOS / ident
    if not _ident_valido(ident) or not origen.is_dir():
        raise HTTPException(404)
    datos = json.loads((origen / "datos.json").read_text(encoding="utf-8"))
    shutil.rmtree(origen)
    _registrar(
        admin,
        "pedido_rechazado",
        {"archivo": datos.get("archivo", ""), "autor": datos.get("autor_nombre", "")},
    )
    return {"ok": True}


@app.get("/api/visor/activo")
def visor_activo(actor: auth.Actor = Depends(auth.requerir_miembro)):
    activa = reconciliar_impresion_activa()
    if activa is None:
        raise HTTPException(404, "No hay ninguna impresión en curso.")
    es_autor = activa["datos"].get("autor_id") == actor.id
    if not (actor.es_admin or es_autor):
        raise HTTPException(403, "Solo el autor de la impresión en curso o un admin puede acceder al visor activo.")
    datos_publicos = {
        k: v
        for k, v in activa["datos"].items()
        if k not in ("autor_id", "moonraker_filename")
    }
    return {
        "id": activa["id"],
        "datos": datos_publicos,
        "estado": activa["estado_moonraker"],
        "progreso": round(activa["progreso"] * 100, 1),
        "duracion": int(activa["duracion"]),
        "es_autor": es_autor,
    }


@app.get("/api/visor/activo/gcode")
def visor_activo_gcode(actor: auth.Actor = Depends(auth.requerir_miembro)):
    activa = reconciliar_impresion_activa()
    if activa is None:
        raise HTTPException(404, "No hay ninguna impresión en curso.")
    es_autor = activa["datos"].get("autor_id") == actor.id
    if not (actor.es_admin or es_autor):
        raise HTTPException(403, "Solo el autor de la impresión en curso o un admin puede descargar este G-code.")
    ruta = activa["carpeta"] / "pieza.gcode"
    if not ruta.is_file():
        raise HTTPException(404)
    return FileResponse(ruta)


@app.post("/api/libre/{valor}")
def marcar_libre(valor: bool, admin: auth.Actor = Depends(auth.requerir_admin)):
    reconciliar_impresion_activa()
    if valor and not impresora_parada():
        raise HTTPException(409, "La impresora no está parada")
    guardar_estado({**estado(), "libre": valor})
    _registrar(admin, "impresora_libre" if valor else "impresora_ocupada")
    return {"ok": True}


@app.post("/api/cola/{ident}/empezado")
def empezado(ident: str, admin: auth.Actor = Depends(auth.requerir_admin)):
    origen = ACEPTADOS / ident
    if not _ident_valido(ident) or not origen.is_dir():
        raise HTTPException(404)
    reconciliar_impresion_activa()
    e = estado()
    if not e["libre"]:
        raise HTTPException(409, "La impresora no está libre")
    if not impresora_parada():
        raise HTTPException(409, "La impresora no está parada")

    datos = json.loads((origen / "datos.json").read_text(encoding="utf-8"))
    nombre_remoto = datos.get("moonraker_filename") or f"{ident}_{_nombre_seguro(datos['archivo'])}"
    datos["moonraker_filename"] = nombre_remoto

    try:
        creality.iniciar_impresion_remota(nombre_remoto)
    except requests.RequestException as exc:
        try:
            creality.subir_impresion(str(origen / "pieza.gcode"), imprimir=True, nombre_remoto=nombre_remoto)
        except requests.RequestException as exc2:
            if COMPROBAR_IMPRESION:
                raise HTTPException(502, f"No se pudo lanzar la impresión en Moonraker: {exc2}") from exc2

    duracion, _ = leer_gcode((origen / "pieza.gcode").read_text(errors="ignore"))
    if duracion and duracion >= LARGA and not 9 <= datetime.now().hour < 22:
        e["noche"] = (datetime.now() - timedelta(hours=9)).date().isoformat()

    (origen / "datos.json").write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    IMPRIMIENDO.mkdir(parents=True, exist_ok=True)
    shutil.move(str(origen), str(IMPRIMIENDO / ident))
    guardar_estado({**e, "libre": False, "pedido_activo": ident})
    _registrar(
        admin,
        "impresion_iniciada",
        {"archivo": datos.get("archivo", ""), "autor": datos.get("autor_nombre", "")},
    )
    return {"ok": True, "pedido_activo": ident}


@app.get("/api/cola")
def ver_cola(actor: auth.Actor | None = Depends(auth.obtener_actor_suave)):
    activa = reconciliar_impresion_activa()
    trabajos, sin_tiempo = [], []
    for p in ACEPTADOS.glob("*/datos.json"):
        d = json.loads(p.read_text(encoding="utf-8"))
        duracion, gramos = leer_gcode((p.parent / "pieza.gcode").read_text(errors="ignore"))
        if not duracion:
            sin_tiempo.append(d["archivo"])
            continue
        trabajos.append(
            {
                "id": p.parent.name,
                "archivo": d["archivo"],
                "urgencia": d["urgencia"],
                "filamento": f'{d["material"]} {d["color"]}',
                "pedido": datetime.strptime(d["fecha"], "%d/%m/%Y %H:%M"),
                "duracion": duracion,
                "gramos": gramos,
                **({"autor": d.get("autor_nombre", "")} if actor and actor.es_admin else {}),
            }
        )
    e = estado()
    noches = {date.fromisoformat(e["noche"])} if e["noche"] else set()
    plan = planificar(trabajos, cargado(), datetime.now(), noches)
    parada = impresora_parada()

    imprimiendo = None
    if activa is not None:
        es_autor = bool(actor and activa["datos"].get("autor_id") == actor.id)
        imprimiendo = {
            "estado": activa["estado_moonraker"],
            "progreso": round(activa["progreso"] * 100, 1),
            "es_autor": es_autor,
            **(
                {"archivo": activa["datos"].get("archivo", "")}
                if actor and (actor.es_admin or es_autor)
                else {}
            ),
        }

    return {
        "parada": parada,
        "libre": e["libre"] and parada,
        "cargado": cargado(),
        "imprimiendo": imprimiendo,
        "plan": plan,
        "sin_tiempo": sin_tiempo,
    }


@app.post("/api/filamento")
def cambiar_filamento(datos: dict, admin: auth.Actor = Depends(auth.requerir_admin)):
    valor = str(datos.get("filamento", ""))
    if not re.fullmatch(r"(PLA|PETG|ABS|TPU) \w+", valor):
        raise HTTPException(400)
    anterior = cargado()
    FILAMENTO.write_text(json.dumps({"filamento": valor}, ensure_ascii=False), encoding="utf-8")
    _registrar(admin, "filamento_cambiado", {"anterior": anterior, "nuevo": valor})
    return {"ok": True}


@app.get("/api/cola/historial")
def ver_historial(
    limit: int = Query(default=50, ge=1, le=200),
    _admin: auth.Actor = Depends(auth.requerir_admin),
):
    return {"eventos": listar_eventos(HISTORIAL_DB, limit=limit)}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=5000)
