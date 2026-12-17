import json
import logging
import math
import re
import threading
import time
import uuid

from django.conf import settings
from django.db import close_old_connections
import paho.mqtt.client as mqtt
import paho.mqtt.publish as mqtt_publish

from .models import Dht11, LedState
from .services import traiter_mesure

logger = logging.getLogger(__name__)

_bg_lock = threading.Lock()
_bg_started = False
_bg_client = None
_bg_connected = False


def get_topic_prefix():
    return getattr(settings, 'MQTT_TOPIC_PREFIX', '').strip('/')


def get_led_topic(device_id=None):
    """Retourne le topic MQTT de commande LED pour un équipement donné."""
    default_device = getattr(settings, 'MQTT_DEFAULT_DEVICE_ID', 'esp8266-001')
    target_device = (device_id or default_device).strip() or default_device
    prefix = get_topic_prefix()
    base = f"{prefix}/" if prefix else ""
    return f"{base}devices/{target_device}/cmd/led", target_device


def get_sensor_topic(device_id=None):
    """Retourne le topic MQTT capteur DHT11 pour un équipement donné."""
    default_device = getattr(settings, 'MQTT_DEFAULT_DEVICE_ID', 'esp8266-001')
    target_device = (device_id or default_device).strip() or default_device
    prefix = get_topic_prefix()
    base = f"{prefix}/" if prefix else ""
    return f"{base}sensors/{target_device}/dht11"


def get_subscription_topics():
    prefix = get_topic_prefix()
    base = f"{prefix}/" if prefix else ""
    sensor_topic = getattr(settings, 'MQTT_SENSOR_TOPIC', f"{base}sensors/+/dht11")
    led_cmd_topic = f"{base}devices/+/cmd/led"
    led_state_topic = getattr(settings, 'MQTT_LED_STATE_TOPIC', f"{base}devices/+/state/led")
    return sensor_topic, led_cmd_topic, led_state_topic


def handle_mqtt_message(topic, payload_bytes, log_fn=None, err_fn=None):
    """
    Traite un message MQTT entrant (DHT11 ou LED) et met à jour la base de données.
    """
    close_old_connections()
    prefix = get_topic_prefix()

    try:
        payload_str = payload_bytes.decode('utf-8', errors='replace').strip()
    except Exception as exc:
        if err_fn:
            err_fn(f"[MQTT] Erreur décodage payload sur {topic} : {exc}")
        return

    parts = topic.split('/')
    if prefix and parts and parts[0] == prefix:
        parts = parts[1:]

    # 1. Messages capteurs DHT11 : sensors/<device_id>/dht11
    if len(parts) == 3 and parts[0] == 'sensors' and parts[2] == 'dht11':
        device_id = parts[1] or 'esp8266-001'
        try:
            try:
                data = json.loads(payload_str)
            except json.JSONDecodeError:
                fixed_json = re.sub(r'([{,]\s*)([A-Za-z_][A-Za-z0-9_]*)(\s*:)', r'\1"\2"\3', payload_str)
                data = json.loads(fixed_json)

            if not isinstance(data, dict):
                raise ValueError("Le payload JSON doit être un objet.")

            raw_temp = data.get('temperature') if data.get('temperature') is not None else data.get('temp')
            raw_hum = data.get('humidity') if data.get('humidity') is not None else data.get('hum')

            if raw_temp is None or raw_hum is None:
                raise ValueError("Champs 'temperature'/'humidity' (ou 'temp'/'hum') manquants.")

            temp = float(raw_temp)
            hum = float(raw_hum)
            if math.isnan(temp) or math.isnan(hum):
                raise ValueError("Valeur NaN reçue.")

            entry = Dht11.objects.create(
                device_id=device_id,
                temp=temp,
                hum=hum,
            )
            traiter_mesure(entry)
            msg = f"[MQTT] {topic} -> Temp={temp:.1f}°C, Hum={hum:.1f}% (Enregistré ID #{entry.id})"
            if log_fn:
                log_fn(msg)
            else:
                print(msg, flush=True)
        except Exception as exc:
            err_msg = f"[MQTT] Payload invalide sur {topic} ({payload_str}) : {exc}"
            if err_fn:
                err_fn(err_msg)
            else:
                logger.warning(err_msg)
        return

    # 2. Messages commande/état LED : devices/<device_id>/cmd/led ou devices/<device_id>/state/led
    if len(parts) == 4 and parts[0] == 'devices' and parts[3] == 'led' and parts[2] in ('cmd', 'state'):
        device_id = parts[1] or 'esp8266-001'
        cmd = payload_str.upper()
        if cmd in ('ON', 'OFF'):
            LedState.objects.update_or_create(
                device_id=device_id,
                defaults={'state': cmd},
            )
            msg = f"[MQTT] {topic} -> LED [{device_id}] = {cmd}"
            if log_fn:
                log_fn(msg)
            else:
                print(msg, flush=True)


def create_mqtt_client(client_id_prefix="django-iot"):
    prefix = get_topic_prefix() or "local"
    unique_id = f"{client_id_prefix}-{prefix}-{uuid.uuid4().hex[:8]}"
    if hasattr(mqtt, 'CallbackAPIVersion'):
        return mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=unique_id,
        )
    return mqtt.Client(client_id=unique_id)


def start_mqtt_background_subscriber():
    """
    Démarre automatiquement le subscriber MQTT en arrière-plan dans Django
    (aucun second terminal nécessaire : dès que runserver tourne, MQTT écoute l'ESP8266).
    """
    global _bg_started, _bg_client, _bg_connected

    with _bg_lock:
        if _bg_started:
            return
        _bg_started = True

    broker_host = getattr(settings, 'MQTT_BROKER_HOST', 'broker.hivemq.com')
    broker_port = int(getattr(settings, 'MQTT_BROKER_PORT', 1883))
    keepalive = int(getattr(settings, 'MQTT_KEEPALIVE', 60))
    sensor_topic, led_cmd_topic, led_state_topic = get_subscription_topics()

    client = create_mqtt_client("django-auto")
    _bg_client = client

    def on_connect(c, userdata, flags, reason_code, properties=None):
        global _bg_connected
        rc = getattr(reason_code, 'value', reason_code)
        if rc == 0:
            _bg_connected = True
            c.subscribe(sensor_topic, qos=1)
            c.subscribe(led_cmd_topic, qos=1)
            c.subscribe(led_state_topic, qos=1)
            print(f"[MQTT AUTO] MQTT connecté ({broker_host}:{broker_port})", flush=True)
            print(f"[MQTT AUTO] Écoute : {sensor_topic} | {led_cmd_topic}", flush=True)
        else:
            _bg_connected = False
            print(f"[MQTT AUTO] Échec connexion broker (code={reason_code})", flush=True)

    def on_disconnect(c, userdata, disconnect_flags, reason_code=None, properties=None):
        global _bg_connected
        _bg_connected = False

    def on_message(c, userdata, msg):
        handle_mqtt_message(msg.topic, msg.payload)

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    client.reconnect_delay_set(min_delay=1, max_delay=30)

    def _connect_loop():
        while True:
            try:
                client.connect(broker_host, broker_port, keepalive)
                client.loop_start()
                break
            except Exception as exc:
                print(f"[MQTT AUTO] Broker {broker_host}:{broker_port} indisponible ({exc}), nouvelle tentative dans 5s...", flush=True)
                time.sleep(5)

    thread = threading.Thread(target=_connect_loop, name="django-mqtt-auto", daemon=True)
    thread.start()


def publish_led_command(state, device_id=None):
    """
    Publie une commande LED ('ON' ou 'OFF') sur le broker MQTT
    et enregistre le dernier état demandé en base de données.
    """
    normalized = str(state).strip().upper()
    if normalized not in ('ON', 'OFF'):
        return False, "Commande invalide : utilisez 'ON' ou 'OFF'."

    host = getattr(settings, 'MQTT_BROKER_HOST', 'broker.hivemq.com')
    port = int(getattr(settings, 'MQTT_BROKER_PORT', 1883))
    topic, target_device = get_led_topic(device_id)

    try:
        # Réutilise le client MQTT déjà connecté en arrière-plan si actif (envoi instantané)
        if _bg_client is not None and _bg_connected:
            info = _bg_client.publish(topic, payload=normalized, qos=1, retain=False)
            info.wait_for_publish(timeout=5)
        else:
            mqtt_publish.single(
                topic=topic,
                payload=normalized,
                hostname=host,
                port=port,
                qos=1,
                retain=False,
            )

        LedState.objects.update_or_create(
            device_id=target_device,
            defaults={'state': normalized},
        )
        logger.info(f"Commande MQTT publiée : {topic} -> {normalized}")
        return True, f"LED {normalized} envoyée sur {topic}"
    except Exception as exc:
        logger.error(f"Erreur publication MQTT ({host}:{port}, {topic}) : {exc}")
        return False, f"Erreur connexion broker MQTT ({host}:{port}) : {exc}"
