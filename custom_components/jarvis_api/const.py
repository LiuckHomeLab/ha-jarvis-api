"""Costanti per Jarvis API."""

DOMAIN = "jarvis_api"
VERSION = "0.3.0"

# Scope noti usati dall'interfaccia di Home Assistant. L'API accetta
# comunque qualsiasi stringa non vuota, come fa il registry interno.
KNOWN_SCOPES = ("automation", "script", "scene", "helpers")

# Gruppo di notifiche legacy configurabile (notify.<nome>).
CONF_NOTIFY_GROUP_ENABLED = "notify_group_enabled"
CONF_NOTIFY_GROUP_NAME = "notify_group_name"
CONF_NOTIFY_GROUP_SERVICES = "notify_group_services"
DEFAULT_NOTIFY_GROUP_NAME = "famiglia"
