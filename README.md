# Jarvis API — integrazione Home Assistant

API amministrativa complementare per Home Assistant, pensata per agenti
e strumenti di gestione. Le **categorie** (quelle che raggruppano automazioni,
script, scene e helper nelle rispettive pagine) sono normalmente
raggiungibili solo dall'interfaccia o via WebSocket interno: la REST API
standard non le espone. **Jarvis API** colma il vuoto con pochi
endpoint REST autenticati, così script e assistenti possono creare
categorie e assegnarle in blocco senza cliccare una a una decine di
automazioni. Dalla stessa API si gestiscono anche **aree e piani**
(creazione, modifica, eliminazione), si può leggere l'elenco dei
**webhook registrati** (utile per la diagnostica), controllare e
comandare gli **add-on** del Supervisor, elencare e revocare i
**token di accesso** e gestire le **repairs** (elenco e ignore). Può anche
registrare un **gruppo di notifiche legacy** configurabile da interfaccia
(`notify.famiglia`), per togliere il gruppo `notify:` dallo YAML senza
perdere pulsanti e opzioni Companion.

> **English summary** — Jarvis API exposes Home Assistant categories
> (automation/script/scene/helpers scopes) over authenticated,
> admin-only REST endpoints: list, create (idempotent by name),
> bulk-assign, clear, delete, and an entity→category map for
> verification. It also manages areas and floors (create, update,
> delete), lists registered webhooks (read-only, for diagnostics),
> lists and controls Supervisor add-ons, lists and revokes access
> tokens (metadata only, never the secrets), and lists/ignores
> repairs. It can also register a UI-configured legacy notification
> group (`notify.famiglia`) forwarding message/title/target/data
> unchanged, replacing the YAML notify group. No entities, no panel.

## Endpoint

Tutti gli endpoint richiedono un token di accesso valido
(`Authorization: Bearer <token>`) di un utente **amministratore**;
agli altri utenti rispondono `403`.

| Metodo | Percorso | Descrizione |
|---|---|---|
| `GET` | `/api/jarvis_api/categories?scope=automation` | Elenca le categorie di uno scope |
| `POST` | `/api/jarvis_api/categories` | Crea una categoria (idempotente per nome) |
| `POST` | `/api/jarvis_api/categories/assign` | Assegna una categoria a più entità |
| `POST` | `/api/jarvis_api/categories/clear` | Rimuove la categoria di uno scope da più entità |
| `DELETE` | `/api/jarvis_api/categories` | Elimina una categoria |
| `GET` | `/api/jarvis_api/categories/entities?scope=automation` | Mappa `entity_id → category_id` per verifica |
| `GET` | `/api/jarvis_api/areas` | Elenca aree e piani |
| `POST` | `/api/jarvis_api/areas` | Crea un'area (idempotente per nome) |
| `POST` | `/api/jarvis_api/areas/update` | Aggiorna un'area (`floor_id: null` rimuove il piano) |
| `DELETE` | `/api/jarvis_api/areas` | Elimina un'area |
| `POST` | `/api/jarvis_api/floors` | Crea un piano (idempotente per nome) |
| `POST` | `/api/jarvis_api/floors/update` | Aggiorna un piano |
| `DELETE` | `/api/jarvis_api/floors` | Elimina un piano (le aree restano, sganciate) |
| `GET` | `/api/jarvis_api/webhooks` | Webhook registrati (sola lettura, diagnostica) |
| `GET` | `/api/jarvis_api/addons` | Add-on installati (Supervisor; `501` se assente) |
| `POST` | `/api/jarvis_api/addons/start` | Avvia un add-on (`{"slug": ...}`) |
| `POST` | `/api/jarvis_api/addons/stop` | Ferma un add-on |
| `POST` | `/api/jarvis_api/addons/restart` | Riavvia un add-on |
| `POST` | `/api/jarvis_api/addons/update` | Aggiorna un add-on |
| `GET` | `/api/jarvis_api/tokens` | Token di accesso (solo metadati, mai i segreti) |
| `POST` | `/api/jarvis_api/tokens/revoke` | Revoca un token (mai quello corrente) |
| `GET` | `/api/jarvis_api/repairs` | Repairs (issue registry) |
| `POST` | `/api/jarvis_api/repairs/ignore` | Ignora / smetti di ignorare una repair |
| `POST` | `/api/jarvis_api/billy_parser` | Ponte parser Billy in allowlist (`list`, `imports`, `save_custom`, `approve`, `reject`, `retry`, `expenses`, `add_expense`) |

Gli scope usati dall'interfaccia sono `automation`, `script`, `scene` e
`helpers`; l'API accetta qualsiasi stringa non vuota, come il registry
interno.

### Esempi

```bash
HA=http://homeassistant.local:8123
TOKEN=<token-di-lunga-durata-di-un-admin>

# Crea (o recupera, se esiste già) la categoria "Luci"
curl -s -X POST "$HA/api/jarvis_api/categories" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"scope": "automation", "name": "Luci", "icon": "mdi:lightbulb"}'
# → {"category_id": "01J...", "name": "Luci", "icon": "mdi:lightbulb", "created": true}

# Assegna in blocco per nome categoria
curl -s -X POST "$HA/api/jarvis_api/categories/assign" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"scope": "automation", "category_name": "Luci",
       "entity_ids": ["automation.luci_vialetto", "automation.piantana"]}'
# → {"scope": "automation", "category_id": "01J...", "category_name": "Luci",
#    "assigned": ["automation.luci_vialetto", "automation.piantana"], "missing": []}

# Verifica le assegnazioni
curl -s "$HA/api/jarvis_api/categories/entities?scope=automation" \
  -H "Authorization: Bearer $TOKEN"

# Crea un piano e un'area su quel piano (idempotenti per nome)
curl -s -X POST "$HA/api/jarvis_api/floors" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name": "Piano terra", "level": 0, "icon": "mdi:home-floor-0"}'
# → {"floor_id": "piano_terra", "name": "Piano terra", "icon": "mdi:home-floor-0",
#    "level": 0, "aliases": [], "created": true}

curl -s -X POST "$HA/api/jarvis_api/areas" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name": "Cucina", "floor_id": "piano_terra", "aliases": ["kitchen"]}'
# → {"area_id": "cucina", "name": "Cucina", "icon": null,
#    "floor_id": "piano_terra", "aliases": ["kitchen"], "picture": null,
#    "labels": [], "created": true}

# Sposta l'area su un altro piano, o sganciala con floor_id null
curl -s -X POST "$HA/api/jarvis_api/areas/update" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"area_id": "cucina", "floor_id": null}'

# Diagnostica: quali webhook sono davvero registrati?
curl -s "$HA/api/jarvis_api/webhooks" \
  -H "Authorization: Bearer $TOKEN"
# → {"webhooks": [{"webhook_id": "mcp_...", "domain": "ha_mcp_tools",
#    "name": "HA-MCP Server", "local_only": false,
#    "allowed_methods": ["POST", "PUT"]}]}
```

Note sul comportamento:

- **Creazione idempotente**: se nello scope esiste già una categoria con
  lo stesso nome (confronto senza distinzione maiuscole/minuscole),
  viene restituita quella con `"created": false` e status `200`
  (altrimenti `201`).
- **Assegnazione in blocco**: le entità non presenti nel registry
  finiscono in `"missing"` senza bloccare le altre. Le categorie degli
  altri scope della stessa entità vengono preservate.
- **Eliminazione**: cancellare una categoria toglie automaticamente
  l'assegnazione da tutte le entità, come fa l'interfaccia.
- **Errori**: JSON `{"error": "..."}` con status `400` (input non
  valido), `403` (utente non amministratore), `404` (categoria
  inesistente).
- **Aree e piani**: creazione idempotente per nome come le categorie.
  Negli update i campi omessi restano invariati; `floor_id` e `icon`
  a `null` li azzerano. `aliases` sostituisce l'intero elenco
  (`[]` lo svuota). Eliminare un piano non elimina le aree: le
  sgancia soltanto. Eliminare un'area toglie l'assegnazione da
  dispositivi ed entità, come fa l'interfaccia.
- **Webhook**: endpoint di sola lettura per diagnostica. Espone
  `webhook_id`, `domain`, `name`, `local_only` e `allowed_methods`
  di ogni webhook registrato, **mai** l'handler. ⚠️ Gli `webhook_id`
  possono essere segreti (per esempio quelli `mcp_...`): l'endpoint è
  solo-admin come gli altri, ma l'elenco va trattato come sensibile
  e non condiviso.

## Gruppo notifiche `notify.famiglia` (sostituisce lo YAML)

Il gruppo Helper da interfaccia (entità `notify.*` +
`notify.send_message`) passa solo titolo e messaggio: pulsanti azioni,
`clickAction`, `channel`, `tag`, `image` andrebbero persi. Jarvis API
registra invece lo stesso servizio legacy del gruppo YAML e inoltra la
chiamata **integrale** a ogni destinatario, quindi le automazioni che
chiamano `notify.famiglia` non cambiano di una virgola.

Configurazione: **Impostazioni → Dispositivi e servizi → Jarvis API →
Configura**:

1. **Attiva gruppo notifiche**: acceso.
2. **Nome servizio**: `famiglia` (diventa `notify.famiglia`).
3. **Servizi notify destinatari**: scegli i `notify.mobile_app_*` dei
   telefoni (puoi anche scrivere un servizio non ancora registrato).
4. Salva: l'integrazione si ricarica e il servizio è attivo subito,
   senza riavvio. Di default è **disattivato**: finché non lo attivi,
   il gruppo YAML continua a funzionare indisturbato.

Migrazione dallo YAML, in ordine:

1. Aggiorna Jarvis API e riavvia (gruppo ancora disattivato: nessuna
   interruzione).
2. Attiva il gruppo nelle opzioni come sopra. Da quel momento il
   nostro `notify.famiglia` sostituisce quello YAML (stesso
   comportamento, `data` intatto).
3. Prova una notifica con pulsante (es. casa vuota / basculante) su
   entrambi i telefoni.
4. Rimuovi il blocco `notify: - platform: group ...` da
   `configuration.yaml` e riavvia Home Assistant: resta solo il
   servizio di Jarvis API, configurato da interfaccia.

⚠️ Se disattivi il gruppo **prima** di togliere lo YAML, il servizio
sparisce fino al riavvio (l'handler YAML sostituito non torna da
solo). Un destinatario irraggiungibile non blocca gli altri: l'errore
viene comunque segnalato nella traccia dell'automazione.


## Installazione

### Marketplace / HACS (repository personalizzato)

1. Apri **Marketplace** (o HACS) → menu ⋮ → **Repository
   personalizzati** e aggiungi
   `https://github.com/LiuckHomeLab/ha-jarvis-api` come integrazione.
2. Scarica **Jarvis API** e riavvia Home Assistant.
3. Vai in **Impostazioni → Dispositivi e servizi → Aggiungi
   integrazione**, cerca **Jarvis API** e conferma. Scaricare
   l'integrazione non basta: va anche aggiunta, altrimenti gli
   endpoint non esistono.

### Manuale

Copia la cartella `custom_components/jarvis_api` nella cartella
`custom_components` della tua configurazione, riavvia Home Assistant e
aggiungi l'integrazione come sopra.


# Add-on: elenco e riavvio (solo installazioni con Supervisor)
curl -s "$HA/api/jarvis_api/addons" -H "Authorization: Bearer $TOKEN"
curl -s -X POST "$HA/api/jarvis_api/addons/restart" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"slug": "core_mosquitto"}'

# Token di accesso: elenco (metadati) e revoca
curl -s "$HA/api/jarvis_api/tokens" -H "Authorization: Bearer $TOKEN"
curl -s -X POST "$HA/api/jarvis_api/tokens/revoke" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"token_id": "<id>"}'

# Repairs: elenco e ignore
curl -s "$HA/api/jarvis_api/repairs" -H "Authorization: Bearer $TOKEN"
curl -s -X POST "$HA/api/jarvis_api/repairs/ignore" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"domain": "hassio", "issue_id": "...", "ignore": true}'

## Sicurezza

Gli endpoint possono riorganizzare automazioni, script, scene,
helper, aree e piani, e l'elenco webhook può contenere ID segreti:
per questo sono riservati agli **amministratori**. Usa un token di un
account amministratore dedicato agli script, non il tuo personale,
così puoi revocarlo senza conseguenze.

## Limiti noti

- Nessuna entità e nessun pannello: API REST più, se attivato, il
  servizio gruppo notifiche `notify.<nome>`.
- Rimuovendo l'integrazione, gli endpoint restano registrati fino al
  riavvio di Home Assistant (limite di aiohttp), ma senza config entry
  attiva non dovrebbero essere usati.

> ⚠️ **Token e add-on**: l'elenco token espone solo metadati (mai i
> segreti), ma revocare un token scollega subito il client che lo usa;
> il token della richiesta corrente non può essere revocato da questa
> API. I comandi add-on agiscono sul Supervisor: fermare o aggiornare
> un add-on può interrompere servizi reali (broker MQTT, accesso
> remoto, Matter Server). Entrambi gli endpoint sono solo-admin, come
> tutta Jarvis API: proteggi il token amministratore di conseguenza.
