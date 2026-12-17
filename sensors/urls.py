from django.contrib.auth import views as auth_views
from django.shortcuts import redirect
from django.urls import path

from . import api, views

urlpatterns = [
    # Authentification Cold Chain
    path(
        "login/",
        auth_views.LoginView.as_view(template_name="sensors/login.html"),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),

    # Accueil & Vues Web Plateforme
    path("", views.dashboard_view, name="home"),
    path("dashboard/", views.dashboard_view, name="dashboard"),
    path("api/dashboard/", views.dashboard_view, name="api_dashboard"),
    path("latest/", views.latest_json, name="latest"),

    # Incidents & Acquittement sécurisé côté serveur
    path("incidents/", views.incidents_view, name="incidents"),
    path("incidents/<int:pk>/ack/", views.acquitter, name="ack"),
    path("incidents/<int:incident_id>/comment/", views.add_incident_comment, name="add_incident_comment"),

    # Export, Simulation & Contrôle LED MQTT
    path("export/csv/", views.export_csv, name="export_csv"),
    path("simulate/", views.simulate_reading, name="simulate_reading"),
    path("api/dashboard-data/", views.live_dashboard_data, name="live_dashboard_data"),
    path("api/led/", views.control_led, name="control_led"),
    path("led/control/", views.control_led, name="control_led_form"),

    # Endpoints API REST (Dlist protégé par IsAuthenticated ; api/post ouvert pour le capteur local)
    path("api", api.Dlist, name="api_list"),
    path("api/", api.Dlist, name="api_list_slash"),
    path("api/get", api.Dlist, name="api_get"),
    path("api/post", api.Dhtviews.as_view(), name="api_post"),
    path("api/post/", api.Dhtviews.as_view(), name="api_post_slash"),
    path("test/", lambda request: redirect("dashboard")),
]
