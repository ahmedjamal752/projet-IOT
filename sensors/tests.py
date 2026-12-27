import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Dht11, Incident, Operateur


class ColdChainValidationTests(TestCase):
    def setUp(self):
        self.user_no_profile = User.objects.create_user(
            username='noprofile', password='pwd', first_name='SansProfil'
        )
        self.tech_user = User.objects.create_user(
            username='tech', password='tech1234', first_name='Ahmed', last_name='Tech'
        )
        self.manager_user = User.objects.create_user(
            username='manager', password='manager1234', first_name='Karim', last_name='Manager'
        )
        self.ceo_user = User.objects.create_user(
            username='ceo', password='ceo1234', first_name='Salma', last_name='CEO'
        )

        self.tech_op = Operateur.objects.create(
            user=self.tech_user, role='TECH', telephone='+212600000001',
            token_telegram='fictif_1', chat_id_telegram='1001'
        )
        self.manager_op = Operateur.objects.create(
            user=self.manager_user, role='MANAGER', telephone='+212600000002',
            token_telegram='fictif_2', chat_id_telegram='1002'
        )
        self.ceo_op = Operateur.objects.create(
            user=self.ceo_user, role='CEO', telephone='+212600000003',
            token_telegram='fictif_3', chat_id_telegram='1003'
        )

    def _post_temp(self, temp, hum=50.0):
        payload = {'temp': temp, 'hum': hum}
        return self.client.post(
            '/api/post',
            data=json.dumps(payload),
            content_type='application/json',
        )

    def test_02_incident_model_and_cloturer(self):
        i = Incident.objects.create(debut=timezone.now(), temperature_min=9, temperature_max=9)
        self.assertTrue(i.en_cours)
        self.assertFalse(i.ack1)
        self.assertIsNone(i.fin)
        i.cloturer(timezone.now())
        self.assertFalse(i.en_cours)
        self.assertIsNotNone(i.duree)
        self.assertGreaterEqual(i.duree.total_seconds(), 0)

    def test_03_unique_role_operateur(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Operateur.objects.create(
                    user=self.user_no_profile,
                    role='TECH',
                    telephone='+212600000099',
                )

    def test_04_authentication_and_api_permissions(self):
        # Anonyme redirigé vers /login/
        res = self.client.get('/')
        self.assertEqual(res.status_code, 302)
        self.assertIn('/login/', res.url)

        # /latest/ protégé
        res_latest = self.client.get('/latest/')
        self.assertEqual(res_latest.status_code, 302)

        # Mission 3 : /api et /api/get refusent anonyme, /api/post reste ouvert au capteur
        self.assertIn(self.client.get('/api').status_code, (401, 403))
        self.assertIn(self.client.get('/api/get').status_code, (401, 403))

        with patch('sensors.services.trigger_all_alerts_async'), patch('sensors.services.send_resolution_notification_async'):
            post_res = self._post_temp(15.0)
            self.assertEqual(post_res.status_code, 201)

        # Mauvais mot de passe refusé
        bad_login = self.client.post('/login/', {'username': 'tech', 'password': 'wrong'})
        self.assertEqual(bad_login.status_code, 200)
        self.assertFalse(bad_login.wsgi_request.user.is_authenticated)

        # Bon login
        self.assertTrue(self.client.login(username='tech', password='tech1234'))
        dash_res = self.client.get('/dashboard/')
        self.assertEqual(dash_res.status_code, 200)
        dash_html = dash_res.content.decode('utf-8')
        self.assertIn('Ahmed', dash_html)
        self.assertIn('Technical Fridge Manager', dash_html)

        # /api et /latest/ fonctionnent connecté
        self.assertEqual(self.client.get('/api').status_code, 200)
        self.assertEqual(self.client.get('/latest/').status_code, 200)

        # Déconnexion re-protège /
        self.client.post('/logout/')
        self.assertEqual(self.client.get('/').status_code, 302)

    def test_06_incidents_forbidden_without_operateur_profile(self):
        self.client.login(username='noprofile', password='pwd')
        res = self.client.get('/incidents/')
        self.assertEqual(res.status_code, 403)

    @patch('sensors.services.trigger_all_alerts_async')
    @patch('sensors.services.send_resolution_notification_async')
    def test_09_part_c_full_temperature_sequence(self, _mock_res, _mock_alert):
        self.assertEqual(Incident.objects.count(), 0)

        # 15 °C -> Aucun nouvel incident (plage normale 10..20 °C)
        self.assertEqual(self._post_temp(15).status_code, 201)
        self.assertEqual(Incident.objects.count(), 0)

        # 22 °C -> Ouverture : min=max=22
        self.assertEqual(self._post_temp(22).status_code, 201)
        self.assertEqual(Incident.objects.count(), 1)
        inc = Incident.objects.first()
        self.assertTrue(inc.en_cours)
        self.assertEqual(inc.temperature_min, 22.0)
        self.assertEqual(inc.temperature_max, 22.0)

        # 25 °C -> Même incident, max=25
        self.assertEqual(self._post_temp(25).status_code, 201)
        self.assertEqual(Incident.objects.count(), 1)
        inc.refresh_from_db()
        self.assertEqual(inc.temperature_min, 22.0)
        self.assertEqual(inc.temperature_max, 25.0)

        # 8 °C -> Même incident, min=8
        self.assertEqual(self._post_temp(8).status_code, 201)
        self.assertEqual(Incident.objects.count(), 1)
        inc.refresh_from_db()
        self.assertEqual(inc.temperature_min, 8.0)
        self.assertEqual(inc.temperature_max, 25.0)

        # 16 °C -> Clôture, durée = fin - début, extrêmes inchangés
        self.assertEqual(self._post_temp(16).status_code, 201)
        self.assertEqual(Incident.objects.count(), 1)
        inc.refresh_from_db()
        self.assertFalse(inc.en_cours)
        self.assertIsNotNone(inc.fin)
        self.assertEqual(inc.duree, inc.fin - inc.debut)
        self.assertEqual(inc.temperature_min, 8.0)
        self.assertEqual(inc.temperature_max, 25.0)

        # 10 puis 20 °C (bornes inclusives) -> Aucun nouvel incident
        self.assertEqual(self._post_temp(10).status_code, 201)
        self.assertEqual(self._post_temp(20).status_code, 201)
        self.assertEqual(Incident.objects.count(), 1)

        # 22 °C -> Nouvel incident ouvert
        self.assertEqual(self._post_temp(22).status_code, 201)
        self.assertEqual(Incident.objects.count(), 2)
        inc2 = Incident.objects.filter(en_cours=True).first()
        self.assertIsNotNone(inc2)
        self.assertEqual(inc2.temperature_min, 22.0)
        self.assertEqual(inc2.temperature_max, 22.0)

        # null -> Aucun changement d'état
        self.assertEqual(self._post_temp(None).status_code, 201)
        self.assertEqual(Incident.objects.count(), 2)
        inc2.refresh_from_db()
        self.assertTrue(inc2.en_cours)
        self.assertEqual(inc2.temperature_min, 22.0)
        self.assertEqual(inc2.temperature_max, 22.0)

    @patch('sensors.services.trigger_all_alerts_async')
    def test_07_08_independent_ack_and_no_double_ack(self, _mock_alert):
        self._post_temp(23.5)
        inc = Incident.objects.first()
        ack_url = reverse('ack', args=[inc.pk])

        # GET refusé par @require_POST
        self.client.login(username='tech', password='tech1234')
        self.assertEqual(self.client.get(ack_url).status_code, 405)

        # TECH acquitte ACK1
        res1 = self.client.post(ack_url, {'message': 'Intervention prévue'})
        self.assertEqual(res1.status_code, 302)
        inc.refresh_from_db()
        self.assertTrue(inc.ack1)
        self.assertFalse(inc.ack2)
        self.assertFalse(inc.ack3)
        self.assertEqual(inc.message1, 'Intervention prévue')
        self.assertIsNone(inc.fin)  # ACK indépendant de la clôture

        # Mission 2 : POST répété par TECH refusé (403) et message initial intact
        res1_dup = self.client.post(ack_url, {'message': 'Tentative modification'})
        self.assertEqual(res1_dup.status_code, 403)
        inc.refresh_from_db()
        self.assertEqual(inc.message1, 'Intervention prévue')

        # Formulaire ACK masqué dans HTML pour TECH
        html_tech = self.client.get('/incidents/').content.decode('utf-8')
        self.assertNotIn(f'action="{ack_url}"', html_tech)
        self.assertIn('Acquitté (ACK1)', html_tech)

        # MANAGER acquitte ACK2 indépendamment
        self.client.login(username='manager', password='manager1234')
        res2 = self.client.post(ack_url, {'message': 'Suivi en cours'})
        self.assertEqual(res2.status_code, 302)
        inc.refresh_from_db()
        self.assertTrue(inc.ack1 and inc.ack2)
        self.assertFalse(inc.ack3)
        self.assertEqual(inc.message1, 'Intervention prévue')
        self.assertEqual(inc.message2, 'Suivi en cours')

        # CEO acquitte ACK3 indépendamment
        self.client.login(username='ceo', password='ceo1234')
        res3 = self.client.post(ack_url, {'message': 'Validé direction'})
        self.assertEqual(res3.status_code, 302)
        inc.refresh_from_db()
        self.assertTrue(inc.ack1 and inc.ack2 and inc.ack3)
        self.assertEqual(inc.message3, 'Validé direction')
        self.assertIsNone(inc.fin)

    def test_10_admin_actor_user_management_and_rbac(self):
        admin_user = User.objects.create_superuser(
            username='admin_test',
            email='admin@coldchain.local',
            password='admin1234',
            first_name='Administrateur',
        )

        # 1. Anonyme redirigé vers /login/ sur /users/
        res_anon = self.client.get(reverse('users_management'))
        self.assertEqual(res_anon.status_code, 302)
        self.assertIn('/login/', res_anon.url)

        # 2. Un opérateur non-admin (tech) reçoit 403 sur /users/ et /users/create/
        self.client.login(username='tech', password='tech1234')
        self.assertEqual(self.client.get(reverse('users_management')).status_code, 403)
        self.assertEqual(
            self.client.post(reverse('user_create'), {'username': 'hacker', 'password': 'password123'}).status_code,
            403,
        )

        # 3. Admin connecté : redirigé vers /users/ au login ; 200 sur /users/, mais 403 sur /dashboard/, /incidents/ et /chat/
        res_login = self.client.post('/login/', {'username': 'admin_test', 'password': 'admin1234'})
        self.assertEqual(res_login.status_code, 302)
        self.assertEqual(res_login.url, reverse('users_management'))

        res_users = self.client.get(reverse('users_management'))
        self.assertEqual(res_users.status_code, 200)
        self.assertIn('Gestion des utilisateurs', res_users.content.decode('utf-8'))

        # L'Admin ne peut PAS accéder au tableau de bord, aux incidents, ni au chat opérateur
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 403)
        self.assertEqual(self.client.get(reverse('incidents')).status_code, 403)
        self.assertEqual(self.client.get(reverse('team_chat')).status_code, 403)
        self.assertEqual(self.client.get(reverse('home')).status_code, 302)
        self.assertEqual(self.client.get(reverse('home')).url, reverse('users_management'))

        # 4. Création d'un nouvel utilisateur standard avec mot de passe haché
        res_create = self.client.post(
            reverse('user_create'),
            {
                'username': 'auditeur',
                'password': 'audit1234',
                'first_name': 'Nadia',
                'last_name': 'Audit',
                'email': 'nadia@coldchain.local',
                'account_type': 'operator',
                'role': '',
            },
        )
        self.assertEqual(res_create.status_code, 302)
        created = User.objects.get(username='auditeur')
        self.assertTrue(created.check_password('audit1234'))
        self.assertFalse(created.is_staff)

        # 5. Rejet d'un rôle unique déjà pris (TECH déjà pris par tech)
        self.client.post(
            reverse('user_create'),
            {
                'username': 'dup_tech',
                'password': 'password123',
                'account_type': 'operator',
                'role': 'TECH',
            },
        )
        self.assertFalse(User.objects.filter(username='dup_tech').exists())

        # 6. Mise à jour utilisateur + réinitialisation mot de passe
        res_upd = self.client.post(
            reverse('user_update', args=[created.id]),
            {
                'first_name': 'NadiaUpdated',
                'last_name': 'Audit',
                'email': 'nadia2@coldchain.local',
                'account_type': 'operator',
                'role': '',
                'new_password': 'newpass123',
            },
        )
        self.assertEqual(res_upd.status_code, 302)
        created.refresh_from_db()
        self.assertEqual(created.first_name, 'NadiaUpdated')
        self.assertTrue(created.check_password('newpass123'))

        # 7. Désactivation / Réactivation + protection contre auto-désactivation
        self.client.post(reverse('user_toggle_active', args=[created.id]))
        created.refresh_from_db()
        self.assertFalse(created.is_active)

        self.client.post(reverse('user_toggle_active', args=[admin_user.id]))
        admin_user.refresh_from_db()
        self.assertTrue(admin_user.is_active)

        # 8. Suppression + protection contre auto-suppression
        self.client.post(reverse('user_delete', args=[admin_user.id]))
        self.assertTrue(User.objects.filter(pk=admin_user.pk).exists())

        self.client.post(reverse('user_delete', args=[created.id]))
        self.assertFalse(User.objects.filter(pk=created.pk).exists())

    @patch('sensors.services.trigger_all_alerts_async')
    def test_11_ai_prediction_15min_and_led_removed(self, _mock_alert):
        from .ml import get_temperature_prediction_15min

        self.client.login(username='tech', password='tech1234')

        # Les fonctionnalités LED sont supprimées (404)
        self.assertEqual(self.client.get('/api/led/').status_code, 404)
        self.assertEqual(self.client.post('/api/led/', {'state': 'ON'}).status_code, 404)

        # Injection de 5 mesures pour alimenter la prédiction IA (+15 min)
        for temp in (14.5, 15.0, 15.6, 16.2, 16.8):
            Dht11.objects.create(temp=temp, hum=52.0)

        pred = get_temperature_prediction_15min()
        self.assertTrue(pred['available'])
        self.assertIsInstance(pred['predicted_temp'], float)
        self.assertIn(pred['status_code'], ('normal', 'preventive', 'incident'))

        dash_res = self.client.get(reverse('dashboard'))
        self.assertEqual(dash_res.status_code, 200)
        dash_html = dash_res.content.decode('utf-8')
        self.assertIn('Prédiction IA de température (+15 min)', dash_html)
        self.assertNotIn('ledControlPanel', dash_html)

        live_res = self.client.get(reverse('live_dashboard_data'))
        self.assertEqual(live_res.status_code, 200)
        live_json = live_res.json()
        self.assertNotIn('led_state', live_json)
        self.assertTrue(live_json['ai_prediction']['available'])

    @patch('sensors.services.trigger_all_alerts_async')
    def test_12_teams_chat_workspace_and_live_ajax(self, _mock_alert):
        self._post_temp(23.8)
        inc = Incident.objects.first()
        self.assertIsNotNone(inc)

        self.client.login(username='tech', password='tech1234')
        res_chat = self.client.get(f"{reverse('team_chat')}?incident={inc.id}")
        self.assertEqual(res_chat.status_code, 200)
        self.assertIn('Chat Équipe ColdChain', res_chat.content.decode('utf-8'))

        # Envoi AJAX JSON style Microsoft Teams
        post_res = self.client.post(
            reverse('add_incident_comment', args=[inc.id]),
            data=json.dumps({'message': 'Sonde vérifiée sur site.'}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(post_res.status_code, 200)
        payload = post_res.json()
        self.assertTrue(payload['ok'])
        self.assertEqual(payload['message']['role_code'], 'TECH')
        self.assertEqual(payload['message']['message'], 'Sonde vérifiée sur site.')

        # Polling API messages
        poll_res = self.client.get(reverse('chat_messages_api', args=[inc.id]))
        self.assertEqual(poll_res.status_code, 200)
        msgs = poll_res.json()['messages']
        self.assertTrue(any(m['message'] == 'Sonde vérifiée sur site.' for m in msgs))
