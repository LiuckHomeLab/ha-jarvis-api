"""Viste HTTP REST per Jarvis API (solo amministratori).

Categorie, aree/piani e (sola lettura) webhook registrati.
"""

from __future__ import annotations

import logging
from typing import Any

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import category_registry as cr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import floor_registry as fr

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
    _LOGGER.debug("Jarvis API: viste REST registrate")
