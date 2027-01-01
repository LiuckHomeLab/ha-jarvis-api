"""Logica pura di Jarvis API, senza dipendenze da Home Assistant.

Le funzioni ricevono i registry (categorie ed entità) come oggetti
duck-typed con la stessa interfaccia dei registry interni di HA:

- category registry: async_list_categories(scope=...),
  async_create(name=..., scope=..., icon=...),
  async_get_category(scope=..., category_id=...),
  async_delete(scope=..., category_id=...)
- entity registry: entities (mappa entity_id -> entry con .categories),
  async_get(entity_id), async_update_entity(entity_id, categories={...})

Nota importante verificata sui sorgenti core: ``categories`` di una
RegistryEntry è un ``dict[str, str]`` scope -> category_id e
``async_update_entity`` lo sostituisce per intero; per questo qui si
legge sempre il dict esistente e si fa merge, così gli altri scope
dell'entità vengono preservati. Per rimuovere una categoria si toglie
la chiave dello scope (il valore None non è supportato).
"""

from __future__ import annotations

import datetime
import inspect
import json as _json
from collections.abc import Mapping
from typing import Any


class ApiError(Exception):
    """Errore da restituire al client con status HTTP."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def require_admin(user: Any) -> None:
    """Solleva 403 se l'utente non è amministratore."""
    if user is None or not getattr(user, "is_admin", False):
        raise ApiError(403, "admin_required")


def validate_scope(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ApiError(400, "scope_required")
    return value.strip()


def validate_name(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ApiError(400, "name_required")
    return value.strip()


def validate_entity_ids(value: Any) -> list[str]:
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item for item in value
    ):
        raise ApiError(400, "entity_ids_must_be_list_of_strings")
    return list(value)


def category_to_dict(entry: Any) -> dict[str, Any]:
    return {
        "category_id": entry.category_id,
        "name": entry.name,
        "icon": entry.icon,
    }


def list_categories(cat_reg: Any, scope: str) -> dict[str, Any]:
    categories = [
        category_to_dict(entry)
        for entry in cat_reg.async_list_categories(scope=scope)
    ]
    categories.sort(key=lambda item: item["name"].casefold())
    return {"scope": scope, "categories": categories}


def create_category(
    cat_reg: Any, scope: str, name: str, icon: str | None = None
) -> dict[str, Any]:
    """Crea una categoria; idempotente per nome (case-insensitive)."""
    for entry in cat_reg.async_list_categories(scope=scope):
        if entry.name.casefold() == name.casefold():
            result = category_to_dict(entry)
            result["created"] = False
            return result
    entry = cat_reg.async_create(name=name, scope=scope, icon=icon)
    result = category_to_dict(entry)
    result["created"] = True
    return result


def resolve_category(
    cat_reg: Any,
    scope: str,
    category_id: Any = None,
    category_name: Any = None,
) -> Any:
    """Trova la categoria per id o per nome; 404 se non esiste."""
    if isinstance(category_id, str) and category_id:
        entry = cat_reg.async_get_category(scope=scope, category_id=category_id)
        if entry is None:
            raise ApiError(404, "category_not_found")
        return entry
    if isinstance(category_name, str) and category_name.strip():
        wanted = category_name.strip().casefold()
        for entry in cat_reg.async_list_categories(scope=scope):
            if entry.name.casefold() == wanted:
                return entry
        raise ApiError(404, "category_not_found")
    raise ApiError(400, "category_id_or_category_name_required")


def assign_category(
    cat_reg: Any,
    ent_reg: Any,
    scope: str,
    entity_ids: list[str],
    category_id: Any = None,
    category_name: Any = None,
) -> dict[str, Any]:
    entry = resolve_category(cat_reg, scope, category_id, category_name)
    assigned: list[str] = []
    missing: list[str] = []
    for entity_id in entity_ids:
        reg_entry = ent_reg.async_get(entity_id)
        if reg_entry is None:
            missing.append(entity_id)
            continue
        categories = dict(reg_entry.categories or {})
        categories[scope] = entry.category_id
        ent_reg.async_update_entity(entity_id, categories=categories)
        assigned.append(entity_id)
    return {
        "scope": scope,
        "category_id": entry.category_id,
        "category_name": entry.name,
        "assigned": assigned,
        "missing": missing,
    }


def clear_category(
    ent_reg: Any, scope: str, entity_ids: list[str]
) -> dict[str, Any]:
    cleared: list[str] = []
    missing: list[str] = []
    for entity_id in entity_ids:
        reg_entry = ent_reg.async_get(entity_id)
        if reg_entry is None:
            missing.append(entity_id)
            continue
        categories = dict(reg_entry.categories or {})
        if scope in categories:
            del categories[scope]
            ent_reg.async_update_entity(entity_id, categories=categories)
        cleared.append(entity_id)
    return {"scope": scope, "cleared": cleared, "missing": missing}


def delete_category(cat_reg: Any, scope: str, category_id: Any) -> dict[str, Any]:
    if not isinstance(category_id, str) or not category_id:
        raise ApiError(400, "category_id_required")
    entry = cat_reg.async_get_category(scope=scope, category_id=category_id)
    if entry is None:
        raise ApiError(404, "category_not_found")
    # Il registry entità ascolta l'evento di rimozione e toglie
    # l'assegnazione da tutte le entità (async_clear_category_id).
    cat_reg.async_delete(scope=scope, category_id=category_id)
    return {"scope": scope, "category_id": category_id, "deleted": True}


def entities_map(ent_reg: Any, scope: str) -> dict[str, Any]:
    entities = {}
    for entity_id, reg_entry in ent_reg.entities.items():
        category_id = (reg_entry.categories or {}).get(scope)
        if category_id:
            entities[entity_id] = category_id
    return {"scope": scope, "entities": entities}


# ---------------------------------------------------------------------------
# Aree e piani
#
# Firme verificate sui sorgenti core:
# - area_registry: async_list_areas(), async_get_area(area_id),
#   async_create(name, *, aliases=set|None, floor_id, icon, labels=set|None,
#   picture, ...), async_update(area_id, *, aliases|floor_id|icon|labels|
#   name|picture = Undefined), async_delete(area_id).
#   AreaEntry: id (non area_id), name, aliases set[str], floor_id, icon,
#   labels set[str], picture. Nome duplicato (normalizzato) -> ValueError.
# - floor_registry: async_list_floors(), async_get_floor(floor_id),
#   async_create(name, *, aliases=set|None, icon, level),
#   async_update(floor_id, *, aliases|icon|level|name = Undefined),
#   async_delete(floor_id). FloorEntry: floor_id, name, aliases set[str],
#   icon, level int|None. Nome duplicato -> ValueError.
# async_update usa il sentinella Undefined: qui si passano solo le chiavi
# presenti nel body, così i campi omessi restano invariati e floor_id/icon
# null li azzerano.
# ---------------------------------------------------------------------------


def validate_optional_str(value: Any, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ApiError(400, f"{field}_must_be_string")
    return value


def validate_aliases(value: Any) -> set[str]:
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item.strip() for item in value
    ):
        raise ApiError(400, "aliases_must_be_list_of_strings")
    return {item.strip() for item in value}


def validate_level(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ApiError(400, "level_must_be_integer")
    return value


def validate_id(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise ApiError(400, f"{field}_required")
    return value


def area_to_dict(entry: Any) -> dict[str, Any]:
    return {
        "area_id": entry.id,
        "name": entry.name,
        "icon": entry.icon,
        "floor_id": entry.floor_id,
        "aliases": sorted(entry.aliases or []),
        "picture": entry.picture,
        "labels": sorted(entry.labels or []),
    }


def floor_to_dict(entry: Any) -> dict[str, Any]:
    return {
        "floor_id": entry.floor_id,
        "name": entry.name,
        "icon": entry.icon,
        "level": entry.level,
        "aliases": sorted(entry.aliases or []),
    }


def list_areas_and_floors(area_reg: Any, floor_reg: Any) -> dict[str, Any]:
    areas = [area_to_dict(entry) for entry in area_reg.async_list_areas()]
    areas.sort(key=lambda item: item["name"].casefold())
    floors = [floor_to_dict(entry) for entry in floor_reg.async_list_floors()]
    floors.sort(
        key=lambda item: (
            item["level"] is None,
            item["level"] if item["level"] is not None else 0,
            item["name"].casefold(),
        )
    )
    return {"areas": areas, "floors": floors}


def _find_by_name(entries: Any, name: str) -> Any:
    wanted = name.casefold()
    for entry in entries:
        if entry.name.casefold() == wanted:
            return entry
    return None


def _check_floor_exists(floor_reg: Any, floor_id: str | None) -> None:
    if floor_id is not None and floor_reg.async_get_floor(floor_id) is None:
        raise ApiError(404, "floor_not_found")


def create_area(area_reg: Any, floor_reg: Any, body: dict[str, Any]) -> dict[str, Any]:
    """Crea un'area; idempotente per nome (case-insensitive)."""
    name = validate_name(body.get("name"))
    existing = _find_by_name(area_reg.async_list_areas(), name)
    if existing is not None:
        result = area_to_dict(existing)
        result["created"] = False
        return result
    floor_id = validate_optional_str(body.get("floor_id"), "floor_id")
    _check_floor_exists(floor_reg, floor_id)
    kwargs: dict[str, Any] = {
        "icon": validate_optional_str(body.get("icon"), "icon"),
        "floor_id": floor_id,
    }
    if "aliases" in body:
        kwargs["aliases"] = validate_aliases(body["aliases"])
    try:
        entry = area_reg.async_create(name, **kwargs)
    except ValueError:
        # Nome normalizzato già in uso (es. accenti/spazi diversi).
        existing = _find_by_name(area_reg.async_list_areas(), name)
        if existing is None:
            raise ApiError(400, "area_name_already_in_use") from None
        result = area_to_dict(existing)
        result["created"] = False
        return result
    result = area_to_dict(entry)
    result["created"] = True
    return result


def update_area(area_reg: Any, floor_reg: Any, body: dict[str, Any]) -> dict[str, Any]:
    area_id = validate_id(body.get("area_id"), "area_id")
    if area_reg.async_get_area(area_id) is None:
        raise ApiError(404, "area_not_found")
    changes: dict[str, Any] = {}
    if "name" in body:
        changes["name"] = validate_name(body["name"])
    if "icon" in body:
        changes["icon"] = validate_optional_str(body["icon"], "icon")
    if "floor_id" in body:
        floor_id = validate_optional_str(body["floor_id"], "floor_id")
        _check_floor_exists(floor_reg, floor_id)
        changes["floor_id"] = floor_id
    if "aliases" in body:
        changes["aliases"] = validate_aliases(body["aliases"])
    try:
        entry = area_reg.async_update(area_id, **changes)
    except ValueError:
        raise ApiError(400, "area_name_already_in_use") from None
    return area_to_dict(entry)


def delete_area(area_reg: Any, body: dict[str, Any]) -> dict[str, Any]:
    area_id = validate_id(body.get("area_id"), "area_id")
    if area_reg.async_get_area(area_id) is None:
        raise ApiError(404, "area_not_found")
    area_reg.async_delete(area_id)
    return {"area_id": area_id, "deleted": True}


def create_floor(floor_reg: Any, body: dict[str, Any]) -> dict[str, Any]:
    """Crea un piano; idempotente per nome (case-insensitive)."""
    name = validate_name(body.get("name"))
    existing = _find_by_name(floor_reg.async_list_floors(), name)
    if existing is not None:
        result = floor_to_dict(existing)
        result["created"] = False
        return result
    kwargs: dict[str, Any] = {
        "icon": validate_optional_str(body.get("icon"), "icon"),
        "level": validate_level(body.get("level")),
    }
    if "aliases" in body:
        kwargs["aliases"] = validate_aliases(body["aliases"])
    try:
        entry = floor_reg.async_create(name, **kwargs)
    except ValueError:
        existing = _find_by_name(floor_reg.async_list_floors(), name)
        if existing is None:
            raise ApiError(400, "floor_name_already_in_use") from None
        result = floor_to_dict(existing)
        result["created"] = False
        return result
    result = floor_to_dict(entry)
    result["created"] = True
    return result


def update_floor(floor_reg: Any, body: dict[str, Any]) -> dict[str, Any]:
    floor_id = validate_id(body.get("floor_id"), "floor_id")
    if floor_reg.async_get_floor(floor_id) is None:
        raise ApiError(404, "floor_not_found")
    changes: dict[str, Any] = {}
    if "name" in body:
        changes["name"] = validate_name(body["name"])
    if "icon" in body:
        changes["icon"] = validate_optional_str(body["icon"], "icon")
    if "level" in body:
        changes["level"] = validate_level(body["level"])
    if "aliases" in body:
        changes["aliases"] = validate_aliases(body["aliases"])
    try:
        entry = floor_reg.async_update(floor_id, **changes)
    except ValueError:
        raise ApiError(400, "floor_name_already_in_use") from None
    return floor_to_dict(entry)


def delete_floor(floor_reg: Any, body: dict[str, Any]) -> dict[str, Any]:
    floor_id = validate_id(body.get("floor_id"), "floor_id")
    if floor_reg.async_get_floor(floor_id) is None:
        raise ApiError(404, "floor_not_found")
    # Il registry aree ascolta l'evento di rimozione e sgancia le aree
    # del piano (floor_id -> None).
    floor_reg.async_delete(floor_id)
    return {"floor_id": floor_id, "deleted": True}


# ---------------------------------------------------------------------------
# Webhook registrati (sola lettura, diagnostica)
#
# Struttura verificata sui sorgenti core: hass.data["webhook"] è un dict
# webhook_id -> WebhookData (dataclass frozen) con campi domain, name,
# handler, local_only, allowed_methods (frozenset[str]). Qui si espongono
# solo i metadati, mai l'handler. Gli webhook_id possono essere segreti:
# l'endpoint è solo-admin e l'elenco va trattato come sensibile.
# ---------------------------------------------------------------------------


def list_webhooks(handlers: Any) -> dict[str, Any]:
    webhooks = []
    for webhook_id, info in (handlers or {}).items():
        # Supporta sia WebhookData (attributi) sia dict legacy.
        get = (
            info.get
            if isinstance(info, dict)
            else lambda key, default=None: getattr(info, key, default)
        )
        webhooks.append(
            {
                "webhook_id": webhook_id,
                "domain": get("domain"),
                "name": get("name"),
                "local_only": bool(get("local_only", False)),
                "allowed_methods": sorted(get("allowed_methods") or []),
            }
        )
    webhooks.sort(key=lambda item: (item["domain"] or "", item["name"] or ""))
    return {"webhooks": webhooks}


# ---------------------------------------------------------------------------
# Add-on (Supervisor)
#
# API verificata: homeassistant.components.hassio.get_supervisor_client(hass)
# restituisce il client aiohasupervisor (socket Unix); is_hassio(hass) dice
# se Supervisor è presente. Il client espone client.addons con metodi async
# start_addon/stop_addon/restart_addon(slug) e l'elenco add-on (AddonsList
# con .addons, modelli con slug/name/version/version_latest/state/
# update_available). L'aggiornamento può stare su addons.update_addon o
# sullo store: qui si provano entrambi, in quest'ordine. Eccezioni del
# client -> 502 supervisor_error. Senza Supervisor -> 501.
# ---------------------------------------------------------------------------


def addon_to_dict(addon: Any) -> dict[str, Any]:
    get = (
        addon.get
        if isinstance(addon, dict)
        else lambda key, default=None: getattr(addon, key, default)
    )
    state = get("state")
    return {
        "slug": get("slug"),
        "name": get("name"),
        "version": get("version"),
        "version_latest": get("version_latest"),
        "state": str(state) if state is not None else None,
        "update_available": bool(get("update_available", False)),
    }


def _require_supervisor(client: Any) -> Any:
    if client is None:
        raise ApiError(501, "supervisor_not_available")
    return client


async def list_addons(client: Any) -> dict[str, Any]:
    _require_supervisor(client)
    addons_client = client.addons
    try:
        if hasattr(addons_client, "list_addons"):
            result = await addons_client.list_addons()
        else:
            result = await addons_client.list()
    except ApiError:
        raise
    except Exception as err:
        raise ApiError(502, f"supervisor_error: {err}") from None
    items = getattr(result, "addons", result) or []
    addons = [addon_to_dict(item) for item in items]
    addons.sort(key=lambda item: (item["name"] or item["slug"] or "").casefold())
    return {"addons": addons}


async def addon_action(client: Any, action: str, body: dict[str, Any]) -> dict[str, Any]:
    _require_supervisor(client)
    slug = validate_id(body.get("slug"), "slug")
    methods = {
        "start": ("start_addon",),
        "stop": ("stop_addon",),
        "restart": ("restart_addon",),
        "update": ("update_addon",),
    }
    if action not in methods:
        raise ApiError(400, "unknown_action")
    target = None
    for name in methods[action]:
        target = getattr(client.addons, name, None)
        if target is not None:
            break
    if target is None and action == "update":
        # Alcune versioni del client mettono l'update sullo store.
        store = getattr(client, "store", None)
        target = getattr(store, "update_addon", None) if store else None
    if target is None:
        raise ApiError(501, f"supervisor_action_not_supported: {action}")
    try:
        await target(slug)
    except ApiError:
        raise
    except Exception as err:
        raise ApiError(502, f"supervisor_error: {err}") from None
    return {"slug": slug, "action": action, "ok": True}


# ---------------------------------------------------------------------------
# Token di accesso (auth)
#
# API verificata: hass.auth.async_get_users() -> list[User] con
# user.refresh_tokens dict[id, RefreshToken];
# hass.auth.async_get_refresh_token(token_id);
# hass.auth.async_remove_refresh_token(refresh_token).
# RefreshToken: id, user_id, client_id, client_name, created_at,
# last_used_at, access_token_expiration (timedelta), token_type
# ("normal" | "long_lived_access_token" | "system").
# MAI esporre token/access_token: solo metadati.
# La richiesta corrente è identificata da request["hass_refresh_token_id"]
# (KEY_HASS_REFRESH_TOKEN_ID del componente http).
# ---------------------------------------------------------------------------


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    isoformat = getattr(value, "isoformat", None)
    return isoformat() if callable(isoformat) else str(value)


def token_to_dict(token: Any, user_name: Any = None) -> dict[str, Any]:
    created = getattr(token, "created_at", None)
    expiration = getattr(token, "access_token_expiration", None)
    expire_at = None
    if created is not None and expiration is not None:
        try:
            expire_at = created + expiration
        except TypeError:
            expire_at = None
    token_type = getattr(token, "token_type", None)
    return {
        "id": token.id,
        "user_id": getattr(token, "user_id", None),
        "user_name": user_name,
        "client_name": getattr(token, "client_name", None),
        "client_id": getattr(token, "client_id", None),
        "created_at": _iso(created),
        "last_used_at": _iso(getattr(token, "last_used_at", None)),
        "expire_at": _iso(expire_at),
        "is_long_lived": token_type == "long_lived_access_token",
    }


async def list_tokens(auth: Any) -> dict[str, Any]:
    tokens = []
    for user in await auth.async_get_users():
        for token in (getattr(user, "refresh_tokens", {}) or {}).values():
            tokens.append(token_to_dict(token, getattr(user, "name", None)))
    tokens.sort(key=lambda item: (item["created_at"] or "", item["id"]))
    return {"tokens": tokens}


async def revoke_token(
    auth: Any, body: dict[str, Any], current_token_id: Any = None
) -> dict[str, Any]:
    token_id = validate_id(body.get("token_id"), "token_id")
    if current_token_id and token_id == current_token_id:
        raise ApiError(400, "cannot_revoke_current_token")
    token = auth.async_get_refresh_token(token_id)
    if inspect.isawaitable(token):
        token = await token
    if token is None:
        raise ApiError(404, "token_not_found")
    removed = auth.async_remove_refresh_token(token)
    if inspect.isawaitable(removed):
        await removed
    return {"token_id": token_id, "revoked": True}


# ---------------------------------------------------------------------------
# Repairs (issue registry)
#
# API verificata: homeassistant.helpers.issue_registry.async_get(hass);
# registry.issues dict[(domain, issue_id)] -> IssueEntry (domain, issue_id,
# severity StrEnum, is_fixable, is_persistent, created, translation_key,
# dismissed_version); ignorato = dismissed_version non None.
# async_ignore_issue(hass, domain, issue_id, ignore) solleva se l'issue
# non esiste: qui si controlla prima e si risponde 404.
# ---------------------------------------------------------------------------


def issue_to_dict(entry: Any) -> dict[str, Any]:
    severity = getattr(entry, "severity", None)
    ignored = getattr(entry, "ignored", None)
    if ignored is None:
        ignored = getattr(entry, "dismissed_version", None) is not None
    return {
        "domain": entry.domain,
        "issue_id": entry.issue_id,
        "severity": str(severity) if severity is not None else None,
        "is_fixable": getattr(entry, "is_fixable", None),
        "is_persistent": bool(getattr(entry, "is_persistent", False)),
        "ignored": bool(ignored),
        "created": _iso(getattr(entry, "created", None)),
        "translation_key": getattr(entry, "translation_key", None),
    }


def list_repairs(registry: Any) -> dict[str, Any]:
    issues = [issue_to_dict(entry) for entry in registry.issues.values()]
    issues.sort(key=lambda item: (item["domain"], item["issue_id"]))
    return {"issues": issues}


def ignore_repair(
    registry: Any, ignore_fn: Any, body: dict[str, Any]
) -> dict[str, Any]:
    domain = validate_id(body.get("domain"), "domain")
    issue_id = validate_id(body.get("issue_id"), "issue_id")
    ignore = body.get("ignore", True)
    if not isinstance(ignore, bool):
        raise ApiError(400, "ignore_must_be_boolean")
    entry = registry.issues.get((domain, issue_id))
    if entry is None:
        raise ApiError(404, "issue_not_found")
    ignore_fn(domain, issue_id, ignore)
    entry = registry.issues.get((domain, issue_id), entry)
    result = issue_to_dict(entry)
    # Il fake/registry potrebbe non aver aggiornato dismissed_version
    # in-place se sostituisce l'entry: rileggiamo sopra; in ogni caso
    # l'esito richiesto è quello riportato.
    result["ignored"] = ignore
    return result


LOVELACE_COMMANDS = {
    "list": "lovelace/dashboards/list",
    "get": "lovelace/config",
    "save": "lovelace/config/save",
}


def lovelace_message(body: dict[str, Any]) -> dict[str, Any]:
    """Valida body lovelace e costruisce il messaggio websocket interno."""
    action = body.get("action")
    command = LOVELACE_COMMANDS.get(action)
    if not command:
        raise ApiError(400, "unknown_action")
    msg: dict[str, Any] = {"id": 1, "type": command}
    if action in ("get", "save"):
        url_path = body.get("url_path")
        if url_path is not None and not isinstance(url_path, str):
            raise ApiError(400, "url_path_must_be_string")
        msg["url_path"] = url_path
    if action == "get":
        msg["force"] = bool(body.get("force", False))
    if action == "save":
        config = body.get("config")
        if not isinstance(config, dict):
            raise ApiError(400, "config_object_required")
        msg["config"] = config
    return msg


BILLY_PARSER_COMMANDS = {
    "list": "bill_tracker/parser/list",
    "imports": "bill_tracker/parser/imports",
    "save_custom": "bill_tracker/parser/custom/save",
    "approve": "bill_tracker/parser/import/approve",
    "reject": "bill_tracker/parser/import/reject",
    "retry": "bill_tracker/parser/import/retry",
    "expenses": "bill_tracker/list",
    "add_expense": "bill_tracker/add",
}

_BILLY_SAVE_FIELDS = {
    "content": str,
    "category_id": str,
    "expected_parser_id": str,
    "enabled": bool,
    "auto_import": bool,
    "autopay": bool,
    "autopay_joint": bool,
    "autopay_scheduled": bool,
    "autopay_payment_date": str,
    "default_payer_id": str,
    "default_split": list,
}


def billy_parser_message(body: dict[str, Any]) -> dict[str, Any]:
    """Valida body Billy e costruisce il messaggio websocket interno.

    Allowlist stretta: solo gestione parser/import di Billy, nessun
    comando websocket arbitrario. I campi extra vengono scartati.
    """
    action = body.get("action")
    command = BILLY_PARSER_COMMANDS.get(action)
    if not command:
        raise ApiError(400, "unknown_action")
    msg: dict[str, Any] = {"id": 1, "type": command}
    if action == "imports":
        status = body.get("status")
        if status is not None and status not in ("pending", "imported", "rejected", "error"):
            raise ApiError(400, "invalid_status")
        if status is not None:
            msg["status"] = status
        limit = body.get("limit", 100)
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 500:
            raise ApiError(400, "invalid_limit")
        msg["limit"] = limit
    elif action == "save_custom":
        for field, kind in _BILLY_SAVE_FIELDS.items():
            value = body.get(field)
            if value is None:
                continue
            if not isinstance(value, kind) or (kind is str and not value.strip()):
                raise ApiError(400, f"invalid_{field}")
            msg[field] = value
        if "content" not in msg or "category_id" not in msg:
            raise ApiError(400, "content_and_category_id_required")
        if len(msg["content"]) > 200_000:
            raise ApiError(400, "content_too_large")
    elif action == "expenses":
        msg["forecast_months"] = 0
    elif action == "add_expense":
        fields = {
            "year": int, "month": int, "amount": (int, float),
            "category_id": str, "note": str, "paid": bool,
            "payment_date": str, "due_date": str, "provider": str,
            "period_start_date": str, "period_end_date": str,
            "exclude_from_estimates": bool,
        }
        for field, kind in fields.items():
            value = body.get(field)
            if value is None:
                continue
            if isinstance(value, bool) and kind is not bool:
                raise ApiError(400, f"invalid_{field}")
            if not isinstance(value, kind):
                raise ApiError(400, f"invalid_{field}")
            if kind is str and not value.strip():
                raise ApiError(400, f"invalid_{field}")
            msg[field] = value.strip() if isinstance(value, str) else value
        if not {"year", "month", "amount", "category_id"} <= msg.keys():
            raise ApiError(400, "year_month_amount_category_id_required")
        if not 2000 <= msg["year"] <= 2100 or not 1 <= msg["month"] <= 12:
            raise ApiError(400, "invalid_period")
        if not 0 <= float(msg["amount"]) <= 1_000_000:
            raise ApiError(400, "invalid_amount")
    elif action in ("approve", "reject", "retry"):
        import_id = body.get("import_id")
        if not isinstance(import_id, str) or not import_id.strip():
            raise ApiError(400, "import_id_required")
        msg["import_id"] = import_id.strip()
    return msg


def jsonable(value: Any) -> Any:
    """Rende JSON-serializzabile un risultato websocket interno.

    Le plance YAML possono contenere oggetti Fragment/include e altri
    tipi YAML (date, set, tuple, chiavi non stringa): web.json_response
    li rifiuta con TypeError. Qui si converte ricorsivamente in
    dict/list/str/numeri/bool/None, senza toccare il percorso save
    (la config in ingresso resta quella ricevuta dal client).
    """
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Mapping):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [jsonable(item) for item in value]
    if isinstance(value, (datetime.datetime, datetime.date, datetime.time)):
        return value.isoformat()
    # meteorjson/orjson Fragment: JSON grezzo incapsulato, nessun
    # accessor pubblico (ne Mapping ne __bytes__). Si estrae il JSON
    # reale: attributo raw se presente, altrimenti dumps della
    # libreria che lo incorpora come JSON, poi decode stdlib.
    if type(value).__name__ == "Fragment":
        for attr in ("raw", "data", "fragment", "_raw", "_data"):
            raw = getattr(value, attr, None)
            if isinstance(raw, (bytes, bytearray, str)) and raw:
                try:
                    return jsonable(_json.loads(raw))
                except (ValueError, TypeError):
                    pass
        for module_name in ("meteorjson", "orjson"):
            try:
                module = __import__(module_name)
                return jsonable(_json.loads(module.dumps(value)))
            except Exception:
                continue
    if isinstance(value, (bytes, bytearray)):
        try:
            return jsonable(_json.loads(bytes(value)))
        except (ValueError, TypeError):
            return bytes(value).decode("utf-8", "replace")
    # Fragment/include e oggetti YAML con contenuto mappabile.
    for attr in ("__dict__", "_asdict"):
        data = getattr(value, attr, None)
        if callable(data):
            data = data()
        if isinstance(data, Mapping) and data:
            return {str(key): jsonable(item) for key, item in data.items()
                    if not str(key).startswith("_")}
    return str(value)
