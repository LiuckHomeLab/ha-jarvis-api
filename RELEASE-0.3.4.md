# Jarvis API 0.3.4

- Endpoint lovelace: risultato convertito ricorsivamente in tipi JSON (Fragment/include YAML, date, set, tuple, chiavi non stringa) prima della risposta; prima `get` falliva con "Fragment not JSON serializable" sulle plance YAML. Percorso save invariato.
