"""Cliente HTTP para Moonraker (Klipper) de la impresora Creality CR-10 V2."""
import argparse
import os
import requests

TIMEOUT_CONSULTA = (3, 10)
TIMEOUT_ORDEN = (3, 15)
TIMEOUT_SUBIDA = (3, 120)


def obtener_url() -> str:
    """Devuelve la URL base de Moonraker (configurable por MOONRAKER_URL)."""
    return os.getenv("MOONRAKER_URL", "http://creality.local").rstrip("/")


def _leer_json(respuesta: requests.Response):
    respuesta.raise_for_status()
    try:
        return respuesta.json()
    except ValueError:
        return {"ok": True, "texto": respuesta.text}


def recibir_info_cabezal():
    r = requests.get(
        f"{obtener_url()}/printer/objects/query?extruder",
        timeout=TIMEOUT_CONSULTA,
    )
    cabezal = _leer_json(r)["result"]["status"]["extruder"]
    return cabezal["temperature"], cabezal["target"], cabezal["power"]


def recibir_info_camilla():
    r = requests.get(
        f"{obtener_url()}/printer/objects/query?heater_bed",
        timeout=TIMEOUT_CONSULTA,
    )
    camilla = _leer_json(r)["result"]["status"]["heater_bed"]
    return camilla["temperature"], camilla["target"], camilla["power"]


def recibir_estado_impresion() -> dict:
    """Devuelve el estado completo de print_stats + display_status incluyendo filename."""
    r = requests.get(
        f"{obtener_url()}/printer/objects/query?print_stats&display_status",
        timeout=TIMEOUT_CONSULTA,
    )
    impreso = _leer_json(r)["result"]["status"]
    stats = impreso.get("print_stats", {})
    display = impreso.get("display_status", {})
    return {
        "state": str(stats.get("state", "unknown")),
        "total_duration": float(stats.get("total_duration", 0.0) or 0.0),
        "progress": float(display.get("progress", 0.0) or 0.0),
        "filename": str(stats.get("filename", "") or ""),
    }


def recibir_info_impresion():
    """Compatible con CLI: devuelve (state, total_duration, progress)."""
    estado = recibir_estado_impresion()
    return estado["state"], estado["total_duration"], estado["progress"]


def comandos(comando: str):
    """Envia un comando G-code a Moonraker (por ejemplo G28)."""
    r = requests.post(
        f"{obtener_url()}/printer/gcode/script",
        json={"script": comando},
        timeout=(3, 600),
    )
    return _leer_json(r)


def pausa():
    r = requests.post(f"{obtener_url()}/printer/print/pause", timeout=TIMEOUT_ORDEN)
    return _leer_json(r)


def cancel():
    r = requests.post(f"{obtener_url()}/printer/print/cancel", timeout=TIMEOUT_ORDEN)
    return _leer_json(r)


def resume():
    r = requests.post(f"{obtener_url()}/printer/print/resume", timeout=TIMEOUT_ORDEN)
    return _leer_json(r)


def stop():
    r = requests.post(f"{obtener_url()}/printer/print/emergency_stop", timeout=TIMEOUT_ORDEN)
    return _leer_json(r)


def restart():
    r = requests.post(f"{obtener_url()}/printer/print/firmware_restart", timeout=TIMEOUT_ORDEN)
    return _leer_json(r)


def iniciar_impresion_remota(nombre_archivo: str):
    """Lanza la impresion en Moonraker de un .gcode ya subido."""
    r = requests.post(
        f"{obtener_url()}/printer/print/start",
        params={"filename": nombre_archivo},
        timeout=TIMEOUT_ORDEN,
    )
    return _leer_json(r)


def subir_impresion(ruta_archivo: str, imprimir: bool = False, nombre_remoto: str | None = None):
    """Sube un .gcode a Moonraker y, si imprimir=True, inicia la impresion."""
    nombre_archivo = nombre_remoto or os.path.basename(ruta_archivo)
    with open(ruta_archivo, "rb") as f:
        r1 = requests.post(
            f"{obtener_url()}/server/files/upload",
            files={"file": (nombre_archivo, f, "application/octet-stream")},
            data={"root": "gcodes"},
            timeout=TIMEOUT_SUBIDA,
        )
    datos_subida = _leer_json(r1)
    datos_inicio = iniciar_impresion_remota(nombre_archivo) if imprimir else None
    return {"upload": datos_subida, "start": datos_inicio, "filename": nombre_archivo}


def _cli():
    parser = argparse.ArgumentParser(description="Control CLI de la impresora Creality (Moonraker)")
    parser.add_argument("--extruder", action="store_true", help="Temperatura, target y potencia del cabezal")
    parser.add_argument("--bed", action="store_true", help="Temperatura, target y potencia de la cama")
    parser.add_argument("--comando", help="Envia un comando G-code, por ejemplo G28")
    parser.add_argument("--subir", help="Sube un archivo .gcode sin imprimirlo")
    parser.add_argument("--imprimir", help="Sube un archivo .gcode y lanza la impresion")
    parser.add_argument("--imprimir-remoto", help="Inicia un archivo .gcode ya subido en Moonraker")
    parser.add_argument("--pause", action="store_true", help="Pausa la impresion")
    parser.add_argument("--cancel", action="store_true", help="Aborta la impresion")
    parser.add_argument("--resume", action="store_true", help="Reanuda la impresion pausada")
    parser.add_argument("--stop", action="store_true", help="Parada de emergencia")
    parser.add_argument("--restart", action="store_true", help="Reinicia el firmware")
    parser.add_argument("--info", action="store_true", help="Estado de impresion, tiempo total y progreso")

    args = parser.parse_args()
    if args.extruder:
        print(recibir_info_cabezal())
    if args.bed:
        print(recibir_info_camilla())
    if args.comando:
        print(comandos(args.comando))
    if args.subir:
        print(subir_impresion(args.subir))
    if args.imprimir:
        print(subir_impresion(args.imprimir, imprimir=True))
    if args.imprimir_remoto:
        print(iniciar_impresion_remota(args.imprimir_remoto))
    if args.cancel:
        print(cancel())
    if args.resume:
        print(resume())
    if args.pause:
        print(pausa())
    if args.stop:
        print(stop())
    if args.restart:
        print(restart())
    if args.info:
        print(recibir_info_impresion())


if __name__ == "__main__":
    _cli()
