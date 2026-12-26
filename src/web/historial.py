"""Registro persistente de cambios de la cola de impresión (SQLite WAL)."""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any


def _conectar(ruta_db: Path) -> sqlite3.Connection:
    ruta_db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(ruta_db), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def inicializar_historial(ruta_db: Path) -> None:
    with closing(_conectar(ruta_db)) as conn, conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS eventos_cola (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha TEXT NOT NULL,
                usuario_id TEXT,
                usuario_nombre TEXT NOT NULL,
                rol TEXT NOT NULL,
                accion TEXT NOT NULL,
                detalle TEXT NOT NULL DEFAULT '{}'
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_eventos_cola_id ON eventos_cola(id DESC)")


def registrar_evento(
    ruta_db: Path,
    usuario_id: str | None,
    usuario_nombre: str,
    rol: str,
    accion: str,
    detalle: dict[str, Any] | None = None,
) -> int:
    fecha = datetime.now().astimezone().isoformat(timespec="seconds")
    payload = json.dumps(detalle or {}, ensure_ascii=False)
    with closing(_conectar(ruta_db)) as conn, conn:
        cur = conn.execute(
            """
            INSERT INTO eventos_cola (fecha, usuario_id, usuario_nombre, rol, accion, detalle)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (fecha, usuario_id, usuario_nombre, rol, accion, payload),
        )
        return int(cur.lastrowid or 0)


def listar_eventos(ruta_db: Path, limit: int = 50) -> list[dict[str, Any]]:
    limite = max(1, min(int(limit), 200))
    with closing(_conectar(ruta_db)) as conn:
        filas = conn.execute(
            """
            SELECT id, fecha, usuario_id, usuario_nombre, rol, accion, detalle
            FROM eventos_cola
            ORDER BY id DESC
            LIMIT ?
            """,
            (limite,),
        ).fetchall()
    resultado: list[dict[str, Any]] = []
    for fila in filas:
        try:
            detalle = json.loads(fila["detalle"]) if fila["detalle"] else {}
        except ValueError:
            detalle = {}
        resultado.append(
            {
                "id": fila["id"],
                "fecha": fila["fecha"],
                "usuario_id": fila["usuario_id"],
                "usuario_nombre": fila["usuario_nombre"],
                "rol": fila["rol"],
                "accion": fila["accion"],
                "detalle": detalle,
            }
        )
    return resultado
