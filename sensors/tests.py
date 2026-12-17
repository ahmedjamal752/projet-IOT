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
            post_res = self._post_temp(5.0)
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

        # 5 °C -> Aucun nouvel incident
        self.assertEqual(self._post_temp(5).status_code, 201)
        self.assertEqual(Incident.objects.count(), 0)

        # 9 °C -> Ouverture : min=max=9
        self.assertEqual(self._post_temp(9).status_code, 201)
        self.assertEqual(Incident.objects.count(), 1)
        inc = Incident.objects.first()
        self.assertTrue(inc.en_cours)
        self.assertEqual(inc.temperature_min, 9.0)
        self.assertEqual(inc.temperature_max, 9.0)

        # 11 °C -> Même incident, max=11
        self.assertEqual(self._post_temp(11).status_code, 201)
        self.assertEqual(Incident.objects.count(), 1)
        inc.refresh_from_db()
        self.assertEqual(inc.temperature_min, 9.0)
        self.assertEqual(inc.temperature_max, 11.0)

        # 1 °C -> Même incident, min=1
        self.assertEqual(self._post_temp(1).status_code, 201)
        self.assertEqual(Incident.objects.count(), 1)
        inc.refresh_from_db()
        self.assertEqual(inc.temperature_min, 1.0)
        self.assertEqual(inc.temperature_max, 11.0)

        # 6 °C -> Clôture, durée = fin - début, extrêmes inchangés
        self.assertEqual(self._post_temp(6).status_code, 201)
        self.assertEqual(Incident.objects.count(), 1)
        inc.refresh_from_db()
        self.assertFalse(inc.en_cours)
        self.assertIsNotNone(inc.fin)
        self.assertEqual(inc.duree, inc.fin - inc.debut)
        self.assertEqual(inc.temperature_min, 1.0)
        self.assertEqual(inc.temperature_max, 11.0)

        # 2 puis 8 °C (bornes inclusives) -> Aucun nouvel incident
        self.assertEqual(self._post_temp(2).status_code, 201)
        self.assertEqual(self._post_temp(8).status_code, 201)
        self.assertEqual(Incident.objects.count(), 1)

        # 9 °C -> Nouvel incident ouvert
        self.assertEqual(self._post_temp(9).status_code, 201)
        self.assertEqual(Incident.objects.count(), 2)
        inc2 = Incident.objects.filter(en_cours=True).first()
        self.assertIsNotNone(inc2)
        self.assertEqual(inc2.temperature_min, 9.0)
        self.assertEqual(inc2.temperature_max, 9.0)

        # null -> Aucun changement d'état
        self.assertEqual(self._post_temp(None).status_code, 201)
        self.assertEqual(Incident.objects.count(), 2)
        inc2.refresh_from_db()
        self.assertTrue(inc2.en_cours)
        self.assertEqual(inc2.temperature_min, 9.0)
        self.assertEqual(inc2.temperature_max, 9.0)

    @patch('sensors.services.trigger_all_alerts_async')
    def test_07_08_independent_ack_and_no_double_ack(self, _mock_alert):
        self._post_temp(9.5)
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
