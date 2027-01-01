# Jarvis API 0.3.7

- Ponte Billy: nuove azioni allowlist `expenses` (elenco bollette) e
  `add_expense` (inserimento manuale validato: anno/mese/importo >= 0/
  categoria obbligatori, campi extra scartati). Serve a registrare note
  credito come bolletta 0,00 € con nota, che Billy non importa da parser.
