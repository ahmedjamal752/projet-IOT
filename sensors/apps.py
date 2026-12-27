import os
import sys
from django.apps import AppConfig


class SensorsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'sensors'

    def ready(self):
        import sensors.signals  # noqa: F401

        if os.getenv('MQTT_AUTO_START', 'true').lower() != 'true':
            return

        # PythonAnywhere (plan gratuit) bloque le port TCP sortant 1883 ;
        # l'ESP8266 y envoie ses mesures directement via HTTP POST /api/post.
        if os.getenv('PYTHONANYWHERE_DOMAIN') or os.getenv('PYTHONANYWHERE_SITE'):
            return

        blocked_commands = {
            'makemigrations', 'migrate', 'check', 'shell', 'test',
            'mqtt_subscriber', 'collectstatic', 'createsuperuser', 'init_operateurs',
        }
        is_manage_py = bool(sys.argv) and sys.argv[0].replace('\\', '/').endswith('manage.py')

        if is_manage_py:
            is_runserver = 'runserver' in sys.argv
            is_blocked = any(cmd in sys.argv for cmd in blocked_commands)
            should_start = (
                is_runserver
                and not is_blocked
                and (os.environ.get('RUN_MAIN') == 'true' or '--noreload' in sys.argv)
            )
        else:
            # Serveur WSGI/ASGI (ex: production)
            should_start = True

        if should_start:
            from sensors.mqtt_client import start_mqtt_background_subscriber
            start_mqtt_background_subscriber()
