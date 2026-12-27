"""Pruebas automatizadas de RBAC, impresión activa del autor, COMPROBAR_IMPRESION y auditoría admin."""
from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

WEB_DIR = Path(__file__).resolve().parents[1] / "src" / "web"
if str(WEB_DIR) not in sys.path:
    sys.path.insert(0, str(WEB_DIR))

os.environ.setdefault("SUPABASE_ANON_KEY", "test-anon-key")
os.environ.setdefault("COMPROBAR_IMPRESION", "true")

import auth  # noqa: E402
import creality  # noqa: E402
import web_creality  # noqa: E402

SAMPLE_GCODE = (
    "; estimated printing time (normal mode) = 45m 0s\n"
    "; filament used [g] = 12.5\n"
    "G90\nM83\n;TYPE:Outer wall\nG0 X100 Y100 Z0.2\nG1 X120 Y100 E1.2 F1800\n"
).encode("utf-8")

ADMIN = auth.Actor(id="u-admin", email="admin@coredumped.es", username="junta", display_name="Junta", roles=("admin", "member", "user"))
PRINT_ADMIN = auth.Actor(id="u-padmin", email="impresora@coredumped.es", username="encargado3d", display_name="Encargado 3D", roles=("member", "print-admin", "user"))
MEMBER_A = auth.Actor(id="u-alice", email="alice@upm.es", username="alice", display_name="Alice", roles=("member", "user"))
MEMBER_B = auth.Actor(id="u-bob", email="bob@upm.es", username="bob", display_name="Bob", roles=("member", "user"))
BASIC_USER = auth.Actor(id="u-carol", email="carol@upm.es", username="carol", display_name="Carol", roles=("user",))

TOKENS = {
    "tok-admin": ADMIN,
    "tok-padmin": PRINT_ADMIN,
    "tok-alice": MEMBER_A,
    "tok-bob": MEMBER_B,
    "tok-carol": BASIC_USER,
}


def fake_verificar_token(token: str) -> auth.Actor:
    actor = TOKENS.get(token)
    if actor is None:
        from fastapi import HTTPException
        raise HTTPException(401, "Token inválido")
    return actor


def hdr(token: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"} if token else {}


class TestPrintBridgeRBAC(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        web_creality.COMPROBAR_IMPRESION = True
        web_creality.ROOT_PATH = "/impresora"
        web_creality.configurar_rutas(Path(self.tmp.name))
        auth.limpiar_cache_auth()

        self.moonraker_state = {
            "state": "standby",
            "total_duration": 0.0,
            "progress": 0.0,
            "filename": "",
        }
        self.uploaded_files: list[str] = []
        self.started_files: list[str] = []
        self.commands_called: list[str] = []

        self.patches = [
            patch.object(auth, "verificar_token", side_effect=fake_verificar_token),
            patch.object(creality, "recibir_info_cabezal", return_value=(205.0, 210.0, 0.5)),
            patch.object(creality, "recibir_info_camilla", return_value=(60.0, 60.0, 0.2)),
            patch.object(creality, "recibir_estado_impresion", side_effect=lambda: dict(self.moonraker_state)),
            patch.object(creality, "subir_impresion", side_effect=self._fake_upload),
            patch.object(creality, "iniciar_impresion_remota", side_effect=self._fake_start),
            patch.object(creality, "pausa", side_effect=lambda: self._fake_cmd("pause")),
            patch.object(creality, "resume", side_effect=lambda: self._fake_cmd("resume")),
            patch.object(creality, "cancel", side_effect=lambda: self._fake_cmd("cancel")),
            patch.object(creality, "stop", side_effect=lambda: self._fake_cmd("stop")),
            patch.object(creality, "restart", side_effect=lambda: self._fake_cmd("restart")),
        ]
        for p in self.patches:
            p.start()

        self.client = TestClient(web_creality.app)

    def tearDown(self) -> None:
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def _fake_upload(self, ruta: str, imprimir: bool = False, nombre_remoto: str | None = None):
        nombre = nombre_remoto or os.path.basename(ruta)
        self.uploaded_files.append(nombre)
        if imprimir:
            self._fake_start(nombre)
        return {"upload": {"ok": True}, "start": None, "filename": nombre}

    def _fake_start(self, nombre: str):
        self.started_files.append(nombre)
        self.moonraker_state["state"] = "printing"
        self.moonraker_state["filename"] = nombre
        self.moonraker_state["progress"] = 0.25
        return {"ok": True}

    def _fake_cmd(self, cmd: str):
        self.commands_called.append(cmd)
        if cmd == "pause":
            self.moonraker_state["state"] = "paused"
        elif cmd == "resume":
            self.moonraker_state["state"] = "printing"
        elif cmd == "cancel":
            self.moonraker_state["state"] = "cancelled"
        return {"ok": True}

    def test_subpath_and_anon_permissions(self) -> None:
        self.assertEqual(self.client.get("/impresora/healthz").status_code, 200)
        self.assertEqual(self.client.get("/impresora/").status_code, 200)
        r_css = self.client.get("/impresora/static/styles.css")
        self.assertEqual(r_css.status_code, 200)
        self.assertIn("text/css", r_css.headers.get("content-type", ""))
        self.assertEqual(self.client.get("/impresora/api/cola").status_code, 200)
        # Telemetría pública solo lectura
        r_ext = self.client.post("/impresora/api/impresora/extruder")
        self.assertEqual(r_ext.status_code, 200)
        self.assertTrue(r_ext.json()["ok"])

        # Anon bloqueado en escritura, visor, controles e historial
        self.assertEqual(self.client.get("/impresora/api/cola/historial").status_code, 401)
        self.assertEqual(self.client.get("/impresora/api/pedidos").status_code, 401)
        self.assertEqual(self.client.post("/impresora/api/impresora/pause").status_code, 401)
        self.assertEqual(self.client.post("/impresora/api/filamento", json={"filamento": "PLA Negro"}).status_code, 401)

    def test_full_lifecycle_rbac_owner_visor_and_admin_only_history(self) -> None:
        # 1. Alice (member) envía pedido
        r_post = self.client.post(
            "/impresora/api/pedidos",
            headers=hdr("tok-alice"),
            data={
                "material": "PLA",
                "color": "Negro",
                "tiempo": "45 min",
                "gramos": "12.5",
                "soporte": "Ninguno",
                "urgencia": "Normal",
            },
            files={"archivo": ("soporte.gcode", io.BytesIO(SAMPLE_GCODE), "application/octet-stream")},
        )
        self.assertEqual(r_post.status_code, 200)
        ident = r_post.json()["id"]

        # 2. Member NO puede ver historial de cola, ni listar/aceptar pedidos, ni cambiar filamento/libre
        self.assertEqual(self.client.get("/impresora/api/cola/historial", headers=hdr("tok-alice")).status_code, 403)
        self.assertEqual(self.client.get("/impresora/api/pedidos", headers=hdr("tok-alice")).status_code, 403)
        self.assertEqual(self.client.post(f"/impresora/api/pedidos/{ident}/aceptar", headers=hdr("tok-alice")).status_code, 403)
        self.assertEqual(self.client.post("/impresora/api/filamento", headers=hdr("tok-alice"), json={"filamento": "PLA Negro"}).status_code, 403)
        self.assertEqual(self.client.post("/impresora/api/libre/true", headers=hdr("tok-alice")).status_code, 403)
        self.assertEqual(self.client.post("/impresora/api/impresora/pause", headers=hdr("tok-alice")).status_code, 403)

        # 3. Admin acepta pedido (se sube con nombre único {ident}_soporte.gcode)
        r_acc = self.client.post(f"/impresora/api/pedidos/{ident}/aceptar", headers=hdr("tok-admin"))
        self.assertEqual(r_acc.status_code, 200)
        self.assertEqual(self.uploaded_files[-1], f"{ident}_soporte.gcode")

        # 4. COMPROBAR_IMPRESION=True bloquea confirmar libre si Moonraker está imprimiendo
        self.moonraker_state["state"] = "printing"
        self.assertEqual(self.client.post("/impresora/api/libre/true", headers=hdr("tok-admin")).status_code, 409)
        self.moonraker_state["state"] = "standby"
        self.assertEqual(self.client.post("/impresora/api/libre/true", headers=hdr("tok-admin")).status_code, 200)

        # 5. Admin cambia filamento e inicia la impresión de Alice
        self.assertEqual(
            self.client.post("/impresora/api/filamento", headers=hdr("tok-admin"), json={"filamento": "PLA Negro"}).status_code,
            200,
        )
        self.assertEqual(self.client.post(f"/impresora/api/cola/{ident}/empezado", headers=hdr("tok-admin")).status_code, 200)
        self.assertEqual(self.started_files[-1], f"{ident}_soporte.gcode")

        # 6. Ahora Alice tiene impresión activa: puede ver /api/sesion (es_autor=True), /api/visor/activo y pausar/reanudar
        r_ses_alice = self.client.get("/impresora/api/sesion", headers=hdr("tok-alice")).json()
        self.assertTrue(r_ses_alice["impresion_activa"]["es_autor"])
        self.assertEqual(self.client.get("/impresora/api/visor/activo", headers=hdr("tok-alice")).status_code, 200)
        self.assertEqual(self.client.get("/impresora/api/visor/activo/gcode", headers=hdr("tok-alice")).status_code, 200)
        self.assertEqual(self.client.post("/impresora/api/impresora/pause", headers=hdr("tok-alice")).status_code, 200)
        self.assertEqual(self.client.post("/impresora/api/impresora/resume", headers=hdr("tok-alice")).status_code, 200)

        # Pero Alice sigue sin poder ejecutar stop/restart, ni ver historial de cola
        self.assertEqual(self.client.post("/impresora/api/impresora/stop", headers=hdr("tok-alice")).status_code, 403)
        self.assertEqual(self.client.post("/impresora/api/impresora/restart", headers=hdr("tok-alice")).status_code, 403)
        self.assertEqual(self.client.get("/impresora/api/cola/historial", headers=hdr("tok-alice")).status_code, 403)

        # Bob (otro member) NO puede acceder al visor activo ni pausar la impresión de Alice
        self.assertEqual(self.client.get("/impresora/api/visor/activo", headers=hdr("tok-bob")).status_code, 403)
        self.assertEqual(self.client.post("/impresora/api/impresora/pause", headers=hdr("tok-bob")).status_code, 403)

        # 7. Cuando Alice cancela (Moonraker pasa a cancelled), el permiso temporal expira automáticamente
        self.assertEqual(self.client.post("/impresora/api/impresora/cancel", headers=hdr("tok-alice")).status_code, 200)
        self.assertEqual(self.client.get("/impresora/api/visor/activo", headers=hdr("tok-alice")).status_code, 404)
        self.assertEqual(self.client.post("/impresora/api/impresora/pause", headers=hdr("tok-alice")).status_code, 403)

        # 8. Admin consulta el historial de cola y verifica que están todos los eventos con sus usuarios exactos
        r_hist = self.client.get("/impresora/api/cola/historial", headers=hdr("tok-admin"))
        self.assertEqual(r_hist.status_code, 200)
        eventos = r_hist.json()["eventos"]
        acciones_usuarios = [(e["accion"], e["usuario_nombre"]) for e in eventos]
        self.assertIn(("pedido_enviado", "@alice"), acciones_usuarios)
        self.assertIn(("pedido_aceptado", "@junta"), acciones_usuarios)
        self.assertIn(("impresora_libre", "@junta"), acciones_usuarios)
        self.assertIn(("filamento_cambiado", "@junta"), acciones_usuarios)
        self.assertIn(("impresion_iniciada", "@junta"), acciones_usuarios)
        self.assertIn(("impresion_pausada", "@alice"), acciones_usuarios)
        self.assertIn(("impresion_cancelada", "@alice"), acciones_usuarios)

    def test_user_and_print_admin_roles(self) -> None:
        # 1. Usuario básico ('user') puede enviar pedidos a la cola pero no administrar
        r_post = self.client.post(
            "/impresora/api/pedidos",
            headers=hdr("tok-carol"),
            data={
                "material": "PLA",
                "color": "Blanco",
                "tiempo": "30 min",
                "gramos": "8.0",
                "soporte": "Ninguno",
                "urgencia": "Normal",
            },
            files={"archivo": ("llavero.gcode", io.BytesIO(SAMPLE_GCODE), "application/octet-stream")},
        )
        self.assertEqual(r_post.status_code, 200)
        ident = r_post.json()["id"]
        self.assertEqual(self.client.post(f"/impresora/api/pedidos/{ident}/aceptar", headers=hdr("tok-carol")).status_code, 403)
        self.assertEqual(self.client.get("/impresora/api/cola/historial", headers=hdr("tok-carol")).status_code, 403)

        # 2. print-admin tiene es_admin=True y acceso completo a la impresora e historial
        r_ses_pa = self.client.get("/impresora/api/sesion", headers=hdr("tok-padmin")).json()
        self.assertTrue(r_ses_pa["usuario"]["es_admin"])
        self.assertIn("print-admin", r_ses_pa["usuario"]["roles"])
        self.assertEqual(self.client.post(f"/impresora/api/pedidos/{ident}/aceptar", headers=hdr("tok-padmin")).status_code, 200)
        self.assertEqual(self.client.post("/impresora/api/libre/true", headers=hdr("tok-padmin")).status_code, 200)
        self.assertEqual(
            self.client.post("/impresora/api/filamento", headers=hdr("tok-padmin"), json={"filamento": "PLA Blanco"}).status_code,
            200,
        )
        self.assertEqual(self.client.post(f"/impresora/api/cola/{ident}/empezado", headers=hdr("tok-padmin")).status_code, 200)

        # 3. Carol ('user') controla su propia impresión activa, pero no órdenes críticas
        self.assertEqual(self.client.get("/impresora/api/visor/activo", headers=hdr("tok-carol")).status_code, 200)
        self.assertEqual(self.client.post("/impresora/api/impresora/pause", headers=hdr("tok-carol")).status_code, 200)
        self.assertEqual(self.client.post("/impresora/api/impresora/stop", headers=hdr("tok-carol")).status_code, 403)
        self.assertEqual(self.client.post("/impresora/api/impresora/cancel", headers=hdr("tok-carol")).status_code, 200)

        # 4. print-admin puede ejecutar órdenes críticas y consultar historial (registrado con rol print-admin)
        self.assertEqual(self.client.post("/impresora/api/impresora/stop", headers=hdr("tok-padmin")).status_code, 200)
        r_hist = self.client.get("/impresora/api/cola/historial", headers=hdr("tok-padmin"))
        self.assertEqual(r_hist.status_code, 200)
        eventos = r_hist.json()["eventos"]
        self.assertTrue(any(e["accion"] == "pedido_aceptado" and e["rol"] == "print-admin" for e in eventos))
        self.assertTrue(any(e["accion"] == "pedido_enviado" and e["rol"] == "user" for e in eventos))


if __name__ == "__main__":
    unittest.main()
