"""Web de la impresora. Guarda pedidos en pedidos/; controla la impresora con creality.py."""
import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from cola import LARGA, leer_gcode, planificar

# True: solo se puede marcar la impresora como libre si --info dice que está parada.
# False: no se comprueba y vale con la confirmación de la persona.
COMPROBAR_IMPRESION = False

BASE = Path(__file__).resolve().parent
STATIC = BASE / "static"
PEDIDOS = BASE / "pedidos"
PEDIDOS.mkdir(exist_ok=True)
ACEPTADOS = BASE / "pedidos_aceptados"
ACEPTADOS.mkdir(exist_ok=True)

app = FastAPI()
print("Sirviendo la web desde:", BASE)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


SCRIPT = BASE / "creality.py"
ORDENES = {"info", "extruder", "bed", "pause", "resume", "cancel", "stop", "restart"}


def creality(*args):
    """Ejecuta creality.py y devuelve (ha ido bien, texto)."""
    if not SCRIPT.is_file():
        return False, "No encuentro creality.py en la carpeta web."
    try:
        r = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=BASE, capture_output=True,
                           encoding="utf-8", errors="replace", timeout=120,
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    except subprocess.TimeoutExpired:
        return False, "creality.py tardó demasiado."
    texto = (r.stdout + r.stderr).strip()
    return r.returncode == 0, texto or f"Terminado (código {r.returncode}), sin salida."


@app.middleware("http")
async def solo_esta_web(request: Request, call_next):
    # Que otras páginas abiertas en el navegador no puedan mandar órdenes a la impresora
    origen = request.headers.get("origin")
    if request.method == "POST" and origen and origen.split("//")[-1] != request.headers.get("host"):
        return JSONResponse({"salida": "Petición rechazada."}, status_code=403)
    respuesta = await call_next(request)
    respuesta.headers["Cache-Control"] = "no-store"  # que el navegador no guarde versiones viejas
    return respuesta


@app.post("/api/impresora/{orden}")
def impresora(orden: str):
    if orden not in ORDENES:
        raise HTTPException(404)
    ok, salida = creality(f"--{orden}")
    return {"ok": ok, "salida": salida}


@app.get("/")
def inicio():
    return FileResponse(STATIC / "index.html")


@app.get("/visor")
def visor():
    return FileResponse(STATIC / "visor.html")


@app.post("/api/pedidos")
async def crear(request: Request):
    form = await request.form()
    datos = dict(form)
    archivo = datos.pop("archivo", None)
    nombre = getattr(archivo, "filename", "") or ""
    if not nombre.lower().endswith(".gcode"):
        raise HTTPException(400, "Solo .gcode")
    ident = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    carpeta = PEDIDOS / ident
    carpeta.mkdir()
    with (carpeta / "pieza.gcode").open("wb") as f:
        shutil.copyfileobj(archivo.file, f)
    datos.pop("avanzado", None)
    datos = {"archivo": nombre, "fecha": datetime.now().strftime("%d/%m/%Y %H:%M"), **datos}
    (carpeta / "datos.json").write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    return {"id": ident}


@app.get("/api/pedidos")
def listar():
    return [{"id": p.parent.name, "datos": json.loads(p.read_text(encoding="utf-8"))}
            for p in sorted(PEDIDOS.glob("*/datos.json"), reverse=True)]


@app.get("/api/pedidos/{ident}/gcode")
def gcode(ident: str):
    ruta = PEDIDOS / ident / "pieza.gcode"
    if not re.fullmatch(r"[\d-]+", ident) or not ruta.is_file():
        raise HTTPException(404)
    return FileResponse(ruta)

@app.post("/api/pedidos/{ident}/aceptar")
def aceptar(ident: str):
    origen = PEDIDOS / ident
    if not re.fullmatch(r"[\d-]+", ident) or not origen.is_dir():
        raise HTTPException(404)
    datos = json.loads((origen / "datos.json").read_text(encoding="utf-8"))
    # Se sube con su nombre original, para que no todos se llamen pieza.gcode
    nombre = re.sub(r"[^\w.-]", "_", datos["archivo"])
    with tempfile.TemporaryDirectory() as tmp:
        copia = Path(tmp) / nombre
        shutil.copyfile(origen / "pieza.gcode", copia)
        ok, salida = creality("--subir", str(copia))
    shutil.move(str(origen), str(ACEPTADOS / ident))
    return {"ok": ok, "salida": salida}

FILAMENTO = BASE / "filamento.json"


def cargado():
    if FILAMENTO.is_file():
        return json.loads(FILAMENTO.read_text(encoding="utf-8"))["filamento"]
    return "PLA Blanco"


ESTADO = BASE / "estado.json"
IMPRESOS = BASE / "pedidos_impresos"


def estado():
    if ESTADO.is_file():
        return json.loads(ESTADO.read_text(encoding="utf-8"))
    return {"libre": False, "noche": None}


def guardar_estado(e):
    ESTADO.write_text(json.dumps(e), encoding="utf-8")


def impresora_parada():
    """True solo si creality.py --info dice claramente que no está imprimiendo."""
    if not COMPROBAR_IMPRESION:
        return True
    ok, salida = creality("--info")
    if not ok or re.search(r"\b(printing|paused|error)\b", salida):
        return False
    return bool(re.search(r"\b(standby|complete|cancelled)\b", salida))


@app.post("/api/libre/{valor}")
def marcar_libre(valor: bool):
    if valor and not impresora_parada():
        raise HTTPException(409, "La impresora no está parada")
    guardar_estado({**estado(), "libre": valor})
    return {"ok": True}


@app.post("/api/cola/{ident}/empezado")
def empezado(ident: str):
    origen = ACEPTADOS / ident
    if not re.fullmatch(r"[\d-]+", ident) or not origen.is_dir():
        raise HTTPException(404)
    e = estado()
    if not e["libre"]:
        raise HTTPException(409, "La impresora no está libre")
    duracion, _ = leer_gcode((origen / "pieza.gcode").read_text(errors="ignore"))
    if duracion >= LARGA and not 9 <= datetime.now().hour < 22:
        e["noche"] = (datetime.now() - timedelta(hours=9)).date().isoformat()
    IMPRESOS.mkdir(exist_ok=True)
    shutil.move(str(origen), str(IMPRESOS / ident))
    guardar_estado({**e, "libre": False})
    return {"ok": True}


@app.get("/cola")
def pagina_cola():
    return FileResponse(STATIC / "cola.html")


@app.get("/api/cola")
def ver_cola():
    trabajos, sin_tiempo = [], []
    for p in ACEPTADOS.glob("*/datos.json"):
        d = json.loads(p.read_text(encoding="utf-8"))
        duracion, gramos = leer_gcode((p.parent / "pieza.gcode").read_text(errors="ignore"))
        if not duracion:
            sin_tiempo.append(d["archivo"])
            continue
        trabajos.append({"id": p.parent.name, "archivo": d["archivo"], "urgencia": d["urgencia"],
                         "filamento": f'{d["material"]} {d["color"]}',
                         "pedido": datetime.strptime(d["fecha"], "%d/%m/%Y %H:%M"),
                         "duracion": duracion, "gramos": gramos})
    e = estado()
    noches = {date.fromisoformat(e["noche"])} if e["noche"] else set()
    plan = planificar(trabajos, cargado(), datetime.now(), noches)
    parada = impresora_parada()
    return {"parada": parada, "libre": e["libre"] and parada, "cargado": cargado(), "plan": plan, "sin_tiempo": sin_tiempo}


@app.post("/api/filamento")
def cambiar_filamento(datos: dict):
    valor = str(datos.get("filamento", ""))
    if not re.fullmatch(r"(PLA|PETG|ABS|TPU) \w+", valor):
        raise HTTPException(400)
    FILAMENTO.write_text(json.dumps({"filamento": valor}), encoding="utf-8")
    return {"ok": True}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=5000)
