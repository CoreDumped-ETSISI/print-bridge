"""Verificación de sesiones JWT y roles contra 2026-supabase-backend (solo ANON_KEY pública)."""
from __future__ import annotations

import hashlib
import os
import threading
import time
from dataclasses import dataclass
from urllib.parse import quote

import requests
from fastapi import HTTPException, Request

CACHE_TTL_SEG = 15.0
CACHE_MAX_ENTRADAS = 256
TIMEOUT_AUTH = (3, 8)

_lock = threading.Lock()
_cache: dict[str, tuple[float, "Actor"]] = {}


@dataclass(frozen=True)
class Actor:
    id: str
    email: str | None
    username: str | None
    display_name: str
    roles: tuple[str, ...]

    @property
    def es_admin(self) -> bool:
        return "admin" in self.roles or "print-admin" in self.roles

    @property
    def etiqueta(self) -> str:
        if self.username:
            return f"@{self.username}"
        return self.display_name

    @property
    def rol_principal(self) -> str:
        if "admin" in self.roles:
            return "admin"
        if "print-admin" in self.roles:
            return "print-admin"
        if "editor" in self.roles:
            return "editor"
        if "member" in self.roles:
            return "member"
        return "user"


def supabase_url() -> str:
    return os.getenv("SUPABASE_URL", "https://api.coredumped.etsisi.upm.es").rstrip("/")


def supabase_anon_key() -> str:
    return os.getenv("SUPABASE_ANON_KEY", "").strip()


def limpiar_cache_auth() -> None:
    with _lock:
        _cache.clear()


def _extraer_bearer(request: Request) -> str | None:
    cabecera = request.headers.get("authorization", "")
    if not cabecera.lower().startswith("bearer "):
        return None
    token = cabecera[7:].strip()
    return token or None


def verificar_token(token: str) -> Actor:
    """Valida el JWT contra GoTrue y lee public.user_roles + public.profiles usando RLS del propio usuario."""
    anon = supabase_anon_key()
    base = supabase_url()
    if not anon:
        raise HTTPException(503, "Servicio de autenticación no configurado (falta SUPABASE_ANON_KEY).")

    clave = hashlib.sha256(token.encode("utf-8")).hexdigest()
    ahora = time.monotonic()
    with _lock:
        en_cache = _cache.get(clave)
        if en_cache and en_cache[0] > ahora:
            return en_cache[1]

    headers = {"apikey": anon, "Authorization": f"Bearer {token}"}
    try:
        r_user = requests.get(f"{base}/auth/v1/user", headers=headers, timeout=TIMEOUT_AUTH)
    except requests.RequestException as exc:
        raise HTTPException(503, f"No se pudo contactar con Supabase Auth: {exc}") from exc

    if r_user.status_code in (401, 403):
        raise HTTPException(401, "Sesión inválida o expirada.")
    if not r_user.ok:
        raise HTTPException(503, "Error consultando el servicio de autenticación.")

    user_data = r_user.json()
    uid = user_data.get("id")
    if not uid:
        raise HTTPException(401, "No se pudo identificar al usuario de la sesión.")
    email = user_data.get("email")

    uid_q = quote(str(uid), safe="")
    roles: list[str] = ["user"]
    username: str | None = None
    fallback_name = (
        (user_data.get("user_metadata") or {}).get("display_name")
        or (email.split("@")[0] if isinstance(email, str) and "@" in email else "socio")
    )
    display_name = str(fallback_name)[:80]

    try:
        r_roles = requests.get(
            f"{base}/rest/v1/user_roles?select=role&user_id=eq.{uid_q}",
            headers=headers,
            timeout=TIMEOUT_AUTH,
        )
        if r_roles.ok:
            extraidos = [item["role"] for item in r_roles.json() if isinstance(item, dict) and item.get("role")]
            if extraidos:
                roles = extraidos
        elif r_roles.status_code in (401, 403):
            raise HTTPException(401, "Sesión inválida o expirada.")
    except HTTPException:
        raise
    except requests.RequestException as exc:
        raise HTTPException(503, f"No se pudieron verificar los roles del usuario: {exc}") from exc

    try:
        r_prof = requests.get(
            f"{base}/rest/v1/profiles?select=username,display_name&id=eq.{uid_q}",
            headers=headers,
            timeout=TIMEOUT_AUTH,
        )
        if r_prof.ok:
            filas = r_prof.json()
            if isinstance(filas, list) and filas:
                perfil = filas[0]
                if perfil.get("username"):
                    username = str(perfil["username"])
                if perfil.get("display_name"):
                    display_name = str(perfil["display_name"])
    except requests.RequestException:
        # El perfil es solo para mostrar nombre amigable; no bloquea si ya tenemos roles válidos.
        pass

    actor = Actor(
        id=str(uid),
        email=str(email) if email else None,
        username=username,
        display_name=display_name,
        roles=tuple(sorted(set(roles))),
    )

    with _lock:
        if len(_cache) >= CACHE_MAX_ENTRADAS:
            _cache.clear()
        _cache[clave] = (ahora + CACHE_TTL_SEG, actor)

    return actor


def obtener_actor_suave(request: Request) -> Actor | None:
    """Devuelve Actor si hay Bearer válido, o None si falta o caducó (útil para /api/sesion y /api/cola)."""
    token = _extraer_bearer(request)
    if not token:
        return None
    try:
        return verificar_token(token)
    except HTTPException:
        return None


def actor_opcional(request: Request) -> Actor | None:
    token = _extraer_bearer(request)
    if not token:
        return None
    return verificar_token(token)


def requerir_miembro(request: Request) -> Actor:
    token = _extraer_bearer(request)
    if not token:
        raise HTTPException(401, "Debes iniciar sesión en Core Dumped para realizar esta acción.")
    return verificar_token(token)


def requerir_admin(request: Request) -> Actor:
    actor = requerir_miembro(request)
    if not actor.es_admin:
        raise HTTPException(403, "Se requiere rol admin o print-admin para realizar esta acción.")
    return actor
