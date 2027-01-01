"""Viste HTTP REST per Jarvis API (solo amministratori).

Categorie, aree/piani, webhook registrati (sola lettura), add-on
(Supervisor), token di accesso e repairs.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
from typing import Any

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import category_registry as cr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import floor_registry as fr
from homeassistant.helpers import issue_registry as ir

from . import core
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


def _error(err: core.ApiError) -> web.Response:
    return web.json_response({"error": err.message}, status=err.status)


class _BaseView(HomeAssistantView):
    """Base comune: autenticazione HA + controllo admin."""

    requires_auth = True

    def _check_admin(self, request: web.Request) -> None:
        core.require_admin(request.get("hass_user"))

    async def _json_body(self, request: web.Request) -> dict[str, Any]:
        try:
            body = await request.json()
        except ValueError:
            raise core.ApiError(400, "invalid_json") from None
        if not isinstance(body, dict):
            raise core.ApiError(400, "json_object_required")
        return body


class CategoriesView(_BaseView):
    """GET lista, POST crea (idempotente), DELETE elimina."""

    url = f"/api/{DOMAIN}/categories"
    name = f"api:{DOMAIN}:categories"

    async def get(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            scope = core.validate_scope(request.query.get("scope"))
        except core.ApiError as err:
            return _error(err)
        return web.json_response(
            core.list_categories(cr.async_get(request.app["hass"]), scope)
        )

    async def post(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            body = await self._json_body(request)
            scope = core.validate_scope(body.get("scope"))
            name = core.validate_name(body.get("name"))
            icon = body.get("icon")
            if icon is not None and not isinstance(icon, str):
                raise core.ApiError(400, "icon_must_be_string")
        except core.ApiError as err:
            return _error(err)
        result = core.create_category(
            cr.async_get(request.app["hass"]), scope, name, icon
        )
        return web.json_response(result, status=201 if result["created"] else 200)

    async def delete(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            body = await self._json_body(request)
            scope = core.validate_scope(body.get("scope"))
            result = core.delete_category(
                cr.async_get(request.app["hass"]), scope, body.get("category_id")
            )
        except core.ApiError as err:
            return _error(err)
        return web.json_response(result)


class AssignView(_BaseView):
    """POST assegna una categoria a più entità in blocco."""

    url = f"/api/{DOMAIN}/categories/assign"
    name = f"api:{DOMAIN}:categories_assign"

    async def post(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            body = await self._json_body(request)
            scope = core.validate_scope(body.get("scope"))
            entity_ids = core.validate_entity_ids(body.get("entity_ids"))
            hass = request.app["hass"]
            result = core.assign_category(
                cr.async_get(hass),
                er.async_get(hass),
                scope,
                entity_ids,
                category_id=body.get("category_id"),
                category_name=body.get("category_name"),
            )
        except core.ApiError as err:
            return _error(err)
        return web.json_response(result)


class ClearView(_BaseView):
    """POST rimuove la categoria di uno scope da più entità."""

    url = f"/api/{DOMAIN}/categories/clear"
    name = f"api:{DOMAIN}:categories_clear"

    async def post(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            body = await self._json_body(request)
            scope = core.validate_scope(body.get("scope"))
            entity_ids = core.validate_entity_ids(body.get("entity_ids"))
            result = core.clear_category(
                er.async_get(request.app["hass"]), scope, entity_ids
            )
        except core.ApiError as err:
            return _error(err)
        return web.json_response(result)


class EntitiesView(_BaseView):
    """GET mappa entity_id -> category_id per uno scope (verifica)."""

    url = f"/api/{DOMAIN}/categories/entities"
    name = f"api:{DOMAIN}:categories_entities"

    async def get(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            scope = core.validate_scope(request.query.get("scope"))
        except core.ApiError as err:
            return _error(err)
        return web.json_response(
            core.entities_map(er.async_get(request.app["hass"]), scope)
        )


class AreasView(_BaseView):
    """GET aree+piani, POST crea area (idempotente), DELETE elimina area."""

    url = f"/api/{DOMAIN}/areas"
    name = f"api:{DOMAIN}:areas"

    async def get(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
        except core.ApiError as err:
            return _error(err)
        hass = request.app["hass"]
        return web.json_response(
            core.list_areas_and_floors(ar.async_get(hass), fr.async_get(hass))
        )

    async def post(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            body = await self._json_body(request)
            hass = request.app["hass"]
            result = core.create_area(ar.async_get(hass), fr.async_get(hass), body)
        except core.ApiError as err:
            return _error(err)
        return web.json_response(result, status=201 if result["created"] else 200)

    async def delete(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            body = await self._json_body(request)
            result = core.delete_area(ar.async_get(request.app["hass"]), body)
        except core.ApiError as err:
            return _error(err)
        return web.json_response(result)


class AreaUpdateView(_BaseView):
    """POST aggiorna un'area (floor_id null = rimuovi piano)."""

    url = f"/api/{DOMAIN}/areas/update"
    name = f"api:{DOMAIN}:areas_update"

    async def post(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            body = await self._json_body(request)
            hass = request.app["hass"]
            result = core.update_area(ar.async_get(hass), fr.async_get(hass), body)
        except core.ApiError as err:
            return _error(err)
        return web.json_response(result)


class FloorsView(_BaseView):
    """POST crea piano (idempotente), DELETE elimina piano."""

    url = f"/api/{DOMAIN}/floors"
    name = f"api:{DOMAIN}:floors"

    async def post(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            body = await self._json_body(request)
            result = core.create_floor(fr.async_get(request.app["hass"]), body)
        except core.ApiError as err:
            return _error(err)
        return web.json_response(result, status=201 if result["created"] else 200)

    async def delete(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            body = await self._json_body(request)
            result = core.delete_floor(fr.async_get(request.app["hass"]), body)
        except core.ApiError as err:
            return _error(err)
        return web.json_response(result)


class FloorUpdateView(_BaseView):
    """POST aggiorna un piano."""

    url = f"/api/{DOMAIN}/floors/update"
    name = f"api:{DOMAIN}:floors_update"

    async def post(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            body = await self._json_body(request)
            result = core.update_floor(fr.async_get(request.app["hass"]), body)
        except core.ApiError as err:
            return _error(err)
        return web.json_response(result)


class WebhooksView(_BaseView):
    """GET webhook registrati (sola lettura, diagnostica, solo admin).

    Gli webhook_id possono essere segreti: mai esporre l'handler.
    """

    url = f"/api/{DOMAIN}/webhooks"
    name = f"api:{DOMAIN}:webhooks"

    async def get(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
        except core.ApiError as err:
            return _error(err)
        hass = request.app["hass"]
        # hass.data["webhook"]: dict webhook_id -> WebhookData (core).
        return web.json_response(core.list_webhooks(hass.data.get("webhook", {})))



def _supervisor_client(hass: HomeAssistant) -> Any:
    """Client Supervisor o None se non disponibile (non HAOS/Supervised)."""
    try:
        from homeassistant.components.hassio import get_supervisor_client
        from homeassistant.helpers.hassio import is_hassio
    except ImportError:
        try:
            from homeassistant.components.hassio import (
                get_supervisor_client,
                is_hassio,
            )
        except ImportError:
            return None
    try:
        if not is_hassio(hass):
            return None
        return get_supervisor_client(hass)
    except Exception:  # noqa: BLE001 - qualsiasi guasto = non disponibile
        _LOGGER.exception("Jarvis API: client Supervisor non disponibile")
        return None


class AddonsView(_BaseView):
    """GET elenco add-on installati (Supervisor)."""

    url = f"/api/{DOMAIN}/addons"
    name = f"api:{DOMAIN}:addons"

    async def get(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            result = await core.list_addons(
                _supervisor_client(request.app["hass"])
            )
        except core.ApiError as err:
            return _error(err)
        return web.json_response(result)


class AddonActionView(_BaseView):
    """POST start/stop/restart/update di un add-on per slug."""

    url = f"/api/{DOMAIN}/addons/{{action}}"
    name = f"api:{DOMAIN}:addons_action"

    async def post(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            body = await self._json_body(request)
            result = await core.addon_action(
                _supervisor_client(request.app["hass"]),
                request.match_info["action"],
                body,
            )
        except core.ApiError as err:
            return _error(err)
        return web.json_response(result)


class TokensView(_BaseView):
    """GET elenco token di accesso (solo metadati, mai i segreti)."""

    url = f"/api/{DOMAIN}/tokens"
    name = f"api:{DOMAIN}:tokens"

    async def get(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            result = await core.list_tokens(request.app["hass"].auth)
        except core.ApiError as err:
            return _error(err)
        return web.json_response(result)


class TokenRevokeView(_BaseView):
    """POST revoca un token (mai quello della richiesta corrente)."""

    url = f"/api/{DOMAIN}/tokens/revoke"
    name = f"api:{DOMAIN}:tokens_revoke"

    async def post(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            body = await self._json_body(request)
            result = await core.revoke_token(
                request.app["hass"].auth,
                body,
                current_token_id=request.get("hass_refresh_token_id"),
            )
        except core.ApiError as err:
            return _error(err)
        return web.json_response(result)


class RepairsView(_BaseView):
    """GET elenco repairs (issue registry)."""

    url = f"/api/{DOMAIN}/repairs"
    name = f"api:{DOMAIN}:repairs"

    async def get(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
        except core.ApiError as err:
            return _error(err)
        return web.json_response(
            core.list_repairs(ir.async_get(request.app["hass"]))
        )


class RepairIgnoreView(_BaseView):
    """POST ignora / smetti di ignorare una repair."""

    url = f"/api/{DOMAIN}/repairs/ignore"
    name = f"api:{DOMAIN}:repairs_ignore"

    async def post(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            body = await self._json_body(request)
            hass = request.app["hass"]
            result = core.ignore_repair(
                ir.async_get(hass),
                lambda domain, issue_id, ignore: ir.async_ignore_issue(
                    hass, domain, issue_id, ignore
                ),
                body,
            )
        except core.ApiError as err:
            return _error(err)
        return web.json_response(result)


class _WsConnection:
    """Connessione finta per invocare un handler websocket interno."""

    def __init__(self, user):
        self.user = user
        self.subscriptions = {}
        self.result = None
        self.error = None
        self._done = asyncio.Event()

    def send_result(self, msg_id, result=None):
        self.result = result
        self._done.set()

    def send_error(self, msg_id, code, message):
        self.error = {"code": code, "message": message}
        self._done.set()

    def send_message(self, message):
        if isinstance(message, dict) and message.get("type") == "result":
            if message.get("success"):
                self.result = message.get("result")
            else:
                self.error = message.get("error")
            self._done.set()

    async def wait(self, timeout=120):
        await asyncio.wait_for(self._done.wait(), timeout)


_MARKETPLACE_COMMANDS = {
    "list": "marketplace/repositories/list",
    "add": "marketplace/repositories/add",
    "install": "marketplace/repository/install",
    "refresh": "marketplace/repository/refresh",
    "info": "marketplace/repository/info",
    "uninstall": "marketplace/repository/uninstall",
}


class MarketplaceView(_BaseView):
    """POST ponte verso i comandi websocket del Marketplace.

    Body: {"action": "add|install|refresh|info|uninstall|list",
           "repository": "owner/repo", "category": "integration",
           "repository_id": ...}
    """

    url = f"/api/{DOMAIN}/marketplace"
    name = f"api:{DOMAIN}:marketplace"

    async def post(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            body = await self._json_body(request)
            hass = request.app["hass"]
            action = body.get("action")
            command = _MARKETPLACE_COMMANDS.get(body.get("command_action") if action == "schema" else action)
            if not command:
                raise core.ApiError(400, "unknown_action")
            from homeassistant.components import websocket_api

            handlers = hass.data.get(websocket_api.DOMAIN) or {}
            handler = handlers.get(command)
            if isinstance(handler, (tuple, list)):
                handler = handler[0] if handler else None
            if handler is None:
                raise core.ApiError(501, f"command_not_available:{command}")
            if action == "schema":
                raw = handlers.get(command)
                return web.json_response(
                    {"handler": str(type(raw)), "schema": str(raw[1]) if isinstance(raw, (tuple, list)) and len(raw) > 1 else None}
                )
            msg = {"id": 1, "type": command}
            for key, value in body.items():
                if key != "action" and value is not None:
                    msg[key] = value
            conn = _WsConnection(request.get("hass_user"))
            result = handler(hass, conn, msg)
            if inspect.isawaitable(result):
                await result
            if conn.error is None and conn.result is None:
                await conn.wait(timeout=30)
            if conn.error is not None:
                return web.json_response({"error": core.jsonable(conn.error)}, status=400)
            return web.json_response({"result": core.jsonable(conn.result)})
        except core.ApiError as err:
            return _error(err)
        except Exception as err:  # noqa: BLE001 - riporta l'errore vero
            _LOGGER.exception("Jarvis API marketplace")
            return web.json_response(
                {"error": f"{type(err).__name__}: {err}"}, status=500
            )


class LovelaceView(_BaseView):
    """POST ponte plance: list/get/save via handler websocket interni.

    Body: {"action": "list"} |
          {"action": "get", "url_path": "consumi"} |
          {"action": "save", "url_path": "consumi", "config": {...}}
    Solo amministratori (controllo in _BaseView).
    """

    url = f"/api/{DOMAIN}/lovelace"
    name = f"api:{DOMAIN}:lovelace"

    async def post(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            body = await self._json_body(request)
            msg = core.lovelace_message(body)
            hass = request.app["hass"]
            from homeassistant.components import websocket_api

            handlers = hass.data.get(websocket_api.DOMAIN) or {}
            handler = handlers.get(msg["type"])
            if isinstance(handler, (tuple, list)):
                handler = handler[0] if handler else None
            if handler is None:
                raise core.ApiError(501, f"command_not_available:{msg['type']}")
            conn = _WsConnection(request.get("hass_user"))
            result = handler(hass, conn, msg)
            if inspect.isawaitable(result):
                await result
            if conn.error is None and conn.result is None:
                await conn.wait(timeout=30)
            if conn.error is not None:
                return web.json_response({"error": core.jsonable(conn.error)}, status=400)
            return web.json_response({"result": core.jsonable(conn.result)})
        except core.ApiError as err:
            return _error(err)
        except Exception as err:  # noqa: BLE001
            _LOGGER.exception("Jarvis API lovelace")
            return web.json_response(
                {"error": f"{type(err).__name__}: {err}"}, status=500
            )


class BillyParserView(_BaseView):
    """POST ponte parser Billy: comandi websocket allowlist in core.

    Body: {"action": "list|imports|save_custom|approve|reject|retry|expenses|add_expense", ...}
    Solo amministratori (controllo in _BaseView). Serve a Jarvis per
    applicare correzioni parser e riprovare import senza accesso
    websocket diretto; nessun comando arbitrario è esposto.
    """

    url = f"/api/{DOMAIN}/billy_parser"
    name = f"api:{DOMAIN}:billy_parser"

    async def post(self, request: web.Request) -> web.Response:
        try:
            self._check_admin(request)
            body = await self._json_body(request)
            msg = core.billy_parser_message(body)
            hass = request.app["hass"]
            from homeassistant.components import websocket_api

            handlers = hass.data.get(websocket_api.DOMAIN) or {}
            handler = handlers.get(msg["type"])
            if isinstance(handler, (tuple, list)):
                handler = handler[0] if handler else None
            if handler is None:
                raise core.ApiError(501, f"command_not_available:{msg['type']}")
            conn = _WsConnection(request.get("hass_user"))
            result = handler(hass, conn, msg)
            if inspect.isawaitable(result):
                await result
            if conn.error is None and conn.result is None:
                await conn.wait(timeout=120)
            if conn.error is not None:
                return web.json_response({"error": core.jsonable(conn.error)}, status=400)
            return web.json_response({"result": core.jsonable(conn.result)})
        except core.ApiError as err:
            return _error(err)
        except Exception as err:  # noqa: BLE001
            _LOGGER.exception("Jarvis API billy_parser")
            return web.json_response(
                {"error": f"{type(err).__name__}: {err}"}, status=500
            )


def async_register_views(hass: HomeAssistant) -> None:
    """Registra le viste una sola volta."""
    if hass.data.get(f"{DOMAIN}_views_registered"):
        return
    hass.data[f"{DOMAIN}_views_registered"] = True
    hass.http.register_view(CategoriesView())
    hass.http.register_view(AssignView())
    hass.http.register_view(ClearView())
    hass.http.register_view(EntitiesView())
    hass.http.register_view(AreasView())
    hass.http.register_view(AreaUpdateView())
    hass.http.register_view(FloorsView())
    hass.http.register_view(FloorUpdateView())
    hass.http.register_view(WebhooksView())
    hass.http.register_view(AddonsView())
    hass.http.register_view(AddonActionView())
    hass.http.register_view(TokensView())
    hass.http.register_view(TokenRevokeView())
    hass.http.register_view(RepairsView())
    hass.http.register_view(RepairIgnoreView())
    hass.http.register_view(MarketplaceView())
    hass.http.register_view(LovelaceView())
    hass.http.register_view(BillyParserView())
    _LOGGER.debug("Jarvis API: viste REST registrate")
