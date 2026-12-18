"""Jarvis API: categorie, aree/piani e webhook via REST (solo admin).

Le categorie (scope automation/script/scene/helpers), le aree/i piani e
l'elenco dei webhook registrati sono normalmente raggiungibili solo via
WebSocket interno; questa integrazione li espone su endpoint REST
autenticati, riservati agli amministratori.

Dalla v0.3.0 può anche registrare un gruppo di notifiche legacy
configurabile da interfaccia (``notify.famiglia`` di default,
disattivato finché non lo si attiva nelle opzioni), per sostituire il
gruppo ``notify: platform: group`` in YAML senza perdere ``data``
(pulsanti azioni, clickAction, channel, tag, image).
"""

from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from . import notify_group
from .const import DOMAIN
from .views import async_register_views

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

# Schema del servizio notify.<nome>: come il gruppo legacy, con chiavi
# extra tollerate e inoltrate tali e quali ai destinatari.
NOTIFY_GROUP_SCHEMA = vol.Schema(
    {
        vol.Required("message"): cv.string,
        vol.Optional("title"): cv.string,
        vol.Optional("target"): vol.Any(cv.string, [cv.string], dict),
        vol.Optional("data"): dict,
    },
    extra=vol.ALLOW_EXTRA,
)

_DATA_KEY = "notify_group_service"


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Registra le viste REST e, se attivo, il gruppo notifiche."""
    async_register_views(hass)
    _register_notify_group(hass, entry)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


def _register_notify_group(hass: HomeAssistant, entry: ConfigEntry) -> None:
    try:
        enabled, name, targets = notify_group.parse_options(entry.options)
    except ValueError as err:
        _LOGGER.error("Gruppo notifiche non registrato: %s", err)
        return
    if not enabled:
        return

    async def _handle(call: ServiceCall) -> None:
        sent, failed = await notify_group.async_forward(
            hass, name, targets, dict(call.data), context=call.context
        )
        if failed:
            raise HomeAssistantError(
                f"notify.{name}: invio fallito a "
                + ", ".join(f"notify.{t} ({e})" for t, e in failed.items())
                + (f"; riuscito a {len(sent)} destinatari" if sent else "")
            )

    if hass.services.has_service("notify", name):
        # Tipico in migrazione: il gruppo YAML è ancora in
        # configuration.yaml. Il nostro handler lo sostituisce subito
        # (stesso comportamento); togliendo il blocco YAML e riavviando
        # resta solo questo. Disattivando il gruppo prima di togliere
        # lo YAML, il servizio sparisce fino al riavvio.
        _LOGGER.warning(
            "notify.%s esiste già (gruppo YAML?): Jarvis API lo sostituisce. "
            "Rimuovi il blocco notify group da configuration.yaml e riavvia "
            "per completare la migrazione.",
            name,
        )
    hass.services.async_register(
        "notify", name, _handle, schema=NOTIFY_GROUP_SCHEMA
    )
    hass.data.setdefault(DOMAIN, {})[_DATA_KEY] = name
    _LOGGER.info(
        "Gruppo notifiche notify.%s attivo -> %s",
        name,
        ", ".join(f"notify.{t}" for t in targets),
    )


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Rimuove il gruppo notifiche nostro; le viste restano fino al riavvio."""
    name = hass.data.get(DOMAIN, {}).pop(_DATA_KEY, None)
    if name and hass.services.has_service("notify", name):
        hass.services.async_remove("notify", name)
    return True
