"""Jarvis API: categorie, aree/piani e webhook via REST (solo admin).

Le categorie (scope automation/script/scene/helpers), le aree/i piani e
l'elenco dei webhook registrati sono normalmente raggiungibili solo via
WebSocket interno; questa integrazione li espone su endpoint REST
autenticati, riservati agli amministratori.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN
from .views import async_register_views

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Registra le viste REST."""
    async_register_views(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Le viste restano registrate fino al riavvio (limite di aiohttp)."""
    return True
