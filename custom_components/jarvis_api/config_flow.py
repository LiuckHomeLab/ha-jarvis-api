"""Config flow per Jarvis API: una sola istanza.

Le opzioni configurano il gruppo di notifiche legacy
(``notify.famiglia``): attivo/disattivo, nome del servizio e servizi
destinatari scelti tra quelli ``notify.*`` esistenti.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.selector import (
    BooleanSelector,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from . import notify_group
from .const import (
    CONF_NOTIFY_GROUP_ENABLED,
    CONF_NOTIFY_GROUP_NAME,
    CONF_NOTIFY_GROUP_SERVICES,
    DEFAULT_NOTIFY_GROUP_NAME,
    DOMAIN,
)


class CategoryApiConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Aggiunge Jarvis API con un semplice conferma."""

    VERSION = 1

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> "JarvisApiOptionsFlow":
        return JarvisApiOptionsFlow(config_entry)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            return self.async_create_entry(title="Jarvis API", data={})
        return self.async_show_form(step_id="user")


class JarvisApiOptionsFlow(config_entries.OptionsFlow):
    """Gruppo notifiche: nome servizio + destinatari notify.* esistenti."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        current = dict(self._entry.options or {})
        if user_input is not None:
            candidate = {
                CONF_NOTIFY_GROUP_ENABLED: bool(
                    user_input.get(CONF_NOTIFY_GROUP_ENABLED, False)
                ),
                CONF_NOTIFY_GROUP_NAME: (
                    user_input.get(CONF_NOTIFY_GROUP_NAME)
                    or DEFAULT_NOTIFY_GROUP_NAME
                ),
                CONF_NOTIFY_GROUP_SERVICES: list(
                    user_input.get(CONF_NOTIFY_GROUP_SERVICES) or []
                ),
            }
            try:
                enabled, name, targets = notify_group.parse_options(candidate)
            except ValueError as err:
                errors["base"] = str(err)
                current = candidate
            else:
                # Options è la copia completa: svuotare i destinatari
                # resta svuotato, niente valori resuscitati da data.
                return self.async_create_entry(
                    title="",
                    data={
                        CONF_NOTIFY_GROUP_ENABLED: enabled,
                        CONF_NOTIFY_GROUP_NAME: name,
                        CONF_NOTIFY_GROUP_SERVICES: targets,
                    },
                )

        # Destinatari selezionabili: i servizi notify.* esistenti,
        # esclusi quelli di sistema e il gruppo stesso. custom_value
        # permette di scrivere un servizio non ancora registrato
        # (es. telefono offline al momento della configurazione).
        group_name = current.get(
            CONF_NOTIFY_GROUP_NAME, DEFAULT_NOTIFY_GROUP_NAME
        )
        existing = self.hass.services.async_services().get("notify", {})
        options = [
            SelectOptionDict(value=name, label=f"notify.{name}")
            for name in sorted(existing)
            if name not in notify_group.RESERVED_TARGET_NAMES
            and name != group_name
        ]
        # Destinatari già salvati ma non (più) registrati restano visibili.
        saved = list(current.get(CONF_NOTIFY_GROUP_SERVICES) or [])
        for name in saved:
            if all(option["value"] != name for option in options):
                options.append(
                    SelectOptionDict(value=name, label=f"notify.{name}")
                )

        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_NOTIFY_GROUP_ENABLED,
                    default=bool(current.get(CONF_NOTIFY_GROUP_ENABLED, False)),
                ): BooleanSelector(),
                vol.Optional(
                    CONF_NOTIFY_GROUP_NAME,
                    default=group_name,
                ): TextSelector(),
                vol.Optional(
                    CONF_NOTIFY_GROUP_SERVICES,
                    default=saved,
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=options,
                        multiple=True,
                        custom_value=True,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="init", data_schema=schema, errors=errors
        )
