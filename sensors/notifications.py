import os
import urllib.parse
import threading
import logging
from datetime import datetime
import requests
from django.conf import settings
from django.core.mail import send_mail
from django.db import close_old_connections
from django.utils import timezone

logger = logging.getLogger(__name__)

# Anti-flood / Cooldown : 60 s minimum entre 2 rafales non-forcées
_LAST_ALERT_TIME = None
_ALERT_COOLDOWN_SECONDS = 60


def _is_pythonanywhere():
    return bool(os.getenv('PYTHONANYWHERE_DOMAIN') or os.getenv('PYTHONANYWHERE_SITE'))


def _log_to_incident(incident, message):
    """Ajoute une trace système dans le Chat Équipe de l'incident."""
    if not incident:
        return
    try:
        close_old_connections()
        from .models import IncidentMessage
        IncidentMessage.objects.create(
            incident=incident,
            auteur="Système Alertes",
            message=message,
            is_system=True,
        )
    except Exception as e:
        logger.warning(f"Impossible d'enregistrer le message d'incident: {e}")


def send_alert_email(temp, incident=None):
    """
    Envoie un email d'alerte d'urgence via SMTP Gmail (Django 6 MAILERS).
    """
    recipient = getattr(settings, 'ALERT_EMAIL_RECIPIENT', 'jamaleddineahmed972@gmail.com')
    temp_min = 10.0
    temp_max = 20.0
    try:
        from .services import TEMP_MIN, TEMP_MAX
        temp_min, temp_max = TEMP_MIN, TEMP_MAX
    except Exception:
        pass

    subject = f"[ALERTE CRITIQUE ColdChain] Température hors plage : {temp:.1f} °C"
    date_str = timezone.localtime(timezone.now()).strftime('%d/%m/%Y à %H:%M:%S')
    incident_id = incident.id if incident else 'N/A'
    compteur = incident.compteur_alertes if incident else 1

    message_body = f"""Bonjour Ahmed,

ALERTE CRITIQUE DÉTECTÉE SUR VOTRE SYSTÈME COLDCHAIN (ESP8266 + DHT11).

Détails de l'anomalie :
--------------------------------------------------
- Température mesurée : {temp:.1f} °C (plage conforme : {temp_min:.0f} °C – {temp_max:.0f} °C)
- Date & Heure : {date_str}
- Incident ID : #{incident_id}
- Niveau / Compteur d'alertes : {compteur}
- Destinataire : {recipient}
--------------------------------------------------

Une alerte Telegram avec sonnerie et vibreur a également été déclenchée.
Veuillez intervenir rapidement et acquitter l'incident depuis la plateforme :
- Tableau de bord : https://ahmed972.pythonanywhere.com/dashboard/
- Incidents : https://ahmed972.pythonanywhere.com/incidents/

--
ColdChain Monitoring · Supervision IoT Automatique
"""
    try:
        from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'iot-alerts@system.local')
        send_mail(
            subject=subject,
            message=message_body,
            from_email=from_email,
            recipient_list=[recipient],
            fail_silently=False,
        )
        logger.info(f"Email d'alerte envoyé avec succès à {recipient}")
        _log_to_incident(incident, f"Email d'urgence envoyé à {recipient} (Temp: {temp:.1f} °C)")
        return True
    except Exception as e:
        logger.error(f"Échec de l'envoi de l'email à {recipient}: {e}")
        _log_to_incident(incident, f"Erreur envoi email ({recipient}) : {e}")
        return False


def send_alert_whatsapp(temp, incident=None):
    """
    Envoi WhatsApp optionnel (uniquement si Green-API, CallMeBot ou Twilio est configuré).
    """
    phone = getattr(settings, 'ALERT_PHONE_NUMBER', '+212696860564')
    date_str = timezone.localtime(timezone.now()).strftime('%H:%M:%S')
    incident_id = incident.id if incident else 'N/A'

    text_content = (
        f"[ALERTE COLDCHAIN - CRITIQUE]\n\n"
        f"Température anormale : {temp:.1f} °C\n"
        f"Heure : {date_str}\n"
        f"Incident : #{incident_id}\n"
        f"Dashboard : https://ahmed972.pythonanywhere.com/dashboard/"
    )

    success = False

    green_id = getattr(settings, 'GREEN_API_INSTANCE_ID', os.getenv('GREEN_API_INSTANCE_ID', '')).strip()
    green_token = getattr(settings, 'GREEN_API_TOKEN', os.getenv('GREEN_API_TOKEN', '')).strip()
    if green_id and green_token:
        try:
            clean_digits = ''.join(filter(str.isdigit, phone))
            chat_id = f"{clean_digits}@c.us"
            url = f"https://api.green-api.com/waInstance{green_id}/sendMessage/{green_token}"
            res = requests.post(url, json={"chatId": chat_id, "message": text_content}, timeout=6)
            if res.status_code == 200:
                _log_to_incident(incident, f"WhatsApp envoyé au {phone} via Green-API")
                success = True
        except Exception as e:
            logger.error(f"Erreur Green-API : {e}")

    callmebot_apikey = getattr(settings, 'CALLMEBOT_API_KEY', os.getenv('CALLMEBOT_API_KEY', '')).strip()
    if not success and callmebot_apikey:
        try:
            encoded_text = urllib.parse.quote(text_content)
            clean_phone = phone.replace('+', '')
            url = f"https://api.callmebot.com/whatsapp.php?phone={clean_phone}&text={encoded_text}&apikey={callmebot_apikey}"
            res = requests.get(url, timeout=6)
            if res.status_code == 200:
                _log_to_incident(incident, f"WhatsApp envoyé au {phone} via CallMeBot")
                success = True
        except Exception as e:
            logger.error(f"Erreur CallMeBot : {e}")

    return success


def send_alert_telegram(temp, incident=None):
    """
    Envoie une alerte Telegram instantanée (sonnerie + vibreur sur smartphone).
    Fonctionne en local ET sur PythonAnywhere gratuit (HTTPS api.telegram.org autorisé).
    """
    bot_token = getattr(settings, 'TELEGRAM_BOT_TOKEN', os.getenv('TELEGRAM_BOT_TOKEN', '')).strip().strip('"').strip("'")
    chat_id = getattr(settings, 'TELEGRAM_CHAT_ID', os.getenv('TELEGRAM_CHAT_ID', '')).strip().strip('"').strip("'")

    if not bot_token or not chat_id:
        logger.warning("Telegram non configuré : TELEGRAM_BOT_TOKEN ou TELEGRAM_CHAT_ID manquant.")
        _log_to_incident(incident, "Telegram non configuré sur ce serveur (.env manquant).")
        return False

    temp_min, temp_max = 10.0, 20.0
    try:
        from .services import TEMP_MIN, TEMP_MAX
        temp_min, temp_max = TEMP_MIN, TEMP_MAX
    except Exception:
        pass

    date_str = timezone.localtime(timezone.now()).strftime('%d/%m/%Y %H:%M:%S')
    incident_id = incident.id if incident else 'N/A'

    msg = (
        f"🚨 <b>ALERTE CRITIQUE COLDCHAIN</b> 🚨\n\n"
        f"⚠️ <b>Température :</b> {temp:.1f} °C (plage {temp_min:.0f}–{temp_max:.0f} °C)\n"
        f"🕒 <b>Heure :</b> {date_str}\n"
        f"🆔 <b>Incident :</b> #{incident_id}\n\n"
        f"🔔 <i>Intervention requise immédiatement !</i>\n"
        f"👉 https://ahmed972.pythonanywhere.com/incidents/"
    )

    try:
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        payload = {
            "chat_id": chat_id,
            "text": msg,
            "parse_mode": "HTML",
            "disable_notification": False,
        }
        res = requests.post(url, json=payload, timeout=8)
        if res.status_code == 200 and res.json().get("ok"):
            logger.info("Notification Telegram transmise avec succès")
            _log_to_incident(incident, f"Alerte Telegram envoyée (Sonnerie & Vibreur déclenchés, Temp: {temp:.1f} °C)")
            return True
        else:
            logger.warning(f"Telegram API a répondu ({res.status_code}) : {res.text}")
            _log_to_incident(incident, f"Erreur Telegram ({res.status_code}) : {res.text[:160]}")
    except Exception as e:
        logger.error(f"Erreur Telegram : {e}")
        _log_to_incident(incident, f"Erreur connexion Telegram : {e}")

    return False


def trigger_phone_call_alert(temp, incident=None):
    """
    Déclenche un appel vocal Twilio si configuré (optionnel).
    """
    phone = getattr(settings, 'ALERT_PHONE_NUMBER', '+212696860564')
    twilio_sid = getattr(settings, 'TWILIO_ACCOUNT_SID', os.getenv('TWILIO_ACCOUNT_SID', '')).strip()
    twilio_token = getattr(settings, 'TWILIO_AUTH_TOKEN', os.getenv('TWILIO_AUTH_TOKEN', '')).strip()
    twilio_phone = getattr(settings, 'TWILIO_PHONE_NUMBER', os.getenv('TWILIO_PHONE_NUMBER', '')).strip()

    if twilio_sid and twilio_token and twilio_phone:
        try:
            from twilio.rest import Client
            client = Client(twilio_sid, twilio_token)
            twiml = (
                f'<Response><Say language="fr-FR" voice="alice">'
                f'Attention ! Alerte critique ColdChain. La température a atteint {temp:.1f} degrés Celsius.'
                f'</Say></Response>'
            )
            call = client.calls.create(twiml=twiml, to=phone, from_=twilio_phone)
            _log_to_incident(incident, f"Appel vocal Twilio déclenché vers {phone} (SID: {call.sid})")
            return True
        except Exception as e:
            logger.error(f"Erreur appel vocal Twilio : {e}")
            return False
    return False


def trigger_all_alerts_async(temp, incident=None, force=False):
    """
    Déclenche les alertes (Telegram + Email + WhatsApp/Twilio si configurés).
    - Sur PythonAnywhere WSGI : exécution directe (les threads daemon sont coupés par WSGI).
    - En local : exécution asynchrone non-bloquante.
    """
    global _LAST_ALERT_TIME

    now = datetime.now()
    if not force and _LAST_ALERT_TIME:
        elapsed = (now - _LAST_ALERT_TIME).total_seconds()
        if elapsed < _ALERT_COOLDOWN_SECONDS:
            logger.info(f"Alerte ignorée par cooldown ({int(elapsed)}s / {_ALERT_COOLDOWN_SECONDS}s)")
            return

    _LAST_ALERT_TIME = now

    def _worker():
        close_old_connections()
        logger.info(f"Exécution des alertes ColdChain pour Temp={temp:.1f}°C...")
        send_alert_telegram(temp, incident)
        send_alert_email(temp, incident)
        send_alert_whatsapp(temp, incident)
        trigger_phone_call_alert(temp, incident)

    if _is_pythonanywhere():
        _worker()
    else:
        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()


def send_resolution_notification_async(temp, incident=None):
    """
    Notifie par Telegram et Email que la température est revenue à la normale.
    """
    def _worker():
        close_old_connections()
        recipient = getattr(settings, 'ALERT_EMAIL_RECIPIENT', 'jamaleddineahmed972@gmail.com')
        date_str = timezone.localtime(timezone.now()).strftime('%d/%m/%Y à %H:%M:%S')
        incident_id = incident.id if incident else 'N/A'

        # 1. Telegram de résolution
        bot_token = getattr(settings, 'TELEGRAM_BOT_TOKEN', os.getenv('TELEGRAM_BOT_TOKEN', '')).strip().strip('"').strip("'")
        chat_id = getattr(settings, 'TELEGRAM_CHAT_ID', os.getenv('TELEGRAM_CHAT_ID', '')).strip().strip('"').strip("'")
        if bot_token and chat_id:
            try:
                msg = (
                    f"✅ <b>RÉSOLU — COLDCHAIN</b>\n\n"
                    f"Température revenue à la normale : <b>{temp:.1f} °C</b>\n"
                    f"🆔 Incident #{incident_id} clôturé le {date_str}."
                )
                requests.post(
                    f"https://api.telegram.org/bot{bot_token}/sendMessage",
                    json={"chat_id": chat_id, "text": msg, "parse_mode": "HTML"},
                    timeout=8,
                )
            except Exception as e:
                logger.error(f"Erreur Telegram résolution : {e}")

        # 2. Email de résolution
        try:
            from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'iot-alerts@system.local')
            send_mail(
                subject=f"[RÉSOLU ColdChain] Température stabilisée à {temp:.1f} °C",
                message=(
                    f"Bonjour Ahmed,\n\n"
                    f"La température du système ColdChain est revenue à la normale ({temp:.1f} °C).\n"
                    f"Incident #{incident_id} clôturé le {date_str}.\n\n"
                    f"Consultez le tableau de bord : https://ahmed972.pythonanywhere.com/dashboard/\n"
                ),
                from_email=from_email,
                recipient_list=[recipient],
                fail_silently=True,
            )
        except Exception as e:
            logger.error(f"Erreur email résolution : {e}")

    if _is_pythonanywhere():
        _worker()
    else:
        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()
