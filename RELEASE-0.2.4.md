# Jarvis API v0.2.4

- Fix revoca token completo: anche `async_remove_refresh_token` è sincrona nelle versioni recenti di HA; entrambe le chiamate ora gestiscono sia sync sia async.
