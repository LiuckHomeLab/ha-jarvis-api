"""Costanti per Jarvis API."""

DOMAIN = "jarvis_api"
VERSION = "0.2.8"
CARD_URL = "/jarvis_api/jarvis-collapsible-card.js"

# Scope noti usati dall'interfaccia di Home Assistant. L'API accetta
# comunque qualsiasi stringa non vuota, come fa il registry interno.
KNOWN_SCOPES = ("automation", "script", "scene", "helpers")
