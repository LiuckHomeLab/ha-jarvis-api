## Jarvis API v0.2.0

Tre nuovi gruppi di endpoint, sempre **solo amministratore**:

- **Add-on (Supervisor)**: elenco degli add-on installati con
  versione, stato e aggiornamenti disponibili, più comandi
  start/stop/restart/update per slug. Su installazioni senza
  Supervisor (Core/Container) risponde `501 supervisor_not_available`.
- **Token di accesso**: elenco dei token di tutti gli utenti con soli
  metadati (client, creazione, ultimo uso, scadenza, long-lived) —
  i segreti non vengono mai esposti — e revoca per id, con protezione
  che impedisce di revocare il token della richiesta corrente.
- **Repairs**: elenco delle issue del registry (dominio, severità,
  fixable, ignorata, data) e ignore/unignore.

Nessuna modifica agli endpoint esistenti (categorie, aree/piani,
webhook). Test: 26/26.
