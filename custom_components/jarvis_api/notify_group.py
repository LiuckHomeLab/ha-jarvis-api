"""Gruppo di notifiche legacy configurabile (es. ``notify.famiglia``).

Sostituisce il gruppo YAML::

    notify:
      - platform: group
        name: famiglia
        services:
          - mobile_app_telefono_luca
          - mobile_app_telefono_giulia

registrando lo stesso servizio ``notify.<nome>`` da interfaccia
(opzioni di Jarvis API) e inoltrando la chiamata **integrale** —
``message``, ``title``, ``target`` e soprattutto ``data`` con pulsanti
azioni, ``clickAction``, ``channel``, ``tag``, ``image`` ecc. — a ogni
servizio destinatario. È la differenza rispetto al gruppo Helper
(entità ``notify.*`` + ``notify.send_message``), che passa solo titolo
e messaggio e perderebbe i pulsanti Companion.

Modulo senza import di Home Assistant: la logica è testabile con un
``hass`` finto, come ``core.py``.
"""

from __future__ import annotations

import logging
import re
from typing import Any

_LOGGER = logging.getLogger(__name__)

# Nomi che non possono essere il nome del gruppo: servizi di sistema
# del dominio notify e prefisso dei telefoni Companion (sovrascrivere
# ``notify.mobile_app_*`` romperebbe il telefono stesso).
RESERVED_GROUP_NAMES = frozenset({"send_message", "notify", "persistent_notification"})
RESERVED_TARGET_NAMES = frozenset({"send_message", "notify"})

_NAME_RE = re.compile(r"^[a-z0-9_]+$")


def normalize_group_name(value: Any) -> str:
    """Valida e normalizza il nome del servizio ``notify.<nome>``."""
    if not isinstance(value, str):
        raise ValueError("notify_group_name_invalid")
    name = value.strip().lower()
    if name.startswith("notify."):
        name = name[len("notify."):]
    if (
        not _NAME_RE.match(name)
        or name in RESERVED_GROUP_NAMES
        or name.startswith("mobile_app_")
    ):
        raise ValueError("notify_group_name_invalid")
    return name


def normalize_targets(value: Any, group_name: str | None = None) -> list[str]:
    """Valida i servizi destinatari: senza prefisso, senza doppioni.

    Accetta ``mobile_app_telefono_luca`` e ``notify.mobile_app_telefono_luca``.
    Rifiuta nomi non validi, servizi di sistema e il gruppo stesso
    (auto-inoltro infinito).
    """
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        raise ValueError("notify_group_targets_invalid")
    targets: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ValueError("notify_group_targets_invalid")
        name = item.strip().lower()
        if name.startswith("notify."):
            name = name[len("notify."):]
        if (
            not _NAME_RE.match(name)
            or name in RESERVED_TARGET_NAMES
            or (group_name is not None and name == group_name)
        ):
            raise ValueError("notify_group_targets_invalid")
        if name not in targets:
            targets.append(name)
    return targets


def parse_options(options: dict[str, Any] | None) -> tuple[bool, str, list[str]]:
    """Estrae (attivo, nome, destinatari) dalle opzioni dell'entry.

    Solleva ``ValueError`` con codice tradotto se attivo ma non valido.
    Se disattivato restituisce comunque nome/destinatari salvati, così
    riattivarlo non richiede di riselezionarli.
    """
    options = options or {}
    enabled = bool(options.get("notify_group_enabled", False))
    raw_name = options.get("notify_group_name") or "famiglia"
    try:
        name = normalize_group_name(raw_name)
    except ValueError:
        if enabled:
            raise
        name = "famiglia"
    try:
        targets = normalize_targets(options.get("notify_group_services"), name)
    except ValueError:
        if enabled:
            raise
        targets = []
    if enabled and not targets:
        raise ValueError("notify_group_no_targets")
    return enabled, name, targets


async def async_forward(
    hass: Any,
    group_name: str,
    targets: list[str],
    call_data: dict[str, Any],
    context: Any = None,
) -> tuple[list[str], dict[str, str]]:
    """Inoltra la notifica integrale a ogni destinatario.

    Un destinatario che fallisce (o non esiste) non blocca gli altri:
    restituisce (inviati, {destinatario: errore}). Chi chiama decide
    se sollevare per rendere l'errore visibile nella traccia.
    """
    sent: list[str] = []
    failed: dict[str, str] = {}
    for target in targets:
        if not hass.services.has_service("notify", target):
            failed[target] = "service_not_found"
            _LOGGER.error(
                "Gruppo notify.%s: servizio notify.%s inesistente, salto",
                group_name,
                target,
            )
            continue
        try:
            await hass.services.async_call(
                "notify",
                target,
                dict(call_data),
                blocking=True,
                context=context,
            )
        except Exception as err:  # noqa: BLE001 - gli altri devono partire
            failed[target] = str(err) or err.__class__.__name__
            _LOGGER.exception(
                "Gruppo notify.%s: invio a notify.%s fallito", group_name, target
            )
        else:
            sent.append(target)
    return sent, failed
