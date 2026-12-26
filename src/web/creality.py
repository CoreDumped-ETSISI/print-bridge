import requests
import os
import argparse

url = "http://creality.local"


def recibir_info_cabezal(): 
    cabezal=requests.get(url + "/printer/objects/query?extruder").json()["result"]["status"]["extruder"]
    temperatura=cabezal["temperature"]
    temperatura_deseada=cabezal["target"]
    poder=cabezal["power"]
    return temperatura,temperatura_deseada,poder

def recibir_info_camilla(): 
    camilla=requests.get(url + "/printer/objects/query?heater_bed").json()["result"]["status"]["heater_bed"]
    temperatura=camilla["temperature"]
    temperatura_deseada=camilla["target"]
    poder=camilla["power"]
    return temperatura,temperatura_deseada,poder

def recibir_info_impresion():
    impreso=requests.get(url + "/printer/objects/query?print_stats&display_status").json()["result"]["status"]
    total_time=impreso["print_stats"]["total_duration"]
    state=impreso["print_stats"]["state"]
    porcentage_hecho=impreso["display_status"]["progress"]

    return state,total_time,porcentage_hecho

def comandos(comando):
    """Solo sirve para comando gcode, ejemplo G28"""
    respuesta= requests.post(url + "/printer/gcode/script", json={"script": comando},timeout = 600).json
    return respuesta 

def pausa():
    return requests.post(url + "/printer/print/pause",timeout=10).json

def cancel():
    return requests.post(url + "/printer/print/cancel",timeout=10).json

def resume():
    return requests.post(url + "/printer/print/resume",timeout=10).json

def stop():
    return requests.post(url + "/printer/print/emergency_stop",timeout=10).json

def restart():
    return requests.post(url + "/printer/print/firmware_restart",timeout=10).json


def subir_impresion(ruta_archivo,imprimir = False):
    """Solo recibe .gcode ,y si imprimir es True, lanza la impresion"""
    nombre_archivo=os.path.basename(ruta_archivo)
    with open(ruta_archivo, "rb") as f:
        respuesta1 =requests.post(
            url + "/server/files/upload",
            files={"file": f},
            data={"root": "gcodes"}, 
        )
    if(imprimir):
        respuesta2=requests.post(url + "/printer/print/start", params={"filename": nombre_archivo})
    return respuesta1.json,respuesta2.json


parser = argparse.ArgumentParser(description="Los Comandos possibles")

parser.add_argument("--extruder",action="store_true",help="Recibes la temperatura, el target, y el trabajo que se esta haciendo para calentarse del cabezal")
parser.add_argument("--bed",action="store_true",help="Recibes la temperatura, el target, y el trabajo que se esta haciendo para calentarse de la camilla")
parser.add_argument("--comando",help="Sirve,por ahora, solo para enviar un comando gcode, ejemplo G28")
parser.add_argument("--subir",help="El archivo que quieres subir, no se imprime")
parser.add_argument("--imprimir",help="El archivo que quieres subir, y luego imprimir")

parser.add_argument("--pause",action="store_true",help="Pausa la impresion")
parser.add_argument("--cancel",action="store_true",help="Aborta la impresion totalmente")
parser.add_argument("--resume",action="store_true",help="Reanuda la impresion si pausada")
parser.add_argument("--stop",action="store_true",help="Para totalmente la impresora y todo")
parser.add_argument("--restart",action="store_true",help="Si se cambia algo, o con un stop, reinicia el firmware")

parser.add_argument("--info",action="store_true",help="Recibes el estado de la impresion, el tiempo total, y el porcentaje hecho")

args=parser.parse_args()

if args.extruder:
    print(recibir_info_cabezal())
if args.bed:
    print(recibir_info_camilla())
if args.comando:
    comandos(args.comando)
if args.subir:
    subir_impresion(args.subir)
if args.imprimir:
    subir_impresion(args.imprimir,imprimir=True)
if args.cancel:
    cancel()
if args.resume:
    resume()
if args.pause:
    pausa()
if args.stop:
    stop()
if args.restart:
    restart()
if args.info:
    print(recibir_info_impresion()) 