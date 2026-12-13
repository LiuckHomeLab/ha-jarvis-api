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
