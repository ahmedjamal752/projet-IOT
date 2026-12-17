---
name: mqtt-iot-integration
description: >-
  Use this skill when working on MQTT messaging, Mosquitto or HiveMQ broker configuration,
  ESP8266 firmware (esp8266_dht_led.ino), DHT11 telemetry ingestion, or remote LED ON/OFF
  actuation in this IoT project (sensors/mqtt_client.py, sensors/apps.py,
  sensors/management/commands/mqtt_subscriber.py). Activate for topic routing, payload
  parsing, QoS, reconnection handling, connection diagnostics, or hardware-to-Django
  integration debugging.
---

# MQTT & ESP8266 IoT Integration

Protocol, topic, hardware, and reliability guide for MQTT communication between the
ESP8266 (DHT11 sensor + LED actuator), the Mosquitto/HiveMQ broker, and the Django backend.

## 1. Existing MQTT Architecture & Topic Contract

All MQTT logic is centralized in `sensors/mqtt_client.py` (`paho-mqtt>=2.0`, `CallbackAPIVersion.VERSION2`),
configured via `.env` and `iot_backend/settings.py`:

- **Broker Settings**:
  - `MQTT_BROKER_HOST` (default in `settings.py`: `broker.hivemq.com`; local Mosquitto in `.env.example`: `127.0.0.1`)
  - `MQTT_BROKER_PORT` (default `1883`)
  - `MQTT_KEEPALIVE` (default `60`)
  - `MQTT_DEFAULT_DEVICE_ID` (default `esp8266-001`)
  - `MQTT_TOPIC_PREFIX` (default `ahmed972`, stripped of leading/trailing `/`; empty string disables prefix)
- **Canonical Topics** (never invent different topic patterns without updating both Django and `esp8266_dht_led.ino`):
  - **DHT11 Telemetry (ESP8266 → Django)**: `<prefix>/sensors/<device_id>/dht11` (Django subscribes to `<prefix>/sensors/+/dht11`, QoS 1)
  - **LED Command (Django → ESP8266)**: `<prefix>/devices/<device_id>/cmd/led` (published with QoS 1, `retain=False`)
  - **LED State Ack (ESP8266 → Django)**: `<prefix>/devices/<device_id>/state/led` (Django subscribes to `<prefix>/devices/+/state/led`, QoS 1)
- **Payload Formats**:
  - **DHT11 JSON**: `{"temperature": 24.5, "humidity": 52.0}` (`handle_mqtt_message` also accepts `temp`/`hum` keys and unquoted-key fallback, validates finite floats, and rejects `NaN`).
  - **LED Command/State**: Plain uppercase string `"ON"` or `"OFF"` (ESP8266 also accepts `"1"`/`"0"` and echoes `"ON"`/`"OFF"` back to `TOPIC_LED_STATE`).

## 2. Subscriber Lifecycle (Avoid Duplicate Clients)

Django supports two subscriber modes — never run both simultaneously against the same database unless intended:

1. **Auto-start background thread** (`sensors/apps.py` → `SensorsConfig.ready()`):
   - Starts `start_mqtt_background_subscriber()` automatically during `manage.py runserver` (only in the reloader child `RUN_MAIN == 'true'` or `--noreload`, never during `migrate`, `test`, `check`, or `mqtt_subscriber`) and under WSGI/ASGI.
   - Controlled by `MQTT_AUTO_START=true|false`.
   - `publish_led_command()` reuses the connected `_bg_client` for low-latency publishing, falling back to `paho.mqtt.publish.single()` if disconnected.
2. **Dedicated CLI worker** (`python manage.py mqtt_subscriber`):
   - Useful for isolated terminal diagnostics or production worker processes (set `MQTT_AUTO_START=false` on the web process if using a separate subscriber process).

## 3. ESP8266 Hardware & Firmware (`esp8266_dht_led.ino`)

- **Pinout**:
  - `DHT11` data pin: `D2` (`GPIO4`)
  - External LED: `D1` (`GPIO5`) + 220 Ω resistor → `GND` (active `HIGH`)
  - Onboard LED: `LED_BUILTIN` (active `LOW`)
- **Timing & Network**:
  - Publishes DHT11 readings every `10000 ms` (`PUBLISH_INTERVAL_MS`), skipping `isnan()` reads.
  - Non-blocking MQTT reconnect every `5000 ms` (`RECONNECT_INTERVAL_MS`) using a unique `clientId` (`ESP.getChipId()` + random suffix).
  - Forces `WIFI_PHY_MODE_11G` and `WIFI_NONE_SLEEP` for 2.4 GHz Wi-Fi 6 (802.11ax) router compatibility.
- **Broker Alignment Check**: When switching between local **Mosquitto** (`127.0.0.1` / LAN IP of the Django host) and public **HiveMQ** (`broker.hivemq.com`), ensure `MQTT_BROKER`, `MQTT_PORT`, and the topic prefix match across `.env`, `settings.py`, and `esp8266_dht_led.ino`. Note that `127.0.0.1` on Django requires the ESP8266 to target the host machine's LAN IP (and Mosquitto `listener 1883` + firewall allowance).

## 4. Connection Management & Error Handling Guidelines

- Always call `django.db.close_old_connections()` inside `handle_mqtt_message()` before ORM writes to prevent stale DB connections in long-lived MQTT threads.
- Keep unique MQTT `client_id` values (`create_mqtt_client`) so brokers do not kick off competing clients in a reconnect loop.
- Use `client.reconnect_delay_set(min_delay=1, max_delay=30)` and wrap `client.connect()` in retry loops so Django starts cleanly even if Mosquitto is temporarily offline.
- Validate incoming telemetry ranges (reject `NaN`, `Inf`, missing fields, non-JSON) and log malformed payloads via `logger.warning()` without crashing the Paho network loop.
- On LED publish failure, never falsely flip `LedState` in the database; return `(False, reason)` so `/api/led/` responds with HTTP `502` and surfaces a clear error toast to the operator.

## 5. Verification & Diagnostics

- **Mosquitto CLI smoke test** (replace `<host>` and `<prefix>` with your `.env` values):
  ```bash
  # Publish a test DHT11 reading
  mosquitto_pub -h <host> -p 1883 -t "<prefix>/sensors/esp8266-001/dht11" -m '{"temperature":24.5,"humidity":48.0}'

  # Subscribe to LED commands
  mosquitto_sub -h <host> -p 1883 -t "<prefix>/devices/+/cmd/led" -v
  ```
- **Unit testing without a live broker**: Call `handle_mqtt_message(topic, payload_bytes)` directly in Django tests to verify `Dht11` creation, `LedState` updates, and invalid payload rejection, and mock `publish_led_command` / `paho.mqtt` for failure scenarios.
