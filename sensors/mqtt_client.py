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

from .models import Dht11
from .services import traiter_mesure

logger = logging.getLogger(__name__)

_bg_lock = threading.Lock()
_bg_started = False
_bg_client = None
_bg_connected = False


def get_topic_prefix():
    return getattr(settings, 'MQTT_TOPIC_PREFIX', '').strip('/')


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
    return (sensor_topic,)


def handle_mqtt_message(topic, payload_bytes, log_fn=None, err_fn=None):
    """
    Traite un message MQTT entrant du capteur DHT11 et met à jour la base de données.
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

    # Messages capteurs DHT11 : sensors/<device_id>/dht11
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
    pour la télémétrie DHT11 (ESP8266).
    """
    global _bg_started, _bg_client, _bg_connected

    with _bg_lock:
        if _bg_started:
            return
        _bg_started = True

    broker_host = getattr(settings, 'MQTT_BROKER_HOST', 'broker.hivemq.com')
    broker_port = int(getattr(settings, 'MQTT_BROKER_PORT', 1883))
    keepalive = int(getattr(settings, 'MQTT_KEEPALIVE', 60))
    (sensor_topic,) = get_subscription_topics()

    client = create_mqtt_client("django-auto")
    _bg_client = client

    def on_connect(c, userdata, flags, reason_code, properties=None):
        global _bg_connected
        rc = getattr(reason_code, 'value', reason_code)
        if rc == 0:
            _bg_connected = True
            c.subscribe(sensor_topic, qos=1)
            print(f"[MQTT AUTO] MQTT connecté ({broker_host}:{broker_port})", flush=True)
            print(f"[MQTT AUTO] Écoute capteur : {sensor_topic}", flush=True)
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
