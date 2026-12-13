## Jarvis API v0.2.1

Correzione: l'endpoint add-on rispondeva `501 supervisor_not_available`
anche su Home Assistant OS. La funzione `is_hassio` è stata spostata da
`homeassistant.components.hassio` a `homeassistant.helpers.hassio`;
l'import ora prova la nuova posizione con fallback alla vecchia.

Nessun cambiamento agli altri endpoint (categorie, aree/piani, webhook,
token, repairs).
