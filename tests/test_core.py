"""Test della logica pura di Jarvis API con registry finti.

I fake replicano la semantica verificata sui sorgenti core di HA:
- nomi categoria unici per scope (case-insensitive), errore se duplicati
- async_update_entity sostituisce l'intero dict categories
- la cancellazione di una categoria toglie l'assegnazione alle entità
- aree/piani: nomi unici normalizzati (ValueError se duplicati),
  async_update con sentinella Undefined (chiavi omesse = invariate,
  floor_id/icon null = azzera), AreaEntry.id, aliases/labels set
- la cancellazione di un piano sgancia le aree (floor_id -> None)
- webhook: hass.data["webhook"] dict id -> WebhookData con handler
"""

from __future__ import annotations

import itertools
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "custom_components" / "jarvis_api")
)

import core  # noqa: E402


@dataclass
class FakeCategory:
    category_id: str
    name: str
    icon: str | None = None


class FakeCategoryRegistry:
    def __init__(self) -> None:
        self.categories: dict[str, dict[str, FakeCategory]] = {}
        self._ids = itertools.count(1)
        self.entity_registry: FakeEntityRegistry | None = None

    def async_list_categories(self, *, scope):
        return list(self.categories.get(scope, {}).values())

    def async_get_category(self, *, scope, category_id):
        return self.categories.get(scope, {}).get(category_id)

    def async_create(self, *, name, scope, icon=None):
        for entry in self.async_list_categories(scope=scope):
            if entry.name.casefold() == name.casefold():
                raise ValueError("name already in use")
        entry = FakeCategory(f"cat{next(self._ids)}", name, icon)
        self.categories.setdefault(scope, {})[entry.category_id] = entry
        return entry

    def async_delete(self, *, scope, category_id):
        del self.categories[scope][category_id]
        if self.entity_registry is not None:
            self.entity_registry.clear_category(scope, category_id)


@dataclass
class FakeEntityEntry:
    entity_id: str
    categories: dict = field(default_factory=dict)


class FakeEntityRegistry:
    def __init__(self, entity_ids=()) -> None:
        self.entities = {eid: FakeEntityEntry(eid) for eid in entity_ids}

    def async_get(self, entity_id):
        return self.entities.get(entity_id)

    def async_update_entity(self, entity_id, *, categories):
        # Semantica core: sostituzione completa del dict.
        self.entities[entity_id].categories = dict(categories)
        return self.entities[entity_id]

    def clear_category(self, scope, category_id):
        for entry in self.entities.values():
            if entry.categories.get(scope) == category_id:
                categories = dict(entry.categories)
                del categories[scope]
                entry.categories = categories


@dataclass
class FakeUser:
    is_admin: bool


def make():
    cat_reg = FakeCategoryRegistry()
    ent_reg = FakeEntityRegistry(
        ["automation.luci", "automation.clima", "script.buonanotte"]
    )
    cat_reg.entity_registry = ent_reg
    return cat_reg, ent_reg


def expect_error(status, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except core.ApiError as err:
        assert err.status == status, (err.status, err.message)
        return err
    raise AssertionError(f"ApiError {status} attesa")


def test_create_idempotent_by_name():
    cat_reg, _ = make()
    first = core.create_category(cat_reg, "automation", "Luci", "mdi:lightbulb")
    assert first["created"] is True and first["icon"] == "mdi:lightbulb"
    again = core.create_category(cat_reg, "automation", "luci")
    assert again["created"] is False
    assert again["category_id"] == first["category_id"]
    other_scope = core.create_category(cat_reg, "script", "Luci")
    assert other_scope["created"] is True
    assert other_scope["category_id"] != first["category_id"]


def test_list_categories_sorted():
    cat_reg, _ = make()
    core.create_category(cat_reg, "automation", "Sicurezza")
    core.create_category(cat_reg, "automation", "clima")
    result = core.list_categories(cat_reg, "automation")
    assert [c["name"] for c in result["categories"]] == ["clima", "Sicurezza"]
    assert core.list_categories(cat_reg, "scene")["categories"] == []


def test_assign_merges_other_scopes():
    cat_reg, ent_reg = make()
    ent_reg.entities["automation.luci"].categories = {"helpers": "catX"}
    created = core.create_category(cat_reg, "automation", "Luci")
    result = core.assign_category(
        cat_reg,
        ent_reg,
        "automation",
        ["automation.luci", "automation.clima"],
        category_name="Luci",
    )
    assert result["assigned"] == ["automation.luci", "automation.clima"]
    assert result["missing"] == []
    # Lo scope preesistente è preservato, il nuovo è aggiunto.
    assert ent_reg.entities["automation.luci"].categories == {
        "helpers": "catX",
        "automation": created["category_id"],
    }
    assert ent_reg.entities["automation.clima"].categories == {
        "automation": created["category_id"]
    }


def test_assign_by_id_and_missing_entities():
    cat_reg, ent_reg = make()
    created = core.create_category(cat_reg, "automation", "Clima")
    result = core.assign_category(
        cat_reg,
        ent_reg,
        "automation",
        ["automation.clima", "automation.fantasma"],
        category_id=created["category_id"],
    )
    assert result["assigned"] == ["automation.clima"]
    assert result["missing"] == ["automation.fantasma"]


def test_assign_unknown_category_404():
    cat_reg, ent_reg = make()
    expect_error(
        404,
        core.assign_category,
        cat_reg,
        ent_reg,
        "automation",
        ["automation.luci"],
        category_name="Inesistente",
    )
    expect_error(
        400,
        core.assign_category,
        cat_reg,
        ent_reg,
        "automation",
        ["automation.luci"],
    )


def test_clear_only_that_scope():
    cat_reg, ent_reg = make()
    created = core.create_category(cat_reg, "automation", "Luci")
    ent_reg.entities["automation.luci"].categories = {
        "automation": created["category_id"],
        "helpers": "catX",
    }
    result = core.clear_category(
        ent_reg, "automation", ["automation.luci", "automation.fantasma"]
    )
    assert result["cleared"] == ["automation.luci"]
    assert result["missing"] == ["automation.fantasma"]
    assert ent_reg.entities["automation.luci"].categories == {"helpers": "catX"}


def test_delete_category_clears_assignments():
    cat_reg, ent_reg = make()
    created = core.create_category(cat_reg, "automation", "Luci")
    core.assign_category(
        cat_reg, ent_reg, "automation", ["automation.luci"],
        category_id=created["category_id"],
    )
    result = core.delete_category(cat_reg, "automation", created["category_id"])
    assert result["deleted"] is True
    assert core.list_categories(cat_reg, "automation")["categories"] == []
    assert ent_reg.entities["automation.luci"].categories == {}
    expect_error(404, core.delete_category, cat_reg, "automation", "cat999")
    expect_error(400, core.delete_category, cat_reg, "automation", None)


def test_entities_map():
    cat_reg, ent_reg = make()
    created = core.create_category(cat_reg, "automation", "Luci")
    core.assign_category(
        cat_reg, ent_reg, "automation", ["automation.luci"],
        category_id=created["category_id"],
    )
    result = core.entities_map(ent_reg, "automation")
    assert result == {
        "scope": "automation",
        "entities": {"automation.luci": created["category_id"]},
    }
    assert core.entities_map(ent_reg, "script")["entities"] == {}


def test_admin_check():
    core.require_admin(FakeUser(is_admin=True))
    expect_error(403, core.require_admin, FakeUser(is_admin=False))
    expect_error(403, core.require_admin, None)


def test_validation():
    expect_error(400, core.validate_scope, "")
    expect_error(400, core.validate_scope, None)
    expect_error(400, core.validate_scope, 42)
    assert core.validate_scope(" automation ") == "automation"
    expect_error(400, core.validate_name, "  ")
    expect_error(400, core.validate_entity_ids, "automation.luci")
    expect_error(400, core.validate_entity_ids, [42])
    assert core.validate_entity_ids([]) == []


# ---------------------------------------------------------------------------
# Aree e piani
# ---------------------------------------------------------------------------

UNDEFINED = object()


@dataclass
class FakeArea:
    id: str
    name: str
    aliases: set = field(default_factory=set)
    floor_id: str | None = None
    icon: str | None = None
    labels: set = field(default_factory=set)
    picture: str | None = None


class FakeAreaRegistry:
    def __init__(self) -> None:
        self.areas: dict[str, FakeArea] = {}
        self._ids = itertools.count(1)

    def async_list_areas(self):
        return list(self.areas.values())

    def async_get_area(self, area_id):
        return self.areas.get(area_id)

    def async_create(self, name, *, aliases=None, floor_id=None, icon=None,
                     labels=None, picture=None, **_kw):
        for entry in self.areas.values():
            if entry.name.casefold() == name.casefold():
                raise ValueError("name already in use")
        entry = FakeArea(
            id=f"area{next(self._ids)}", name=name,
            aliases=set(aliases or ()), floor_id=floor_id, icon=icon,
            labels=set(labels or ()), picture=picture,
        )
        self.areas[entry.id] = entry
        return entry

    def async_update(self, area_id, *, aliases=UNDEFINED, floor_id=UNDEFINED,
                     icon=UNDEFINED, labels=UNDEFINED, name=UNDEFINED,
                     picture=UNDEFINED, **_kw):
        entry = self.areas[area_id]
        if name is not UNDEFINED and name != entry.name:
            for other in self.areas.values():
                if other.id != area_id and other.name.casefold() == name.casefold():
                    raise ValueError("name already in use")
            entry.name = name
        for field_name, value in (
            ("aliases", aliases), ("floor_id", floor_id), ("icon", icon),
            ("labels", labels), ("picture", picture),
        ):
            if value is not UNDEFINED:
                setattr(entry, field_name, value)
        return entry

    def async_delete(self, area_id):
        del self.areas[area_id]

    def clear_floor(self, floor_id):
        # Semantica core: listener sul floor registry.
        for entry in self.areas.values():
            if entry.floor_id == floor_id:
                entry.floor_id = None


@dataclass
class FakeFloor:
    floor_id: str
    name: str
    aliases: set = field(default_factory=set)
    icon: str | None = None
    level: int | None = None


class FakeFloorRegistry:
    def __init__(self) -> None:
        self.floors: dict[str, FakeFloor] = {}
        self._ids = itertools.count(1)
        self.area_registry: FakeAreaRegistry | None = None

    def async_list_floors(self):
        return list(self.floors.values())

    def async_get_floor(self, floor_id):
        return self.floors.get(floor_id)

    def async_create(self, name, *, aliases=None, icon=None, level=None):
        for entry in self.floors.values():
            if entry.name.casefold() == name.casefold():
                raise ValueError("name already in use")
        entry = FakeFloor(
            floor_id=f"floor{next(self._ids)}", name=name,
            aliases=set(aliases or ()), icon=icon, level=level,
        )
        self.floors[entry.floor_id] = entry
        return entry

    def async_update(self, floor_id, *, aliases=UNDEFINED, icon=UNDEFINED,
                     level=UNDEFINED, name=UNDEFINED):
        entry = self.floors[floor_id]
        if name is not UNDEFINED and name != entry.name:
            for other in self.floors.values():
                if other.floor_id != floor_id and other.name.casefold() == name.casefold():
                    raise ValueError("name already in use")
            entry.name = name
        for field_name, value in (
            ("aliases", aliases), ("icon", icon), ("level", level)
        ):
            if value is not UNDEFINED:
                setattr(entry, field_name, value)
        return entry

    def async_delete(self, floor_id):
        del self.floors[floor_id]
        if self.area_registry is not None:
            self.area_registry.clear_floor(floor_id)


def make_areas():
    area_reg = FakeAreaRegistry()
    floor_reg = FakeFloorRegistry()
    floor_reg.area_registry = area_reg
    return area_reg, floor_reg


def test_areas_floors_list_sorted():
    area_reg, floor_reg = make_areas()
    core.create_floor(floor_reg, {"name": "Piano primo", "level": 1})
    core.create_floor(floor_reg, {"name": "Piano terra", "level": 0})
    core.create_floor(floor_reg, {"name": "Esterno"})
    core.create_area(area_reg, floor_reg, {"name": "sala", "aliases": ["salotto", "living"]})
    core.create_area(area_reg, floor_reg, {"name": "Cucina"})
    result = core.list_areas_and_floors(area_reg, floor_reg)
    assert [a["name"] for a in result["areas"]] == ["Cucina", "sala"]
    assert result["areas"][1]["aliases"] == ["living", "salotto"]
    assert result["areas"][0]["labels"] == [] and result["areas"][0]["picture"] is None
    # Piani ordinati per livello, senza livello in fondo.
    assert [f["name"] for f in result["floors"]] == ["Piano terra", "Piano primo", "Esterno"]


def test_create_area_idempotent_and_floor():
    area_reg, floor_reg = make_areas()
    floor = core.create_floor(floor_reg, {"name": "Piano terra", "level": 0})
    first = core.create_area(area_reg, floor_reg, {
        "name": "Cucina", "icon": "mdi:stove",
        "floor_id": floor["floor_id"], "aliases": ["kitchen"],
    })
    assert first["created"] is True
    assert first["floor_id"] == floor["floor_id"] and first["aliases"] == ["kitchen"]
    again = core.create_area(area_reg, floor_reg, {"name": "cucina"})
    assert again["created"] is False and again["area_id"] == first["area_id"]
    expect_error(404, core.create_area, area_reg, floor_reg,
                 {"name": "Bagno", "floor_id": "floor999"})
    expect_error(400, core.create_area, area_reg, floor_reg, {"name": "  "})
    expect_error(400, core.create_area, area_reg, floor_reg,
                 {"name": "Bagno", "aliases": "bagno"})
    expect_error(400, core.create_area, area_reg, floor_reg,
                 {"name": "Bagno", "icon": 42})


def test_update_area_floor_and_clear():
    area_reg, floor_reg = make_areas()
    floor = core.create_floor(floor_reg, {"name": "Piano terra", "level": 0})
    area = core.create_area(area_reg, floor_reg,
                            {"name": "Cucina", "icon": "mdi:stove"})
    moved = core.update_area(area_reg, floor_reg,
                             {"area_id": area["area_id"], "floor_id": floor["floor_id"]})
    assert moved["floor_id"] == floor["floor_id"]
    assert moved["icon"] == "mdi:stove"  # campo omesso invariato
    cleared = core.update_area(area_reg, floor_reg,
                               {"area_id": area["area_id"], "floor_id": None, "icon": None})
    assert cleared["floor_id"] is None and cleared["icon"] is None
    renamed = core.update_area(area_reg, floor_reg,
                               {"area_id": area["area_id"], "name": "Cucina grande",
                                "aliases": []})
    assert renamed["name"] == "Cucina grande" and renamed["aliases"] == []
    expect_error(404, core.update_area, area_reg, floor_reg,
                 {"area_id": "area999", "name": "X"})
    expect_error(404, core.update_area, area_reg, floor_reg,
                 {"area_id": area["area_id"], "floor_id": "floor999"})
    expect_error(400, core.update_area, area_reg, floor_reg, {"name": "X"})


def test_delete_area():
    area_reg, floor_reg = make_areas()
    area = core.create_area(area_reg, floor_reg, {"name": "Garage"})
    result = core.delete_area(area_reg, {"area_id": area["area_id"]})
    assert result == {"area_id": area["area_id"], "deleted": True}
    assert core.list_areas_and_floors(area_reg, floor_reg)["areas"] == []
    expect_error(404, core.delete_area, area_reg, {"area_id": area["area_id"]})
    expect_error(400, core.delete_area, area_reg, {})


def test_floors_create_update_delete():
    area_reg, floor_reg = make_areas()
    first = core.create_floor(floor_reg, {"name": "Piano terra", "level": 0,
                                          "icon": "mdi:home-floor-0",
                                          "aliases": ["giù"]})
    assert first["created"] is True and first["level"] == 0
    again = core.create_floor(floor_reg, {"name": "piano terra"})
    assert again["created"] is False and again["floor_id"] == first["floor_id"]
    area = core.create_area(area_reg, floor_reg,
                            {"name": "Sala", "floor_id": first["floor_id"]})
    updated = core.update_floor(floor_reg, {"floor_id": first["floor_id"],
                                            "level": -1, "aliases": []})
    assert updated["level"] == -1 and updated["aliases"] == []
    assert updated["icon"] == "mdi:home-floor-0"  # omesso invariato
    result = core.delete_floor(floor_reg, {"floor_id": first["floor_id"]})
    assert result["deleted"] is True
    # L'area resta ma viene sganciata dal piano.
    assert area_reg.async_get_area(area["area_id"]).floor_id is None
    expect_error(404, core.delete_floor, floor_reg, {"floor_id": first["floor_id"]})
    expect_error(404, core.update_floor, floor_reg,
                 {"floor_id": "floor999", "level": 2})
    expect_error(400, core.create_floor, floor_reg, {"name": "X", "level": "0"})
    expect_error(400, core.create_floor, floor_reg, {"name": "X", "level": True})
    expect_error(400, core.update_floor, floor_reg, {"level": 1})


# ---------------------------------------------------------------------------
# Webhook
# ---------------------------------------------------------------------------


@dataclass
class FakeWebhookData:
    domain: str
    name: str
    handler: object
    local_only: bool
    allowed_methods: frozenset


def test_list_webhooks_no_handler_sorted():
    handlers = {
        "mcp_secret123": FakeWebhookData(
            "ha_mcp_tools", "HA-MCP Server", object(), False,
            frozenset({"POST", "PUT"})),
        "abc": FakeWebhookData(
            "automation", "Porta", object(), True, frozenset({"POST"})),
        "legacy": {"domain": "mobile_app", "name": "Telefono",
                   "handler": object(), "local_only": False,
                   "allowed_methods": {"POST"}},
    }
    result = core.list_webhooks(handlers)
    assert [w["domain"] for w in result["webhooks"]] == [
        "automation", "ha_mcp_tools", "mobile_app"]
    mcp = result["webhooks"][1]
    assert mcp == {
        "webhook_id": "mcp_secret123", "domain": "ha_mcp_tools",
        "name": "HA-MCP Server", "local_only": False,
        "allowed_methods": ["POST", "PUT"],
    }
    assert all("handler" not in w for w in result["webhooks"])
    assert core.list_webhooks({}) == {"webhooks": []}
    assert core.list_webhooks(None) == {"webhooks": []}


def test_validation_areas_floors():
    expect_error(400, core.validate_aliases, "salotto")
    expect_error(400, core.validate_aliases, [42])
    expect_error(400, core.validate_aliases, ["  "])
    assert core.validate_aliases([" a ", "b"]) == {"a", "b"}
    expect_error(400, core.validate_level, 1.5)
    expect_error(400, core.validate_level, False)
    assert core.validate_level(-1) == -1
    assert core.validate_level(None) is None
    expect_error(400, core.validate_id, "", "area_id")
    expect_error(400, core.validate_optional_str, 42, "icon")
    assert core.validate_optional_str(None, "icon") is None


if __name__ == "__main__":
    tests = [
        (name, fn)
        for name, fn in sorted(globals().items())
        if name.startswith("test_") and callable(fn)
    ]
    for name, fn in tests:
        fn()
        print(f"OK {name}")
    print(f"{len(tests)}/{len(tests)} test superati")
