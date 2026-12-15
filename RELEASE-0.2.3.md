# Jarvis API v0.2.3

- Fix revoca token: `async_get_refresh_token` è sincrona (@callback), l'`await` causava errore 500.
