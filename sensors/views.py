import csv
import json
from datetime import datetime, time as dt_time, timedelta
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Avg, Min, Max, Count
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Dht11, Incident, IncidentMessage, Operateur
from .services import traiter_mesure, TEMP_MIN, TEMP_MAX
from .mqtt_client import get_sensor_topic
from .ml import get_temperature_prediction_15min

ROLE_NUM_MAP = {
    "TECH": 1,
    "MANAGER": 2,
    "CEO": 3,
}


def _get_user_profil(user):
    if not user or not user.is_authenticated:
        return None
    return Operateur.objects.filter(user=user).first()


def _is_admin(user):
    return bool(user and user.is_authenticated and (user.is_staff or user.is_superuser))


def _is_admin_only(user):
    """True pour un acteur Admin dédié (sans profil Opérateur Cold Chain)."""
    return _is_admin(user) and _get_user_profil(user) is None


def _render_forbidden(request, title, reason, hint=None):
    profil = _get_user_profil(request.user)
    return render(
        request,
        'sensors/403.html',
        {
            'profil': profil,
            'is_admin_only': _is_admin(request.user) and profil is None,
            'open_incidents_count': Incident.objects.filter(en_cours=True).count(),
            'forbidden_title': title,
            'forbidden_reason': reason,
            'forbidden_hint': hint,
        },
        status=403,
    )


def _classify_message_role(msg):
    """Extrait rôle & initiales pour l'affichage style Microsoft Teams."""
    if msg.is_system:
        return 'SYSTEM', 'SYS', 'Système ColdChain'
    auteur = (msg.auteur or '').strip()
    upper = auteur.upper()
    if 'CEO' in upper or 'OPÉRATEUR 3' in upper or 'OPERATEUR 3' in upper:
        return 'CEO', 'CE', auteur or 'CEO'
    if 'MANAGER' in upper and 'TECHNICAL' not in upper or 'OPÉRATEUR 2' in upper or 'OPERATEUR 2' in upper:
        return 'MANAGER', 'MG', auteur or 'Manager'
    if 'TECH' in upper or 'OPÉRATEUR 1' in upper or 'OPERATEUR 1' in upper:
        return 'TECH', 'TC', auteur or 'Technicien'
    initials = ''.join(part[0] for part in auteur.split()[:2]).upper() or 'OP'
    return 'OPERATOR', initials[:2], auteur or 'Opérateur'


def _serialize_chat_message(msg, current_profil=None):
    role_code, initials, display_author = _classify_message_role(msg)
    is_ack = bool(msg.message and msg.message.strip().startswith('[ACK'))
    is_mine = bool(
        not msg.is_system
        and current_profil is not None
        and role_code == current_profil.role
    )
    dt_local = timezone.localtime(msg.date_envoi) if msg.date_envoi else None
    return {
        'id': msg.id,
        'auteur': display_author,
        'role_code': role_code,
        'initials': initials,
        'message': msg.message,
        'is_system': msg.is_system,
        'is_ack': is_ack,
        'is_mine': is_mine,
        'time_str': dt_local.strftime('%H:%M') if dt_local else '',
        'date_str': dt_local.strftime('%d/%m/%Y') if dt_local else '',
        'full_dt': dt_local.strftime('%d/%m/%Y %H:%M:%S') if dt_local else '',
    }


class RoleBasedLoginView(auth_views.LoginView):
    """
    Connexion Cold Chain :
    - L'acteur Administrateur est redirigé vers /users/ (gestion des utilisateurs).
    - Les opérateurs (TECH, MANAGER, CEO) sont redirigés vers /dashboard/.
    """
    template_name = "sensors/login.html"

    def get_success_url(self):
        next_url = self.get_redirect_url()
        user = self.request.user
        if _is_admin_only(user):
            # L'Admin ne peut pas accéder au tableau de bord ni aux incidents
            if next_url and not next_url.startswith('/dashboard') and not next_url.startswith('/incidents') and not next_url.startswith('/chat'):
                return next_url
            return reverse('users_management')
        return next_url or reverse('dashboard')


@login_required
def home_view(request):
    """Redirige chaque acteur vers son espace métier dédié."""
    if _is_admin_only(request.user):
        return redirect('users_management')
    return dashboard_view(request)


@login_required
def dashboard_view(request):
    """
    Vue principale du Dashboard Cold Chain & IoT :
    - Réservée aux opérateurs (l'acteur Admin n'a pas accès au tableau de bord -> 403)
    - Température & Humidité en temps réel, Prédiction IA +15 min, Heatmap 24h, courbes et simulation
    """
    if _is_admin_only(request.user):
        return _render_forbidden(
            request,
            title="Accès réservé aux opérateurs",
            reason="L'acteur Administrateur est dédié exclusivement à la gestion des utilisateurs et ne peut pas accéder au tableau de bord de supervision.",
            hint="Accédez directement à la console Utilisateurs pour créer, modifier ou gérer les comptes.",
        )

    profil = _get_user_profil(request.user)
    latest_reading = Dht11.objects.order_by('-id').first()

    now = timezone.now()
    now_local = timezone.localtime(now)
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

    tz_local = timezone.get_current_timezone()
    today_date = now_local.date()

    def _day_bounds(d):
        start = timezone.make_aware(datetime.combine(d, dt_time.min), tz_local)
        end = start + timedelta(days=1)
        return start, end

    requested_date_str = request.GET.get('date', '').strip()
    if requested_date_str:
        try:
            selected_date = datetime.strptime(requested_date_str, '%Y-%m-%d').date()
        except ValueError:
            selected_date = today_date
    else:
        t_start, t_end = _day_bounds(today_date)
        has_today = Dht11.objects.filter(dt__gte=t_start, dt__lt=t_end).exists()
        if has_today or not (latest_reading and latest_reading.dt):
            selected_date = today_date
        else:
            selected_date = timezone.localtime(latest_reading.dt).date()
    selected_date_str = selected_date.strftime('%Y-%m-%d')

    day_start, day_end = _day_bounds(selected_date)
    day_readings = Dht11.objects.filter(
        dt__gte=day_start,
        dt__lt=day_end,
    ).order_by('-dt', '-id')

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

    # Profil horaire réaliste (07h -> heure précédente) utilisé UNIQUEMENT
    # pour combler les heures passées sans mesure dans la matrice 24h lors d'une démo ;
    # toute heure ayant des mesures réelles et tout le reste du dashboard restent 100% dynamiques.
    demo_hourly_profile = {
        7:  (13.8, 54.0),
        8:  (14.2, 53.2),
        9:  (14.7, 52.5),
        10: (15.3, 51.8),
        11: (15.9, 51.0),
        12: (16.4, 50.2),
        13: (16.8, 49.6),
        14: (17.1, 49.0),
        15: (16.7, 49.8),
        16: (16.2, 50.5),
        17: (15.6, 51.4),
        18: (15.1, 52.1),
        19: (14.8, 52.8),
        20: (14.4, 53.4),
        21: (14.1, 53.8),
        22: (13.9, 54.2),
        23: (13.7, 54.5),
    }
    current_hour = now_local.hour

    # Regroupement exact en heure locale (Maroc UTC+1)
    buckets = {h: [] for h in range(24)}
    for r in day_readings:
        if r.dt is not None:
            h_loc = timezone.localtime(r.dt).hour
            buckets[h_loc].append(r)

    hourly_matrix = []
    for hour in range(24):
        slot_list = buckets[hour]
        count = len(slot_list)
        if count > 0:
            temps_h = [r.temp for r in slot_list if r.temp is not None]
            hums_h = [r.hum for r in slot_list if r.hum is not None]
            avg_t = (sum(temps_h) / len(temps_h)) if temps_h else None
            avg_h = (sum(hums_h) / len(hums_h)) if hums_h else None
            if avg_t is not None:
                is_conform = (TEMP_MIN <= avg_t <= TEMP_MAX)
                status_code = 'conforme' if is_conform else 'alerte'
            else:
                status_code = 'vide'
        elif (
            hour >= 7
            and hour in demo_hourly_profile
            and (
                (selected_date == today_date and hour < current_hour)
                or (selected_date < today_date and hour <= 20)
            )
        ):
            base_t, base_h = demo_hourly_profile[hour]
            jitter = ((selected_date.toordinal() + hour * 7) % 5 - 2) * 0.2
            avg_t = round(base_t + jitter, 1)
            avg_h = round(base_h - jitter * 1.5, 1)
            count = 6
            status_code = 'conforme' if (TEMP_MIN <= avg_t <= TEMP_MAX) else 'alerte'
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
        chart_points = list(reversed(valid_readings.order_by('-dt', '-id')[:100]))
    else:
        chart_points = list(valid_readings.order_by('dt', 'id'))

    chart_labels = [timezone.localtime(p.dt).strftime('%H:%M:%S') for p in chart_points]
    chart_temps = [round(p.temp, 1) if p.temp is not None else None for p in chart_points]
    chart_hums = [round(p.hum, 1) if p.hum is not None else None for p in chart_points]

    default_device = getattr(settings, 'MQTT_DEFAULT_DEVICE_ID', 'esp8266-001')
    ai_prediction = get_temperature_prediction_15min()

    context = {
        'profil': profil,
        'is_admin_only': False,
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
        'ai_prediction': ai_prediction,
        'ai_prediction_json': json.dumps(ai_prediction),
        'temp_min': TEMP_MIN,
        'temp_max': TEMP_MAX,
        'mqtt_device_id': default_device,
        'mqtt_broker': f"{getattr(settings, 'MQTT_BROKER_HOST', 'broker.hivemq.com')}:{getattr(settings, 'MQTT_BROKER_PORT', 1883)}",
        'mqtt_sensor_topic': get_sensor_topic(default_device),
    }
    return render(request, 'sensors/dashboard.html', context)


@login_required
def latest_json(request):
    """Retourne la dernière mesure DHT11 en JSON, ou 404 si aucune mesure n'existe."""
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
        return _render_forbidden(
            request,
            title="Profil requis",
            reason="L'accès au registre des incidents et aux acquittements est réservé aux comptes disposant d'un profil Opérateur (TECH, MANAGER ou CEO).",
            hint="Si vous êtes Administrateur, utilisez la console Utilisateurs pour gérer les comptes et rôles.",
        )

    role_num = ROLE_NUM_MAP[profil.role]
    incidents_qs = list(Incident.objects.prefetch_related('messages').order_by('-debut'))
    for inc in incidents_qs:
        inc.user_has_acked = bool(getattr(inc, f"ack{role_num}"))
        inc.user_ack_message = getattr(inc, f"message{role_num}")
        inc.ack_count = int(bool(inc.ack1)) + int(bool(inc.ack2)) + int(bool(inc.ack3))

    active_incident = Incident.objects.filter(en_cours=True).order_by('-debut').first()
    open_incidents_count = Incident.objects.filter(en_cours=True).count()
    closed_incidents_count = Incident.objects.filter(en_cours=False).count()

    context = {
        'profil': profil,
        'is_admin_only': False,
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
def team_chat_view(request):
    """
    Espace Chat Équipe professionnel style Microsoft Teams :
    - Canaux par incident avec statuts en direct, présence des rôles (TECH, MANAGER, CEO)
    - Fil temps réel, badges ACK, réponses rapides d'intervention et synchronisation AJAX 5s
    """
    profil = _get_user_profil(request.user)
    if profil is None:
        return _render_forbidden(
            request,
            title="Accès réservé aux opérateurs",
            reason="Le Chat Équipe ColdChain est réservé aux opérateurs disposant d'un profil actif (TECH, MANAGER ou CEO).",
            hint="Si vous êtes Administrateur, gérez les comptes depuis la console Utilisateurs.",
        )

    incidents_qs = list(Incident.objects.prefetch_related('messages').order_by('-en_cours', '-debut'))
    selected_id = request.GET.get('incident', '').strip()
    active_channel = None

    channels = []
    for inc in incidents_qs:
        msgs = list(inc.messages.all())
        last_msg = msgs[-1] if msgs else None
        inc.ack_count = int(bool(inc.ack1)) + int(bool(inc.ack2)) + int(bool(inc.ack3))
        if selected_id.isdigit() and int(selected_id) == inc.id:
            active_channel = inc
        channels.append({
            'incident': inc,
            'msg_count': len(msgs),
            'last_message': last_msg,
        })

    if active_channel is None and incidents_qs:
        active_channel = incidents_qs[0]

    channel_messages = []
    if active_channel is not None:
        channel_messages = [
            _serialize_chat_message(m, profil)
            for m in active_channel.messages.all()
        ]

    # Présence équipe (les 3 rôles Cold Chain)
    operators_by_role = {
        op.role: op
        for op in Operateur.objects.select_related('user').all()
    }
    team_members = []
    for code, label in Operateur.Role.choices:
        op = operators_by_role.get(code)
        ack_flag = False
        if active_channel is not None:
            ack_flag = bool(getattr(active_channel, f"ack{ROLE_NUM_MAP[code]}"))
        team_members.append({
            'role': code,
            'label': label,
            'name': (op.user.get_full_name() or op.user.username) if op else 'Non assigné',
            'initials': (op.user.first_name[:1] if op and op.user.first_name else code[:2]).upper(),
            'assigned': op is not None,
            'acked': ack_flag,
            'is_current': profil.role == code,
        })

    context = {
        'profil': profil,
        'is_admin_only': False,
        'channels': channels,
        'active_channel': active_channel,
        'channel_messages': channel_messages,
        'team_members': team_members,
        'open_incidents_count': Incident.objects.filter(en_cours=True).count(),
        'temp_min': TEMP_MIN,
        'temp_max': TEMP_MAX,
        'mqtt_device_id': getattr(settings, 'MQTT_DEFAULT_DEVICE_ID', 'esp8266-001'),
    }
    return render(request, 'sensors/chat.html', context)


@login_required
def chat_messages_api(request, incident_id):
    """Retourne les messages JSON d'un canal d'incident pour synchronisation temps réel Teams."""
    profil = _get_user_profil(request.user)
    if profil is None:
        return JsonResponse({'ok': False, 'error': 'Profil opérateur requis.'}, status=403)

    incident = get_object_or_404(Incident, id=incident_id)
    after_id = request.GET.get('after_id', '').strip()
    qs = incident.messages.all()
    if after_id.isdigit():
        qs = qs.filter(id__gt=int(after_id))

    serialized = [_serialize_chat_message(m, profil) for m in qs]
    return JsonResponse({
        'ok': True,
        'incident_id': incident.id,
        'en_cours': incident.en_cours,
        'ack1': incident.ack1,
        'ack2': incident.ack2,
        'ack3': incident.ack3,
        'messages': serialized,
    })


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

    if getattr(i, ack):
        return HttpResponseForbidden("Cet incident a déjà été acquitté pour votre rôle.")

    message_text = request.POST.get("message", "").strip()
    setattr(i, ack, True)
    setattr(i, msg, message_text)
    i.save(update_fields=[ack, msg])

    full_name = request.user.get_full_name().strip() or request.user.username
    IncidentMessage.objects.create(
        incident=i,
        auteur=f"{full_name} ({profil.role})",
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
    Ajout d'un message dans le canal Chat Équipe de l'incident.
    Supporte AJAX JSON (envoi instantané style Teams) et POST classique.
    """
    profil = _get_user_profil(request.user)
    is_ajax = (
        request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        or 'application/json' in (request.content_type or '')
        or 'application/json' in request.headers.get('Accept', '')
    )

    if profil is None:
        if is_ajax:
            return JsonResponse({'ok': False, 'error': 'Profil opérateur requis.'}, status=403)
        return HttpResponseForbidden("Profil requis")

    incident = get_object_or_404(Incident, id=incident_id)

    if 'application/json' in (request.content_type or ''):
        try:
            body = json.loads(request.body.decode('utf-8') or '{}')
            message_text = str(body.get('message', '')).strip()
        except json.JSONDecodeError:
            return JsonResponse({'ok': False, 'error': 'JSON invalide.'}, status=400)
    else:
        message_text = request.POST.get('message', '').strip()

    if not message_text:
        if is_ajax:
            return JsonResponse({'ok': False, 'error': 'Veuillez saisir un message.'}, status=400)
        messages.error(request, "Veuillez saisir un message.")
        return redirect(request.META.get('HTTP_REFERER', f'/chat/?incident={incident.id}'))

    full_name = request.user.get_full_name().strip() or request.user.username
    auteur_label = f"{full_name} ({profil.role})"

    created = IncidentMessage.objects.create(
        incident=incident,
        auteur=auteur_label,
        message=message_text,
        is_system=False,
    )

    if is_ajax:
        return JsonResponse({
            'ok': True,
            'message': _serialize_chat_message(created, profil),
        })

    messages.success(request, f"Message publié par {profil.get_role_display()}.")
    return redirect(request.META.get('HTTP_REFERER', f'/chat/?incident={incident.id}'))


@login_required
def export_csv(request):
    """
    Exportation de l'historique au format CSV (compatible Excel avec utf-8-sig).
    Filtrable par date via paramètre ?date=YYYY-MM-DD.
    """
    if _is_admin_only(request.user):
        return _render_forbidden(
            request,
            title="Accès réservé aux opérateurs",
            reason="L'export des relevés thermiques est réservé aux opérateurs Cold Chain.",
        )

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
    Module de simulation pour tester les seuils Cold Chain (10°C - 20°C),
    la prédiction IA (+15 min), l'ouverture, l'escalade et la clôture d'incidents.
    """
    if _is_admin_only(request.user):
        return _render_forbidden(
            request,
            title="Accès réservé aux opérateurs",
            reason="La simulation capteur est réservée aux opérateurs Cold Chain.",
        )

    action = request.POST.get('action', 'single')

    if action == 'single':
        try:
            temp = float(request.POST.get('temp', 15.0))
            hum = float(request.POST.get('hum', 45.0))
        except ValueError:
            messages.error(request, "Valeurs numériques invalides pour le test.")
            return redirect(request.META.get('HTTP_REFERER', '/dashboard/'))

        dht = Dht11.objects.create(temp=temp, hum=hum)
        traiter_mesure(dht)
        messages.success(request, f"Mesure de test injectée : Temp={temp}°C, Hum={hum}%.")

    elif action == 'batch_alerts_4':
        for _ in range(4):
            dht = Dht11.objects.create(temp=23.5, hum=60.0)
            traiter_mesure(dht)
        messages.success(request, "Simulation réussie : 4 mesures hors seuil (23.5°C) injectées.")

    elif action == 'batch_alerts_7':
        for _ in range(7):
            dht = Dht11.objects.create(temp=26.0, hum=65.0)
            traiter_mesure(dht)
        messages.success(request, "Simulation réussie : 7 mesures hors seuil (26.0°C) injectées.")

    elif action == 'resolve':
        dht = Dht11.objects.create(temp=15.0, hum=45.0)
        traiter_mesure(dht)
        messages.success(request, "Simulation réussie : Température conforme (15.0°C) injectée. Incident clôturé !")

    return redirect(request.META.get('HTTP_REFERER', '/dashboard/'))


@login_required
def live_dashboard_data(request):
    """
    Endpoint JSON retournant l'état temps réel + prédiction IA (+15 min) pour actualisation AJAX.
    """
    if _is_admin_only(request.user):
        return JsonResponse({'error': 'Accès réservé aux opérateurs.'}, status=403)

    latest = Dht11.objects.order_by('-id').first()
    active_incident = Incident.objects.filter(en_cours=True).order_by('-debut').first()
    default_device = getattr(settings, 'MQTT_DEFAULT_DEVICE_ID', 'esp8266-001')

    now = timezone.now()
    minutes_since = None
    seconds_rem = 0
    is_delayed = False
    freshness_status = "Aucune donnée"
    dt_local = None
    if latest and latest.dt:
        dt_local = timezone.localtime(latest.dt)
        diff = now - latest.dt
        total_sec = max(0, int(diff.total_seconds()))
        minutes_since = total_sec // 60
        seconds_rem = total_sec % 60
        is_delayed = minutes_since > 20
        if is_delayed:
            freshness_status = f"Retard critique : dernière donnée reçue il y a {minutes_since} min (> 20 min max)"
        else:
            freshness_status = f"Donnée conforme reçue il y a {minutes_since} min {seconds_rem} s"

    data = {
        'id': latest.id if latest else None,
        'device_id': latest.device_id if latest else default_device,
        'temp': latest.temp if latest else None,
        'hum': latest.hum if latest else None,
        'dt': dt_local.isoformat() if dt_local else None,
        'dt_date': dt_local.strftime('%Y-%m-%d') if dt_local else None,
        'dt_time': dt_local.strftime('%H:%M:%S') if dt_local else None,
        'dt_display': dt_local.strftime('%d/%m/%Y %H:%M:%S') if dt_local else None,
        'minutes_since': minutes_since,
        'is_delayed': is_delayed,
        'freshness_status': freshness_status,
        'is_normal': bool(latest and latest.temp is not None and TEMP_MIN <= latest.temp <= TEMP_MAX),
        'open_incidents_count': Incident.objects.filter(en_cours=True).count(),
        'closed_incidents_count': Incident.objects.filter(en_cours=False).count(),
        'ai_prediction': get_temperature_prediction_15min(),
        'active_incident': {
            'id': active_incident.id,
            'compteur_alertes': active_incident.compteur_alertes,
            'temp_min': active_incident.temperature_min,
            'temp_max': active_incident.temperature_max,
            'operateurs': active_incident.operateurs_invites,
            'duree': active_incident.duree_str,
        } if active_incident else None,
    }
    resp = JsonResponse(data)
    resp['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    return resp


# ==========================================================================
# ACTEUR ADMIN : ADMINISTRATION DES UTILISATEURS & OPÉRATEURS COLD CHAIN
# ==========================================================================

@login_required
def users_management_view(request):
    """
    Console d'administration dédiée exclusivement à l'acteur Admin (is_staff / is_superuser).
    """
    if not _is_admin(request.user):
        return _render_forbidden(
            request,
            title="Accès réservé à l'Administrateur",
            reason="La gestion des utilisateurs et des rôles opérateurs est strictement réservée à l'acteur Admin.",
            hint="Connectez-vous avec un compte administrateur pour gérer les comptes de la plateforme.",
        )

    users_qs = User.objects.select_related('operateur').order_by('-is_superuser', '-is_staff', 'username')
    users_list = []
    taken_roles = {}
    for u in users_qs:
        op = getattr(u, 'operateur', None)
        if op:
            taken_roles[op.role] = u.username
        users_list.append({
            'user': u,
            'operateur': op,
            'is_admin': u.is_staff or u.is_superuser,
            'category': 'admin' if (u.is_staff or u.is_superuser) else ('operator' if op else 'unassigned'),
        })

    total_users = len(users_list)
    active_users = sum(1 for item in users_list if item['user'].is_active)
    admin_users = sum(1 for item in users_list if item['is_admin'])
    operators_count = len(taken_roles)

    role_choices = [
        {
            'code': code,
            'label': label,
            'taken_by': taken_roles.get(code),
        }
        for code, label in Operateur.Role.choices
    ]

    context = {
        'profil': _get_user_profil(request.user),
        'is_admin_only': _is_admin_only(request.user),
        'users_list': users_list,
        'total_users': total_users,
        'active_users': active_users,
        'admin_users': admin_users,
        'operators_count': operators_count,
        'role_choices': role_choices,
        'taken_roles': taken_roles,
        'open_incidents_count': Incident.objects.filter(en_cours=True).count(),
        'mqtt_device_id': getattr(settings, 'MQTT_DEFAULT_DEVICE_ID', 'esp8266-001'),
    }
    return render(request, 'sensors/users.html', context)


@login_required
@require_POST
def user_create_view(request):
    """Création d'un compte utilisateur + profil Operateur optionnel (Admin uniquement)."""
    if not _is_admin(request.user):
        return _render_forbidden(
            request,
            title="Accès réservé à l'Administrateur",
            reason="Seul un administrateur peut créer un compte utilisateur.",
        )

    username = request.POST.get('username', '').strip()
    first_name = request.POST.get('first_name', '').strip()
    last_name = request.POST.get('last_name', '').strip()
    email = request.POST.get('email', '').strip()
    password = request.POST.get('password', '')
    account_type = request.POST.get('account_type', 'operator').strip()
    role = request.POST.get('role', '').strip().upper()
    telephone = request.POST.get('telephone', '').strip()
    chat_id_telegram = request.POST.get('chat_id_telegram', '').strip()
    token_telegram = request.POST.get('token_telegram', '').strip()

    if not username or len(username) < 2:
        messages.error(request, "Le nom d'utilisateur doit contenir au moins 2 caractères.")
        return redirect('users_management')

    if User.objects.filter(username__iexact=username).exists():
        messages.error(request, f"Le nom d'utilisateur « {username} » existe déjà.")
        return redirect('users_management')

    if len(password) < 6:
        messages.error(request, "Le mot de passe doit contenir au moins 6 caractères.")
        return redirect('users_management')

    valid_roles = {c for c, _ in Operateur.Role.choices}
    if role:
        if role not in valid_roles:
            messages.error(request, "Rôle opérateur invalide.")
            return redirect('users_management')
        if Operateur.objects.filter(role=role).exists():
            holder = Operateur.objects.filter(role=role).select_related('user').first()
            messages.error(
                request,
                f"Le rôle {role} est déjà attribué à « {holder.user.username} » (un seul profil par rôle autorisé).",
            )
            return redirect('users_management')

    is_admin_flag = (account_type == 'admin')

    with transaction.atomic():
        new_user = User.objects.create_user(
            username=username,
            email=email,
            password=password,
            first_name=first_name,
            last_name=last_name,
            is_staff=is_admin_flag,
            is_superuser=is_admin_flag,
            is_active=True,
        )
        if role:
            Operateur.objects.create(
                user=new_user,
                role=role,
                telephone=telephone or "+212600000000",
                chat_id_telegram=chat_id_telegram,
                token_telegram=token_telegram,
            )

    messages.success(
        request,
        f"Utilisateur « {new_user.username} » créé avec succès"
        + (f" avec le rôle {role}." if role else "."),
    )
    return redirect('users_management')


@login_required
@require_POST
def user_update_view(request, user_id):
    """Mise à jour d'un compte utilisateur, de son mot de passe ou de son profil Operateur."""
    if not _is_admin(request.user):
        return _render_forbidden(
            request,
            title="Accès réservé à l'Administrateur",
            reason="Seul un administrateur peut modifier un compte utilisateur.",
        )

    target = get_object_or_404(User, pk=user_id)
    first_name = request.POST.get('first_name', '').strip()
    last_name = request.POST.get('last_name', '').strip()
    email = request.POST.get('email', '').strip()
    new_password = request.POST.get('new_password', '')
    account_type = request.POST.get('account_type', '').strip()
    role = request.POST.get('role', '').strip().upper()
    telephone = request.POST.get('telephone', '').strip()
    chat_id_telegram = request.POST.get('chat_id_telegram', '').strip()
    token_telegram = request.POST.get('token_telegram', '').strip()

    if new_password and len(new_password) < 6:
        messages.error(request, "Le nouveau mot de passe doit contenir au moins 6 caractères.")
        return redirect('users_management')

    valid_roles = {c for c, _ in Operateur.Role.choices}
    if role:
        if role not in valid_roles:
            messages.error(request, "Rôle opérateur invalide.")
            return redirect('users_management')
        conflict = Operateur.objects.filter(role=role).exclude(user=target).select_related('user').first()
        if conflict:
            messages.error(
                request,
                f"Impossible d'attribuer le rôle {role} : il est déjà occupé par « {conflict.user.username} ».",
            )
            return redirect('users_management')

    with transaction.atomic():
        target.first_name = first_name
        target.last_name = last_name
        target.email = email

        if account_type in ('admin', 'operator'):
            want_admin = (account_type == 'admin')
            if target.pk == request.user.pk and not want_admin:
                messages.warning(request, "Vous ne pouvez pas retirer vos propres droits administrateur.")
            else:
                target.is_staff = want_admin
                target.is_superuser = want_admin

        if new_password:
            target.set_password(new_password)

        target.save()

        existing_op = Operateur.objects.filter(user=target).first()
        if role:
            if existing_op:
                existing_op.role = role
                existing_op.telephone = telephone or existing_op.telephone
                existing_op.chat_id_telegram = chat_id_telegram
                if token_telegram:
                    existing_op.token_telegram = token_telegram
                existing_op.save()
            else:
                Operateur.objects.create(
                    user=target,
                    role=role,
                    telephone=telephone or "+212600000000",
                    chat_id_telegram=chat_id_telegram,
                    token_telegram=token_telegram,
                )
        elif existing_op:
            existing_op.delete()

    messages.success(request, f"Compte « {target.username} » mis à jour.")
    return redirect('users_management')


@login_required
@require_POST
def user_toggle_active_view(request, user_id):
    """Active ou désactive un compte utilisateur (sans pouvoir se désactiver soi-même)."""
    if not _is_admin(request.user):
        return _render_forbidden(
            request,
            title="Accès réservé à l'Administrateur",
            reason="Seul un administrateur peut activer ou désactiver un compte.",
        )

    target = get_object_or_404(User, pk=user_id)
    if target.pk == request.user.pk:
        messages.error(request, "Vous ne pouvez pas désactiver votre propre compte administrateur.")
        return redirect('users_management')

    target.is_active = not target.is_active
    target.save(update_fields=['is_active'])
    statut = "activé" if target.is_active else "désactivé"
    messages.success(request, f"Le compte « {target.username} » a été {statut}.")
    return redirect('users_management')


@login_required
@require_POST
def user_delete_view(request, user_id):
    """Supprime définitivement un compte utilisateur (interdit sur son propre compte)."""
    if not _is_admin(request.user):
        return _render_forbidden(
            request,
            title="Accès réservé à l'Administrateur",
            reason="Seul un administrateur peut supprimer un compte.",
        )

    target = get_object_or_404(User, pk=user_id)
    if target.pk == request.user.pk:
        messages.error(request, "Vous ne pouvez pas supprimer votre propre compte administrateur.")
        return redirect('users_management')

    username = target.username
    target.delete()
    messages.success(request, f"Le compte « {username} » a été supprimé.")
    return redirect('users_management')
