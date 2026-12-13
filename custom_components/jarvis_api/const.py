"""Costanti per Jarvis API."""

DOMAIN = "jarvis_api"
VERSION = "0.1.0"

# Scope noti usati dall'interfaccia di Home Assistant. L'API accetta
# comunque qualsiasi stringa non vuota, come fa il registry interno.
KNOWN_SCOPES = ("automation", "script", "scene", "helpers")
