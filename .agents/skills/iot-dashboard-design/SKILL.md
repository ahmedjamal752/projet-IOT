---
name: iot-dashboard-design
description: >-
  Use this skill when designing, styling, refactoring, or extending the ThermoPulse IoT
  frontend dashboard (Django Templates, Bootstrap 5.3, Chart.js, Vanilla JS, CSS design tokens).
  Activate for UI/UX redesigns, responsive layouts, temperature and humidity telemetry cards,
  24h thermal heatmaps, historical Chart.js charts, device status panels, remote LED ON/OFF
  controls, incident/chatgroup views, accessibility, or theming while preserving existing
  backend routes and business logic. Always pairs with the installed ui-ux-pro-max skill for
  visual design intelligence.
---

# IoT Dashboard Design (ThermoPulse Frontend)

Specialized frontend design and implementation guide for this Django-based IoT monitoring
dashboard (`sensors/templates/sensors/`, `sensors/static/sensors/`). It pairs with the
installed `ui-ux-pro-max` skill so visual decisions come from verified design intelligence
without rewriting or breaking the project's Django backend or MQTT logic.

## 1. Existing Frontend Stack & Boundaries

Preserve the existing stack — do **not** introduce Node bundlers, React, or rewrite backend views:

- **Templates**: Server-rendered Django Templates in `sensors/templates/sensors/`
  - Shell: `base.html`, `partials/_navbar.html`, `partials/_messages.html`
  - Dashboard: `dashboard.html`, `partials/_led_control.html`, `partials/_heatmap.html`, `partials/_test_lab.html`
  - Incidents: `incidents.html` (including escalation ladder and Bootstrap chatgroup modals)
- **Styling**: Custom CSS variables & components in `sensors/static/sensors/css/design-system.css` layered on Bootstrap 5.3.3 (grid/modals/utilities) and FontAwesome 6.5.1.
- **Interactivity & Charts**: Vanilla JS in `sensors/static/sensors/js/app.js` + Chart.js (CDN) for Temperature and Humidity time-series charts.
- **Strict Logic Preservation Rule**: Never invent new API routes, rename form field names, or alter Django view/model/MQTT business logic when updating the UI. Consume only the existing template context variables and JSON endpoints.

## 2. Mandatory Integration with `ui-ux-pro-max`

Before proposing a new palette, typography pairing, layout overhaul, or chart treatment, run
focused queries against the installed `ui-ux-pro-max` skill (use `python` on Windows):

```bash
# 1. Generate or refresh an IoT monitoring design system (high density for dashboards)
python .agents/skills/ui-ux-pro-max/scripts/search.py "iot telemetry monitoring dashboard" --design-system --density 8 -p "ThermoPulse IoT"

# 2. Targeted domain lookups (one intent per query)
python .agents/skills/ui-ux-pro-max/scripts/search.py "real-time sensor telemetry line chart" --domain chart
python .agents/skills/ui-ux-pro-max/scripts/search.py "dark mode industrial dashboard" --domain style
python .agents/skills/ui-ux-pro-max/scripts/search.py "status badge live indicator" --domain ux
python .agents/skills/ui-ux-pro-max/scripts/search.py "tabular numbers dashboard" --domain typography
```

Verify returned results fit a **desktop + mobile web telemetry dashboard** (ignore native iOS/Android-only rules like SwiftUI or safe-area notches). Do not duplicate `ui-ux-pro-max` datasets inside this skill.

## 3. Existing Frontend-to-Backend Contracts (Do Not Break)

Preserve these exact URLs, payloads, and form fields when modifying templates or `app.js`:

| Feature | Endpoint / Form Action | Required Inputs / Response Fields |
| :--- | :--- | :--- |
| Dashboard date filter | `GET /dashboard/?date=YYYY-MM-DD` | Query param `date` |
| Live telemetry polling | `GET /api/dashboard-data/` | Returns `device_id`, `temp`, `hum`, `dt`, `minutes_since`, `is_delayed`, `is_normal`, `led_state`, `active_incident` |
| Remote LED ON/OFF | `POST /api/led/` (JSON + `X-CSRFToken`) | Body `{"state": "ON"\|"OFF", "device_id": "..."}` → returns `{ok, device_id, state, message}` |
| CSV export | `GET /export/csv/` or `/export/csv/?date={{ selected_date }}` | Direct download link |
| Test lab simulation | `POST /simulate/` (`{% csrf_token %}`) | `action` in `single`, `batch_alerts_4`, `batch_alerts_7`, `resolve`; `temp`, `hum` for `single` |
| Incident chat comment | `POST /incidents/<id>/comment/` (`{% csrf_token %}`) | `auteur` (`Opérateur 1`/`2`/`3`), `message` |

Keep template context keys intact: `latest_reading`, `minutes_since_last`, `is_delayed`,
`freshness_status`, `active_incident`, `selected_date`, `day_readings`, `day_readings_count`,
`stats`, `conformity_rate`, `hourly_matrix`, `chart_labels_json`, `chart_temps_json`,
`chart_hums_json`, `temp_min`, `temp_max`, `led_state`, `led_updated_at`, `mqtt_device_id`,
`mqtt_broker`, `mqtt_sensor_topic`, `mqtt_led_topic`.

## 4. IoT Dashboard UI/UX Standards

1. **Telemetry Hierarchy & Readability**
   - Always render numeric readings, timestamps, IDs, and MQTT topics in monospace with `font-variant-numeric: tabular-nums` so live updates never cause horizontal jitter.
   - Surface primary live KPIs above the fold: Temperature (°C) with target range (`temp_min`–`temp_max`), Relative Humidity (%), Signal Freshness (≤ 20 min rule), Active Incident badge, and Remote LED state.
2. **Semantic Signal Palette (Never Color-Only)**
   - Reserve strong chromatic colors strictly for operational status: Conforme/Online (emerald/green), Warning/LED ON (amber), Alert/Out-of-Range/Delayed (crimson/red), Humidity/Cold (cobalt/cyan).
   - Pair every colored dot or badge with an explicit text label and icon (`aria-hidden="true"` on decorative icons) for color-blind accessibility.
3. **Charts & 24h Thermal Matrix**
   - Read chart colors dynamically from CSS custom properties (`getComputedStyle(document.documentElement)`) so themes (Light/Dark) automatically apply to Chart.js grids, ticks, tooltips, and threshold lines.
   - Keep `temp_min` and `temp_max` reference lines clearly marked on the Temperature chart and `0–100%` bounds on the Humidity chart.
   - Provide clean empty-state messaging when a selected date has zero readings, and append live points smoothly during `/api/dashboard-data/` polling without full page reloads.
4. **Actuator (LED) & Device Status Controls**
   - Provide immediate tactile feedback: loading spinner while awaiting `/api/led/`, disabled double-click lock, accessible `aria-pressed` state, visual lamp glow, and toast notification for success/failure.
   - Group device metadata (`mqtt_device_id`, broker host/port, sensor topic, LED command topic, freshness status) into a scannable diagnostics block.
5. **Responsive Shell & Accessibility**
   - Collapsible off-canvas sidebar drawer below `992px` with backdrop, focus return, and `Escape` key dismissal.
   - Support `@media (prefers-reduced-motion: reduce)`, maintain ≥ 4.5:1 text contrast in all themes, ensure interactive controls have ≥ 40–44px touch targets on mobile, and never obscure keyboard focus behind sticky topbars.

## 5. Verification Checklist After UI Changes

1. Run `python manage.py check` to confirm Django template/static configuration is valid.
2. Test `/dashboard/` (with data and with an empty date) and `/incidents/` across desktop (`1440px`), tablet (`768px`), and mobile (`375px`) viewports.
3. Verify zero browser console errors, working `/api/dashboard-data/` 10s live sync + Pause/Resume, working LED ON/OFF POST with CSRF token, working table filters, working Chart.js rendering, and working incident modal chat forms.
