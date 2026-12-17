# Les mesures transmises via /api/post sont traitées dans Dhtviews.perform_create
# (dans une transaction atomique) et celles reçues par MQTT/simulation appellent
# directement sensors.services.traiter_mesure(mesure).
