"""Orden de impresión según la sección 6 del PDF."""
import re
from datetime import datetime, time, timedelta

INICIO_DIA, INICIO_NOCHE = time(9), time(22)
LARGA = timedelta(hours=5)
ADELANTAR_DESDE = time(11)
MARGEN = timedelta(minutes=15)
FORZAR = timedelta(days=2)


def leer_gcode(texto):
    """Devuelve (duración, gramos); None si el archivo no lo trae."""
    t = re.search(r"; (?:estimated printing time \(normal mode\) =|.*total estimated time:)([^\n;]+)", texto)
    g = re.search(r"; (?:total )?filament used \[g\] *[=:] *([\d.]+)", texto)
    duracion = None
    if t:
        seg = {"d": 86400, "h": 3600, "m": 60, "s": 1}
        total = sum(int(n) * seg[u] for n, u in re.findall(r"(\d+)\s*([dhms])", t[1]))
        duracion = timedelta(seconds=total) if total else None
    return duracion, float(g[1]) if g else None


def puntos(j, cargado, ahora):
    horas = max(0, int((ahora - j["pedido"]).total_seconds() // 3600))
    return ({"Urgente": 50, "Sin prisa": -10}.get(j["urgencia"], 0)
            + (20 if j["filamento"] == cargado else 0)
            + (10 if j["duracion"] < timedelta(minutes=30) else 0)
            + 2 * horas)


def planificar(trabajos, cargado, ahora, noches_usadas=()):
    quedan, plan, noches, t = list(trabajos), [], set(noches_usadas), ahora

    def mejor(lista):
        return max(lista, key=lambda j: (puntos(j, cargado, t), t - j["pedido"]))

    while quedan:
        de_dia = INICIO_DIA <= t.time() < INICIO_NOCHE
        noche = (t - timedelta(hours=9)).date()
        largas = [j for j in quedan if j["duracion"] >= LARGA]
        j = None
        if de_dia:
            cortas = [j for j in quedan if j["duracion"] < LARGA]
            if cortas:
                viejas = [j for j in cortas if t - j["pedido"] > FORZAR]
                mismas = [j for j in cortas if j["filamento"] == cargado]
                j = mejor(viejas or mismas or cortas)
            else:  # sin trabajos cortos: adelantar uno largo que acabe antes de las 22:00
                desde = max(t, datetime.combine(t.date(), ADELANTAR_DESDE))
                limite = datetime.combine(t.date(), INICIO_NOCHE)
                caben = [j for j in largas if j["filamento"] == cargado
                         and desde + j["duracion"] + MARGEN <= limite]
                if caben:
                    if t < desde:  # antes de las 11 se espera por si piden algo
                        t = desde
                        continue
                    j = mejor(caben)
        elif largas and noche not in noches:
            viejas = [j for j in largas if t - j["pedido"] > FORZAR]
            j = mejor(viejas or largas)
            noches.add(noche)
        if j is None:  # esperar a la siguiente franja
            if de_dia:
                t = datetime.combine(t.date(), INICIO_NOCHE)
            else:
                dia = t.date() + timedelta(days=1 if t.time() >= INICIO_NOCHE else 0)
                t = datetime.combine(dia, INICIO_DIA)
            continue
        quedan.remove(j)
        fin = t + j["duracion"]
        plan.append({**j, "inicio": t, "fin": fin, "puntos": puntos(j, cargado, t),
                     "cambio": j["filamento"] != cargado, "cola": "Noche" if j["duracion"] >= LARGA else "Día"})
        cargado, t = j["filamento"], fin
    return plan
