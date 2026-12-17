---
name: django-iot-backend
description: >-
  Use this skill when developing, reviewing, validating, testing, or securing the Django 6
  and Django REST Framework backend of this IoT project (iot_backend/ and sensors/). Activate
  for model changes, migrations, DRF serializers and API views, sensor data validation,
  incident escalation logic, notification services, CSV exports, authentication/permissions,
  error handling, and Django unit/integration tests.
---

# Django IoT Backend (`iot_backend` & `sensors`)

Backend architecture, API design, data validation, and operational guidelines tailored to
this existing Django 6 + Django REST Framework IoT platform.

## 1. Current Project Architecture

- **Project Config**: `iot_backend/settings.py`, `iot_backend/urls.py`, `iot_backend/wsgi.py`, `iot_backend/asgi.py`
- **Database**: SQLite (`db.sqlite3` at project root, configured in `DATABASES['default']`).
- **Environment Loading**: `python-dotenv` loads `.env` at the top of `settings.py` (reference `.env.example` for expected keys; never hardcode or commit credentials).
- **App**: `sensors/`
  - **Models (`sensors/models.py`)**:
    - `Dht11(device_id, temp, hum, dt)` — historical sensor readings (`auto_now_add=True` on `dt`).
    - `LedState(device_id [unique], state ['ON'|'OFF'], updated_at)` — persisted remote LED actuator state.
    - `Incident(date_debut, date_fin, compteur_alertes, temp_max, etat ['ACTIF'|'RESOLU'], operateurs_invites [JSONField])` — thermal anomaly lifecycle with `duree_str` property.
    - `IncidentMessage(incident [FK], auteur, message, is_system, date_envoi)` — collaborative operator chatgroup & system logs.
  - **Signals (`sensors/signals.py`, wired in `sensors/apps.py`)**:
    - `post_save` on `Dht11` (`created=True`) triggers `incident_manager.process_sensor_reading(instance)` automatically — never call `process_sensor_reading()` manually after `Dht11.objects.create()` or incidents will be double-counted.
  - **Incident & Notification Pipeline**:
    - `sensors/incident_manager.py`: checks temperature against `[TEMP_MIN, TEMP_MAX]`, opens/updates/resolves `Incident`, escalates operators (Op 1 at 1, Op 2 at ≥ 4, Op 3 at ≥ 7).
    - `sensors/notifications.py`: async background worker threads with 5-minute cooldown (`_ALERT_COOLDOWN_SECONDS = 300`) for Gmail SMTP / console email (Django 6 `MAILERS`), WhatsApp (Green-API / CallMeBot / Twilio), Telegram, and Twilio Voice.
  - **DRF & Web Views (`sensors/api.py`, `sensors/serializers.py`, `sensors/views.py`, `sensors/urls.py`)**:
    - `GET /api/get` (`api.Dlist`) & `POST /api/post` (`api.Dhtviews`) — DRF endpoints using `DHT11serialize`.
    - `GET /dashboard/`, `GET /api/dashboard/` — main dashboard HTML view (`?date=YYYY-MM-DD`).
    - `GET /api/dashboard-data/` — live JSON polling payload.
    - `GET/POST /api/led/`, `/led/control/` — LED status & MQTT command endpoint (supports JSON AJAX and HTML forms).
    - `GET /incidents/`, `POST /incidents/<id>/comment/` — incident history and operator-authorized comments.
    - `GET /export/csv/` — UTF-8-SIG semicolon CSV export.
    - `POST /simulate/` — test reading/escalation injector.

## 2. Preservation & Backward-Compatibility Rules

- **Never break existing URLs** (`/api/get`, `/api/post`, `/api/dashboard-data/`, `/api/led/`, `/dashboard/`, `/incidents/`, `/export/csv/`, `/simulate/`).
- **Respect the user's scope**: If the user asks for frontend-only changes, do **not** alter `models.py`, `views.py`, `api.py`, `incident_manager.py`, or `settings.py`.
- **Inspect before migrating**: Always check existing migrations (`sensors/migrations/0001`–`0003`) before adding fields or indexes.

## 3. Backend Best Practices & Improvement Patterns

Apply these patterns only when backend changes are requested or approved:

1. **Sensor Data Validation (DRF & Views)**
   - In `DHT11serialize`, add field-level validation (`validate_temp`, `validate_hum`) rejecting `None`/`NaN`/`Inf` and physically impossible DHT11 bounds (e.g., `-40.0 <= temp <= 80.0`, `0.0 <= hum <= 100.0`), and normalize `device_id`.
   - Return structured HTTP `400 Bad Request` JSON payloads on invalid inputs rather than uncaught `ValueError`/`TypeError`.
2. **Historical Measurements & Query Performance**
   - Avoid loading unbounded `Dht11.objects.all()` in `/api/get` when history grows; support optional query filters (`?device_id=`, `?date=`, `?limit=`) and DRF pagination while keeping backwards-compatible JSON response keys (`{'data': ...}`).
   - Add DB indexes on `(dt)` and `(device_id, dt)` via a Django migration when query volume grows, and replace the 24-query hourly loop in `dashboard_view` with `TruncHour('dt')` aggregation only if backend optimization is requested.
3. **Configuration & Threshold Consistency**
   - Keep `INSTALLED_APPS` defined once in `settings.py` (currently duplicated at lines 38 and 192).
   - Keep `TEMP_MIN`/`TEMP_MAX` aligned with `settings.ALERT_TEMP_THRESHOLD`, CSV export labels, and `simulate_reading` (`resolve` action must inject a temperature inside `[TEMP_MIN, TEMP_MAX]`).
   - Move `SECRET_KEY`, `DEBUG`, and `ALLOWED_HOSTS` to environment variables with safe dev fallbacks before production deployment.
4. **Authentication & Secure Device Control**
   - Keep Django CSRF protection active on all session-authenticated `POST` endpoints (`/api/led/`, `/simulate/`, `/incidents/<id>/comment/`).
   - When adding authentication to REST APIs (`/api/post`, `/api/led/`), use DRF `authentication_classes` / `permission_classes` (e.g., `SessionAuthentication` + Token/API-Key for ESP8266 or external clients) so browser AJAX calls continue working seamlessly.
5. **Error Handling & Logging**
   - Use Python `logging.getLogger(__name__)` instead of bare `except: pass`.
   - Return appropriate HTTP status codes (`400` invalid payload, `403` unauthorized operator/device, `404` missing resource, `502` MQTT broker unreachable).

## 4. Verification Workflow

Run these checks after any backend modification (using the workspace `.venv` if present):

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test sensors
```

Write focused Django `TestCase` / DRF `APITestCase` tests in `sensors/tests.py` covering:
- `POST /api/post` valid & invalid sensor payloads and automatic `Incident` creation via `post_save` signal.
- `GET /api/get` and `GET /api/dashboard-data/` response schemas.
- `GET`/`POST /api/led/` with mocked `publish_led_command` (success `200`, invalid state `400`/`502`, broker error `502`).
- Operator escalation rules (`Opérateur 1`, `2`, `3`) on `/incidents/<id>/comment/`.
