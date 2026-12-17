import csv
import json
from datetime import datetime
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Min, Max, Count
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from .models import Dht11, Incident, IncidentMessage, LedState, Operateur
from .services import traiter_mesure, TEMP_MIN, TEMP_MAX
from .mqtt_client import publish_led_command, get_led_topic, get_sensor_topic

ROLE_NUM_MAP = {
    "TECH": 1,
    "MANAGER": 2,
    "CEO": 3,
}


def _get_user_profil(user):
    if not user or not user.is_authenticated:
        return None
    return Operateur.objects.filter(user=user).first()


@login_required
def dashboard_view(request):
    """
    Vue principale du Dashboard Cold Chain & IoT :
    - Protégée par authentification (@login_required)
    - Affiche nom et rôle Operateur de l'utilisateur connecté
    - Compteurs d'incidents ouverts / clôturés
    - Température & Humidité en temps réel, commande LED MQTT, Heatmap 24h, courbes et tests
    """
    profil = _get_user_profil(request.user)
    latest_reading = Dht11.objects.order_by('-id').first()

    now = timezone.now()
    minutes_since_last = None
    is_delayed = False
    freshness_status = "Aucune donnée"

    if latest_reading and latest_reading.dt:
        diff = now - latest_reading.dt
        total_seconds = max(0, int(diff.total_seconds()))
        minutes_since_last = total_seconds // 60
        seconds_remainder = total_seconds % 60

        if minutes_since_last > 20:
            is_delayed = True
            freshness_status = f"Retard critique : dernière donnée reçue il y a {minutes_since_last} min (> 20 min max)"
        else:
            freshness_status = f"Donnée conforme reçue il y a {minutes_since_last} min {seconds_remainder} s"

    active_incident = Incident.objects.filter(en_cours=True).order_by('-debut').first()
    recent_incidents = Incident.objects.all().order_by('-debut')[:5]
    open_incidents_count = Incident.objects.filter(en_cours=True).count()
    closed_incidents_count = Incident.objects.filter(en_cours=False).count()

    requested_date_str = request.GET.get('date', '').strip()
    if requested_date_str:
        try:
            selected_date = datetime.strptime(requested_date_str, '%Y-%m-%d').date()
        except ValueError:
            selected_date = now.date()
    else:
        # Par défaut : aujourd'hui si des mesures existent aujourd'hui,
        # sinon la date de la dernière mesure enregistrée pour éviter des graphiques vides
        today = now.date()
        has_today = Dht11.objects.filter(
            dt__year=today.year,
            dt__month=today.month,
            dt__day=today.day,
        ).exists()
        if has_today or not (latest_reading and latest_reading.dt):
            selected_date = today
        else:
            selected_date = latest_reading.dt.date()
    selected_date_str = selected_date.strftime('%Y-%m-%d')

    day_readings = Dht11.objects.filter(
        dt__year=selected_date.year,
        dt__month=selected_date.month,
        dt__day=selected_date.day,
    ).order_by('-dt')

    stats = day_readings.aggregate(
        min_temp=Min('temp'),
        max_temp=Max('temp'),
        avg_temp=Avg('temp'),
        min_hum=Min('hum'),
        max_hum=Max('hum'),
        avg_hum=Avg('hum'),
        total_count=Count('id'),
    )

    total_day = stats['total_count'] or 0
    if total_day > 0:
        conform_count = day_readings.filter(temp__gte=TEMP_MIN, temp__lte=TEMP_MAX).count()
        conformity_rate = round((conform_count / total_day) * 100, 1)
    else:
        conformity_rate = 100.0

    hourly_matrix = []
    for hour in range(24):
        slot_readings = day_readings.filter(dt__hour=hour)
        count = slot_readings.count()
        if count > 0:
            avg_t = slot_readings.aggregate(Avg('temp'))['temp__avg']
            avg_h = slot_readings.aggregate(Avg('hum'))['hum__avg']
            if avg_t is not None:
                is_conform = (TEMP_MIN <= avg_t <= TEMP_MAX)
                status_code = 'conforme' if is_conform else 'alerte'
            else:
                status_code = 'vide'
        else:
            avg_t = None
            avg_h = None
            status_code = 'vide'

        hourly_matrix.append({
            'hour': f"{hour:02d}h-{hour+1:02d}h",
            'count': count,
            'avg_temp': round(avg_t, 1) if avg_t is not None else None,
            'avg_hum': round(avg_h, 1) if avg_h is not None else None,
            'status': status_code,
        })

    valid_readings = day_readings.filter(dt__isnull=False)
    if valid_readings.count() > 100:
        chart_points = list(reversed(valid_readings.order_by('-dt')[:100]))
    else:
        chart_points = list(valid_readings.order_by('dt'))

    chart_labels = [p.dt.strftime('%H:%M:%S') for p in chart_points]
    chart_temps = [round(p.temp, 1) if p.temp is not None else None for p in chart_points]
    chart_hums = [round(p.hum, 1) if p.hum is not None else None for p in chart_points]

    default_device = getattr(settings, 'MQTT_DEFAULT_DEVICE_ID', 'esp8266-001')
    led_obj, _ = LedState.objects.get_or_create(device_id=default_device)
    mqtt_led_topic, _ = get_led_topic(default_device)

    context = {
        'profil': profil,
        'latest_reading': latest_reading,
        'minutes_since_last': minutes_since_last,
        'is_delayed': is_delayed,
        'freshness_status': freshness_status,
        'active_incident': active_incident,
        'recent_incidents': recent_incidents,
        'open_incidents_count': open_incidents_count,
        'closed_incidents_count': closed_incidents_count,
        'selected_date': selected_date_str,
        'day_readings': day_readings[:50],
        'day_readings_count': total_day,
        'stats': stats,
        'conformity_rate': conformity_rate,
        'hourly_matrix': hourly_matrix,
        'chart_labels_json': json.dumps(chart_labels),
        'chart_temps_json': json.dumps(chart_temps),
        'chart_hums_json': json.dumps(chart_hums),
        'temp_min': TEMP_MIN,
        'temp_max': TEMP_MAX,
        'led_state': led_obj.state,
        'led_updated_at': led_obj.updated_at,
        'mqtt_device_id': default_device,
        'mqtt_broker': f"{getattr(settings, 'MQTT_BROKER_HOST', 'broker.hivemq.com')}:{getattr(settings, 'MQTT_BROKER_PORT', 1883)}",
        'mqtt_sensor_topic': get_sensor_topic(default_device),
        'mqtt_led_topic': mqtt_led_topic,
    }
    return render(request, 'sensors/dashboard.html', context)


@login_required
def latest_json(request):
    """
    Retourne la dernière mesure DHT11 en JSON, ou 404 si aucune mesure n'existe.
    """
    latest = Dht11.objects.order_by('-id').first()
    if latest is None:
        return JsonResponse({'detail': 'Aucune mesure enregistrée.'}, status=404)
    return JsonResponse({
        'id': latest.id,
        'device_id': latest.device_id,
        'temp': latest.temp,
        'hum': latest.hum,
        'dt': latest.dt.isoformat() if latest.dt else None,
    })


@login_required
def incidents_view(request):
    """
    Page Incidents Cold Chain :
    - Requiert un profil Operateur associé (sinon 403 Forbidden)
    - Affiche les incidents, compteurs ouverts/clôturés, ACK1/ACK2/ACK3 et formulaires selon le rôle
    """
    profil = _get_user_profil(request.user)
    if profil is None:
        return HttpResponseForbidden("Profil requis")

    role_num = ROLE_NUM_MAP[profil.role]
    incidents_qs = list(Incident.objects.prefetch_related('messages').order_by('-debut'))
    for inc in incidents_qs:
        inc.user_has_acked = bool(getattr(inc, f"ack{role_num}"))
        inc.user_ack_message = getattr(inc, f"message{role_num}")

    active_incident = Incident.objects.filter(en_cours=True).order_by('-debut').first()
    open_incidents_count = Incident.objects.filter(en_cours=True).count()
    closed_incidents_count = Incident.objects.filter(en_cours=False).count()

    context = {
        'profil': profil,
        'role_num': role_num,
        'incidents': incidents_qs,
        'active_incident': active_incident,
        'open_incidents_count': open_incidents_count,
        'closed_incidents_count': closed_incidents_count,
        'temp_min': TEMP_MIN,
        'temp_max': TEMP_MAX,
    }
    return render(request, 'sensors/incidents.html', context)


@login_required
@require_POST
def acquitter(request, pk):
    """
    Acquittement sécurisé d'un incident par le rôle de l'utilisateur connecté :
    - Le rôle est déterminé STRICTEMENT côté serveur depuis Operateur
    - Empêche une seconde modification côté serveur (403 Forbidden) si déjà acquitté
    - Indépendant de la clôture (ne modifie jamais fin / duree / en_cours)
    """
    profil = _get_user_profil(request.user)
    if profil is None:
        return HttpResponseForbidden("Profil requis")

    i = get_object_or_404(Incident, pk=pk)
    n = ROLE_NUM_MAP[profil.role]
    ack = f"ack{n}"
    msg = f"message{n}"

    # Mission 2 : bloquer toute seconde modification côté serveur
    if getattr(i, ack):
        return HttpResponseForbidden("Cet incident a déjà été acquitté pour votre rôle.")

    message_text = request.POST.get("message", "").strip()
    setattr(i, ack, True)
    setattr(i, msg, message_text)
    i.save(update_fields=[ack, msg])

    # Trace également dans le chatgroup collaboratif
    role_author = {1: "Opérateur 1", 2: "Opérateur 2", 3: "Opérateur 3"}[n]
    IncidentMessage.objects.create(
        incident=i,
        auteur=f"{role_author} ({profil.get_role_display()})",
        message=f"[ACK{n}] {message_text or 'Incident acquitté.'}",
        is_system=False,
    )

    messages.success(
        request,
        f"Incident #{i.id} acquitté avec succès (ACK{n} — {profil.get_role_display()}).",
    )
    return redirect("incidents")


@login_required
@require_POST
def add_incident_comment(request, incident_id):
    """
    Ajout d'un commentaire libre dans le chatgroup de l'incident.
    L'auteur est déduit côté serveur depuis l'utilisateur connecté.
    """
    profil = _get_user_profil(request.user)
    if profil is None:
        return HttpResponseForbidden("Profil requis")

    incident = get_object_or_404(Incident, id=incident_id)
    message_text = request.POST.get('message', '').strip()

    if not message_text:
        messages.error(request, "Veuillez saisir un message.")
        return redirect(request.META.get('HTTP_REFERER', '/incidents/'))

    n = ROLE_NUM_MAP[profil.role]
    auteur_label = {1: "Opérateur 1", 2: "Opérateur 2", 3: "Opérateur 3"}[n]

    IncidentMessage.objects.create(
        incident=incident,
        auteur=auteur_label,
        message=message_text,
        is_system=False,
    )
    messages.success(request, f"Commentaire ajouté au chatgroup par {profil.get_role_display()}.")
    return redirect(request.META.get('HTTP_REFERER', '/incidents/'))


@login_required
def export_csv(request):
    """
    Exportation de l'historique au format CSV (compatible Excel avec utf-8-sig).
    Filtrable par date via paramètre ?date=YYYY-MM-DD.
    """
    date_str = request.GET.get('date', None)
    queryset = Dht11.objects.all().order_by('-dt')

    filename = "releves_temperature_humidite_complet.csv"
    if date_str:
        try:
            d = datetime.strptime(date_str, '%Y-%m-%d').date()
            queryset = queryset.filter(dt__year=d.year, dt__month=d.month, dt__day=d.day)
            filename = f"releves_iot_{date_str}.csv"
        except ValueError:
            pass

    response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    writer = csv.writer(response, delimiter=';')
    writer.writerow([
        'ID',
        'Noeud',
        'Date et Heure (UTC)',
        'Temperature (°C)',
        'Humidite (%)',
        f'Statut Conformite ({TEMP_MIN}°C - {TEMP_MAX}°C)',
    ])

    for row in queryset:
        statut = "CONFORME" if (row.temp is not None and TEMP_MIN <= row.temp <= TEMP_MAX) else "HORS NORME (ALERTE)"
        dt_str = row.dt.strftime('%Y-%m-%d %H:%M:%S') if row.dt else ""
        writer.writerow([
            row.id,
            row.device_id,
            dt_str,
            f"{row.temp:.1f}" if row.temp is not None else "",
            f"{row.hum:.1f}" if row.hum is not None else "",
            statut,
        ])

    return response


@login_required
@require_POST
def simulate_reading(request):
    """
    Module de simulation pour tester les seuils Cold Chain (2°C - 8°C),
    l'ouverture, l'escalade et la clôture d'incidents.
    """
    action = request.POST.get('action', 'single')

    if action == 'single':
        try:
            temp = float(request.POST.get('temp', 5.0))
            hum = float(request.POST.get('hum', 45.0))
        except ValueError:
            messages.error(request, "Valeurs numériques invalides pour le test.")
            return redirect(request.META.get('HTTP_REFERER', '/dashboard/'))

        dht = Dht11.objects.create(temp=temp, hum=hum)
        traiter_mesure(dht)
        messages.success(request, f"Mesure de test injectée : Temp={temp}°C, Hum={hum}%.")

    elif action == 'batch_alerts_4':
        for _ in range(4):
            dht = Dht11.objects.create(temp=9.5, hum=60.0)
            traiter_mesure(dht)
        messages.success(request, "Simulation réussie : 4 mesures hors seuil (9.5°C) injectées.")

    elif action == 'batch_alerts_7':
        for _ in range(7):
            dht = Dht11.objects.create(temp=11.0, hum=65.0)
            traiter_mesure(dht)
        messages.success(request, "Simulation réussie : 7 mesures hors seuil (11.0°C) injectées.")

    elif action == 'resolve':
        dht = Dht11.objects.create(temp=5.0, hum=45.0)
        traiter_mesure(dht)
        messages.success(request, "Simulation réussie : Température conforme (5.0°C) injectée. Incident clôturé !")

    return redirect(request.META.get('HTTP_REFERER', '/dashboard/'))


@login_required
@require_http_methods(["GET", "POST"])
def control_led(request):
    """
    Commande la LED de la carte ESP8266 à distance via MQTT.
    """
    default_device = getattr(settings, 'MQTT_DEFAULT_DEVICE_ID', 'esp8266-001')

    if request.method == 'GET':
        device_id = request.GET.get('device_id', default_device)
        led_obj, _ = LedState.objects.get_or_create(device_id=device_id)
        topic, _ = get_led_topic(device_id)
        return JsonResponse({
            'ok': True,
            'device_id': led_obj.device_id,
            'state': led_obj.state,
            'topic': topic,
            'updated_at': led_obj.updated_at.isoformat() if led_obj.updated_at else None,
        })

    is_ajax = (
        request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        or 'application/json' in (request.content_type or '')
        or 'application/json' in request.headers.get('Accept', '')
    )

    if 'application/json' in (request.content_type or ''):
        try:
            body = json.loads(request.body.decode('utf-8') or '{}')
        except json.JSONDecodeError:
            return JsonResponse({'ok': False, 'message': 'JSON invalide.'}, status=400)
        state = body.get('state', '')
        device_id = body.get('device_id', default_device)
    else:
        state = request.POST.get('state', '')
        device_id = request.POST.get('device_id', default_device)

    ok, msg = publish_led_command(state, device_id=device_id)
    normalized = str(state).strip().upper()

    if is_ajax:
        return JsonResponse({
            'ok': ok,
            'device_id': device_id,
            'state': normalized if ok else (LedState.objects.filter(device_id=device_id).values_list('state', flat=True).first() or 'OFF'),
            'message': msg,
        }, status=200 if ok else 502)

    if ok:
        messages.success(request, msg)
    else:
        messages.error(request, msg)
    return redirect(request.META.get('HTTP_REFERER', '/dashboard/'))


@login_required
def live_dashboard_data(request):
    """
    Endpoint JSON retournant l'état temps réel pour actualisation automatique AJAX.
    """
    latest = Dht11.objects.order_by('-id').first()
    active_incident = Incident.objects.filter(en_cours=True).order_by('-debut').first()
    default_device = getattr(settings, 'MQTT_DEFAULT_DEVICE_ID', 'esp8266-001')
    led_obj = LedState.objects.filter(device_id=default_device).first()

    now = timezone.now()
    minutes_since = None
    is_delayed = False
    if latest and latest.dt:
        diff = now - latest.dt
        total_sec = max(0, int(diff.total_seconds()))
        minutes_since = total_sec // 60
        is_delayed = minutes_since > 20

    data = {
        'device_id': latest.device_id if latest else default_device,
        'temp': latest.temp if latest else None,
        'hum': latest.hum if latest else None,
        'dt': latest.dt.isoformat() if latest and latest.dt else None,
        'minutes_since': minutes_since,
        'is_delayed': is_delayed,
        'is_normal': bool(latest and latest.temp is not None and TEMP_MIN <= latest.temp <= TEMP_MAX),
        'led_state': led_obj.state if led_obj else 'OFF',
        'open_incidents_count': Incident.objects.filter(en_cours=True).count(),
        'closed_incidents_count': Incident.objects.filter(en_cours=False).count(),
        'active_incident': {
            'id': active_incident.id,
            'compteur_alertes': active_incident.compteur_alertes,
            'temp_min': active_incident.temperature_min,
            'temp_max': active_incident.temperature_max,
            'operateurs': active_incident.operateurs_invites,
            'duree': active_incident.duree_str,
        } if active_incident else None,
    }
    return JsonResponse(data)
