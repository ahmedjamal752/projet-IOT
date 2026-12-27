from django.contrib.auth import views as auth_views
from django.shortcuts import redirect
from django.urls import path

from . import api, views

urlpatterns = [
    # Authentification Cold Chain (redirige Admin -> /users/, Opérateurs -> /dashboard/)
    path("login/", views.RoleBasedLoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),

    # Accueil & Tableau de bord Opérateurs (interdit à l'Admin seul -> 403)
    path("", views.home_view, name="home"),
    path("dashboard/", views.dashboard_view, name="dashboard"),
    path("api/dashboard/", views.dashboard_view, name="api_dashboard"),
    path("latest/", views.latest_json, name="latest"),

    # Incidents & Acquittement sécurisé côté serveur
    path("incidents/", views.incidents_view, name="incidents"),
    path("incidents/<int:pk>/ack/", views.acquitter, name="ack"),
    path("incidents/<int:incident_id>/comment/", views.add_incident_comment, name="add_incident_comment"),

    # Chat Équipe style Microsoft Teams (Opérateurs)
    path("chat/", views.team_chat_view, name="team_chat"),
    path("chat/<int:incident_id>/messages/", views.chat_messages_api, name="chat_messages_api"),

    # Administration des Utilisateurs & Opérateurs (Acteur Admin uniquement)
    path("users/", views.users_management_view, name="users_management"),
    path("users/create/", views.user_create_view, name="user_create"),
    path("users/<int:user_id>/update/", views.user_update_view, name="user_update"),
    path("users/<int:user_id>/toggle-active/", views.user_toggle_active_view, name="user_toggle_active"),
    path("users/<int:user_id>/delete/", views.user_delete_view, name="user_delete"),

    # Export, Simulation & Flux temps réel JSON (inclut prédiction IA +15 min)
    path("export/csv/", views.export_csv, name="export_csv"),
    path("simulate/", views.simulate_reading, name="simulate_reading"),
    path("api/dashboard-data/", views.live_dashboard_data, name="live_dashboard_data"),

    # Endpoints API REST (Dlist protégé par IsAuthenticated ; api/post ouvert pour le capteur)
    path("api", api.Dlist, name="api_list"),
    path("api/", api.Dlist, name="api_list_slash"),
    path("api/get", api.Dlist, name="api_get"),
    path("api/post", api.Dhtviews.as_view(), name="api_post"),
    path("api/post/", api.Dhtviews.as_view(), name="api_post_slash"),
    path("test/", lambda request: redirect("home")),
]
