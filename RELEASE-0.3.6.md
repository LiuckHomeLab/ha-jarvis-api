# Jarvis API 0.3.6

- Nuovo endpoint solo-admin `POST /api/jarvis_api/billy_parser`: ponte
  verso i comandi websocket parser di Billy in allowlist stretta
  (list, imports, save_custom, approve, reject, retry). Nessun comando
  websocket arbitrario è esposto; i campi extra vengono scartati.
- Serve a Jarvis per applicare correzioni ai parser personalizzati
  Billy e riprovare gli import falliti senza accesso websocket diretto
  (nato dal caso nota credito Duferco del 01/01/2027).
