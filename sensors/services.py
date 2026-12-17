from django.utils import timezone
from .models import Incident, IncidentMessage
from .notifications import trigger_all_alerts_async, send_resolution_notification_async

# Plage normale Cold Chain inclusive : 2.0 °C à 8.0 °C
TEMP_MIN = 2.0
TEMP_MAX = 8.0


def traiter_mesure(mesure):
    """
    Logique métier Cold Chain :
    - Plage normale inclusive [2.0 °C ; 8.0 °C]
    - Ouvre un incident si t < 2 ou t > 8
    - Actualise temperature_min et temperature_max tant que l'incident est en cours
    - Clôture l'incident au retour dans la normale (sans modifier min/max ni les ACK)
    - Ignore les valeurs None
    """
    t = mesure.temp
    if t is None:
        return None

    instant = mesure.dt or timezone.now()
    i = Incident.objects.filter(en_cours=True).first()

    if t < TEMP_MIN or t > TEMP_MAX:
        if i is None:
            incident = Incident.objects.create(
                debut=instant,
                temperature_min=t,
                temperature_max=t,
                en_cours=True,
                compteur_alertes=1,
                operateurs_invites=['Opérateur 1'],
            )
            IncidentMessage.objects.create(
                incident=incident,
                auteur='Système',
                is_system=True,
                message=(
                    f"ALERTE DÉCLENCHÉE : Température hors plage ({t:.1f}°C). "
                    f"Plage requise : {TEMP_MIN}°C à {TEMP_MAX}°C."
                ),
            )
            trigger_all_alerts_async(t, incident, force=True)
            return incident

        i.temperature_min = min(i.temperature_min, t)
        i.temperature_max = max(i.temperature_max, t)
        i.compteur_alertes += 1

        invites = list(i.operateurs_invites or [])
        if 'Opérateur 1' not in invites:
            invites.append('Opérateur 1')

        if i.compteur_alertes >= 4 and 'Opérateur 2' not in invites:
            invites.append('Opérateur 2')
            IncidentMessage.objects.create(
                incident=i,
                auteur='Système',
                is_system=True,
                message=(
                    f"ESCALADE NIVEAU 2 : Alerte persistante "
                    f"(Compteur: {i.compteur_alertes}, Temp: {t:.1f}°C). Manager invité."
                ),
            )
            trigger_all_alerts_async(t, i, force=True)

        if i.compteur_alertes >= 7 and 'Opérateur 3' not in invites:
            invites.append('Opérateur 3')
            IncidentMessage.objects.create(
                incident=i,
                auteur='Système',
                is_system=True,
                message=(
                    f"ESCALADE CRITIQUE NIVEAU 3 : Compteur = {i.compteur_alertes} "
                    f"(Temp: {t:.1f}°C). CEO invité d'urgence."
                ),
            )
            trigger_all_alerts_async(t, i, force=True)
        else:
            trigger_all_alerts_async(t, i, force=False)

        i.operateurs_invites = invites
        i.save()
        return i

    if i is not None:
        i.cloturer(instant)
        IncidentMessage.objects.create(
            incident=i,
            auteur='Système',
            is_system=True,
            message=(
                f"CLÔTURE : Température stabilisée à {t:.1f}°C "
                f"(conforme entre {TEMP_MIN}°C et {TEMP_MAX}°C). Durée : {i.duree_str}."
            ),
        )
        send_resolution_notification_async(t, i)
        return i

    return None
