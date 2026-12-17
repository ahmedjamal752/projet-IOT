import time
from django.conf import settings
from django.core.management.base import BaseCommand

from sensors.mqtt_client import (
    create_mqtt_client,
    get_subscription_topics,
    handle_mqtt_message,
)


class Command(BaseCommand):
    help = "Lance le subscriber MQTT Django en mode terminal (optionnel : déjà démarré automatiquement avec runserver)."

    def handle(self, *args, **options):
        broker_host = getattr(settings, 'MQTT_BROKER_HOST', 'broker.hivemq.com')
        broker_port = int(getattr(settings, 'MQTT_BROKER_PORT', 1883))
        keepalive = int(getattr(settings, 'MQTT_KEEPALIVE', 60))
        sensor_topic, led_cmd_topic, led_state_topic = get_subscription_topics()

        def on_connect(client, userdata, flags, reason_code, properties=None):
            rc = getattr(reason_code, 'value', reason_code)
            if rc == 0:
                self.stdout.write(self.style.SUCCESS("MQTT connecté"))
                self.stdout.write(f"Broker : {broker_host}:{broker_port}")
                client.subscribe(sensor_topic, qos=1)
                client.subscribe(led_cmd_topic, qos=1)
                client.subscribe(led_state_topic, qos=1)
                self.stdout.write(f"Abonné aux topics : {sensor_topic}, {led_cmd_topic}, {led_state_topic}")
                self.stdout.flush()
            else:
                self.stderr.write(self.style.ERROR(f"Échec connexion MQTT (code={reason_code})"))
                self.stderr.flush()

        def on_disconnect(client, userdata, disconnect_flags, reason_code=None, properties=None):
            self.stdout.write(self.style.WARNING(f"Déconnecté du broker MQTT (code={reason_code}). Reconnexion..."))
            self.stdout.flush()

        def on_message(client, userdata, msg):
            handle_mqtt_message(
                msg.topic,
                msg.payload,
                log_fn=lambda text: (self.stdout.write(self.style.SUCCESS(text)), self.stdout.flush()),
                err_fn=lambda text: (self.stderr.write(self.style.ERROR(text)), self.stderr.flush()),
            )

        client = create_mqtt_client("django-cli")
        client.on_connect = on_connect
        client.on_disconnect = on_disconnect
        client.on_message = on_message
        client.reconnect_delay_set(min_delay=1, max_delay=30)

        self.stdout.write(f"Connexion au broker MQTT {broker_host}:{broker_port}...")
        self.stdout.flush()
        while True:
            try:
                client.connect(broker_host, broker_port, keepalive)
                client.loop_forever()
            except KeyboardInterrupt:
                self.stdout.write(self.style.WARNING("\nArrêt du subscriber MQTT."))
                try:
                    client.disconnect()
                except Exception:
                    pass
                break
            except Exception as exc:
                self.stderr.write(
                    self.style.ERROR(
                        f"Impossible de joindre le broker MQTT ({broker_host}:{broker_port}) : {exc}. "
                        f"Nouvelle tentative dans 5s..."
                    )
                )
                self.stderr.flush()
                time.sleep(5)
