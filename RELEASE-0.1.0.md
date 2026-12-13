## Jarvis API v0.1.0

Prima versione: le **categorie** di Home Assistant finalmente via REST.

Le categorie che raggruppano automazioni, script, scene e helper sono
normalmente raggiungibili solo dall'interfaccia o via WebSocket
interno. Jarvis API le espone su endpoint REST autenticati e
riservati agli **amministratori**:

- **Elenco** categorie per scope (`automation`, `script`, `scene`,
  `helpers`)
- **Creazione idempotente** per nome: richiamarla due volte non crea
  doppioni
- **Assegnazione in blocco** a più entità in una sola chiamata, per id
  o per nome categoria; le entità mancanti vengono segnalate senza
  bloccare le altre e le categorie degli altri scope sono preservate
- **Rimozione** dell'assegnazione e **eliminazione** della categoria
  (con pulizia automatica delle assegnazioni, come da interfaccia)
- **Mappa entità → categoria** per verificare il risultato
- **Aree e piani** via REST: elenco, creazione idempotente per nome,
  aggiornamento (nome, icona, piano, alias, livello) ed eliminazione;
  eliminare un piano sgancia le aree senza cancellarle
- **Webhook registrati** in sola lettura per diagnostica: scopri in un
  attimo se un webhook esiste davvero, con dominio, nome, `local_only`
  e metodi consentiti (mai l'handler; l'elenco è solo-admin e gli ID
  possono essere segreti, trattalo come sensibile)

Nessuna entità, nessun pannello: solo l'API. Ideale per script e
assistenti che devono riorganizzare decine di automazioni senza
cliccarle una a una.

Installazione: aggiungi questo repository come repository
personalizzato nel Marketplace/HACS, scarica **Jarvis API**, riavvia
Home Assistant e aggiungi l'integrazione da Impostazioni → Dispositivi
e servizi.
