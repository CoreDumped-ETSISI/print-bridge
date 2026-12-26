# PrintBridge
> Permite a los miembros de la asociación imprimir en 3D de forma remota, sin tener que estar presentes.

**Estado:** Activo · No busca miembros · https://github.com/CoreDumped-ETSISI/project-catalog/issues/18
**Área:** Computadores

## ¿Qué es?
Una impresora 3D Creality CR-10 V2 conectada a una Raspberry Pi 3B con Klipper, y una página web para usarla integrada en `https://coredumped.etsisi.upm.es/impresora/`. Un miembro inicia sesión en la web principal de Core Dumped, sube un archivo `.gcode` y, una vez aceptado por un administrador, el archivo pasa a la cola planificada.

La web se comunica con la impresora mediante `src/web/creality.py` usando la API de Moonraker y valida las sesiones y roles (`member` / `admin`) contra `2026-supabase-backend`.

## Permisos y roles
- **Visitante sin sesión:** puede consultar temperaturas/estado y la cola de impresión en modo solo lectura.
- **Miembro autenticado (`member`):** puede subir pedidos `.gcode` y ver la cola. Mientras **su propia impresión está sucediendo en ese momento** en Moonraker, obtiene acceso temporal al `Visor` para ver su pieza activa y usar `Pausa`, `Reanudar` y `Cancel`.
- **Administrador (`admin`):** gestiona pedidos pendientes (`Aceptar` / `Rechazar`), confirma impresora libre/ocupada, cambia el filamento cargado, inicia impresiones desde la cola, consulta el registro de cambios (`cola.log`) con usuario y dispone de todos los controles (`Stop` y `Restart` incluidos).

## Requisitos
- Python 3.13+ (`pip install -r requirements.txt`) o Docker + Docker Compose
- Raspberry Pi 3B con MainsailOS (Klipper + Moonraker + Mainsail)
- Impresora conectada a la Raspberry Pi por USB, y esta alcanzable por red (`MOONRAKER_URL`)
- Antes de enviar un archivo, lamínalo con el perfil de OrcaSlicer que está en `docs/` (ver [PROFILE.md](docs/PROFILE.md)).

## Despliegue con Docker (producción en `core-server`)
```bash
cp .env.example .env
chmod 600 .env
# Rellenar MOONRAKER_URL y SUPABASE_ANON_KEY (COMPROBAR_IMPRESION=true por defecto)
docker compose up -d --build
curl -fsS http://127.0.0.1:8095/healthz
```

El Nginx del host publica la aplicación bajo `https://coredumped.etsisi.upm.es/impresora/` compartiendo el mismo origen que la web principal para reutilizar la sesión de Supabase almacenada en `localStorage` sin cookies wildcard.

## Desarrollo local y tests
```bash
pip install -r requirements.txt
python3 -m unittest discover -s tests -v
# Arranque local:
COMPROBAR_IMPRESION=false python3 src/web/web_creality.py
```

Para probar solo el script CLI de la impresora, sin la web:
```bash
MOONRAKER_URL=http://creality.local python3 src/web/creality.py --extruder
MOONRAKER_URL=http://creality.local python3 src/web/creality.py --subir pieza.gcode
MOONRAKER_URL=http://creality.local python3 src/web/creality.py --imprimir pieza.gcode
```

## Estructura
- `src/web/` — aplicación FastAPI (`web_creality.py`), cliente Moonraker (`creality.py`), planificador (`cola.py`), autenticación Supabase (`auth.py`), auditoría SQLite (`historial.py`) y estáticos (`static/`).
- `tests/` — pruebas automatizadas de RBAC, impresión activa del autor y auditoría.
- `docs/` — perfil de OrcaSlicer necesario para imprimir, con su guía.

## Cómo contribuir
Lee [CONTRIBUTING.md](CONTRIBUTING.md) y busca issues con la etiqueta `good first issue`.

## Equipo
- Responsable: @hlperez73
- Miembros: @hlperez73 @adriansantor @Thetigri

## Licencia
GPL-3.0 · ver [LICENSE](LICENSE) · Proyecto de Core Dumped (ETSISI, UPM)
