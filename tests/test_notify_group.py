"""Test del gruppo notifiche legacy (notify.famiglia) con hass finto."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "custom_components" / "jarvis_api")
)

import notify_group  # noqa: E402


def run(coro):
    return asyncio.run(coro)


def expect_value_error(code, fn, *args):
    try:
        fn(*args)
    except ValueError as err:
        assert str(err) == code, (str(err), code)
        return
    raise AssertionError(f"ValueError {code} attesa")


def test_normalize_group_name():
    assert notify_group.normalize_group_name("famiglia") == "famiglia"
    assert notify_group.normalize_group_name(" Notify.Famiglia ") == "famiglia"
    assert notify_group.normalize_group_name("casa_2") == "casa_2"
    for bad in ("", "con spazi", "con-trattino", "send_message", "notify",
                "persistent_notification", "mobile_app_telefono_luca", None, 42):
        expect_value_error(
            "notify_group_name_invalid", notify_group.normalize_group_name, bad
        )


def test_normalize_targets_dedupe_and_prefix():
    assert notify_group.normalize_targets(
        ["mobile_app_telefono_luca", "notify.mobile_app_23090ra98g",
         "mobile_app_telefono_luca"],
        "famiglia",
    ) == ["mobile_app_telefono_luca", "mobile_app_23090ra98g"]
    assert notify_group.normalize_targets(None, "famiglia") == []
    assert notify_group.normalize_targets("persistent_notification", "famiglia") == [
        "persistent_notification"
    ]
    for bad in (["famiglia"], ["send_message"], ["notify"], ["non valido"], [42], 42):
        expect_value_error(
            "notify_group_targets_invalid",
            notify_group.normalize_targets,
            bad,
            "famiglia",
        )


def test_parse_options_defaults_disabled():
    assert notify_group.parse_options(None) == (False, "famiglia", [])
    assert notify_group.parse_options({}) == (False, "famiglia", [])
    # Disattivato: nome/destinatari salvati restano per la riattivazione.
    assert notify_group.parse_options({
        "notify_group_enabled": False,
        "notify_group_name": "famiglia",
        "notify_group_services": ["mobile_app_telefono_luca"],
    }) == (False, "famiglia", ["mobile_app_telefono_luca"])
    # Attivo senza destinatari o con nome riservato: errore tradotto.
    expect_value_error("notify_group_no_targets", notify_group.parse_options, {
        "notify_group_enabled": True, "notify_group_services": [],
    })
    expect_value_error("notify_group_name_invalid", notify_group.parse_options, {
        "notify_group_enabled": True,
        "notify_group_name": "mobile_app_x",
        "notify_group_services": ["mobile_app_telefono_luca"],
    })


class FakeServices:
    def __init__(self, existing, failing=()):
        self.existing = set(existing)
        self.failing = set(failing)
        self.calls = []

    def has_service(self, domain, service):
        return domain == "notify" and service in self.existing

    async def async_call(self, domain, service, data, blocking=False, context=None):
        self.calls.append((domain, service, data, blocking, context))
        if service in self.failing:
            raise RuntimeError("telefono irraggiungibile")


class FakeHass:
    def __init__(self, services):
        self.services = services


def test_forward_preserves_data_target_title():
    services = FakeServices(
        ["mobile_app_telefono_luca", "mobile_app_23090ra98g"]
    )
    payload = {
        "message": "Nessuno è in casa. Vuoi attivare l'allarme?",
        "title": "🚨 Allarme",
        "data": {
            "actions": [{"action": "ARMA", "title": "🔒 ARMA ALLARME"}],
            "clickAction": "/dashboard-home-ui?jarvis-alarm=alarm_control_panel.x",
            "channel": "Allarme",
            "tag": "casa-vuota",
        },
    }
    sent, failed = run(notify_group.async_forward(
        FakeHass(services), "famiglia",
        ["mobile_app_telefono_luca", "mobile_app_23090ra98g"],
        payload, context="ctx",
    ))
    assert sent == ["mobile_app_telefono_luca", "mobile_app_23090ra98g"]
    assert failed == {}
    assert [c[1] for c in services.calls] == sent
    for _domain, _service, data, blocking, context in services.calls:
        assert data == payload  # data/pulsanti intatti
        assert blocking is True and context == "ctx"
    # Copia difensiva: mutare la copia di un destinatario non tocca l'originale.
    services.calls[0][2]["message"] = "mutato"
    assert payload["message"].startswith("Nessuno")


def test_forward_partial_failure_continues():
    services = FakeServices(
        ["mobile_app_telefono_luca", "mobile_app_23090ra98g"],
        failing=["mobile_app_telefono_luca"],
    )
    sent, failed = run(notify_group.async_forward(
        FakeHass(services), "famiglia",
        ["mobile_app_telefono_luca", "mobile_app_23090ra98g", "inesistente"],
        {"message": "prova"},
    ))
    # Il primo fallisce, il secondo parte comunque, il terzo non esiste.
    assert sent == ["mobile_app_23090ra98g"]
    assert failed == {
        "mobile_app_telefono_luca": "telefono irraggiungibile",
        "inesistente": "service_not_found",
    }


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
