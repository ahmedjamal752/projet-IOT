from django.contrib import admin
from .models import Dht11, Incident, IncidentMessage, LedState, Operateur


@admin.register(Dht11)
class Dht11Admin(admin.ModelAdmin):
    list_display = ('id', 'device_id', 'temp', 'hum', 'dt')
    list_filter = ('device_id', 'dt')
    ordering = ('-dt',)


@admin.register(Operateur)
class OperateurAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'telephone', 'chat_id_telegram')
    list_filter = ('role',)


@admin.register(LedState)
class LedStateAdmin(admin.ModelAdmin):
    list_display = ('device_id', 'state', 'updated_at')
    list_filter = ('state',)


class IncidentMessageInline(admin.TabularInline):
    model = IncidentMessage
    extra = 0


@admin.register(Incident)
class IncidentAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'en_cours', 'debut', 'fin', 'duree',
        'temperature_min', 'temperature_max',
        'ack1', 'ack2', 'ack3', 'compteur_alertes',
    )
    list_filter = ('en_cours', 'ack1', 'ack2', 'ack3', 'debut')
    inlines = [IncidentMessageInline]


@admin.register(IncidentMessage)
class IncidentMessageAdmin(admin.ModelAdmin):
    list_display = ('id', 'incident', 'auteur', 'is_system', 'date_envoi', 'message')
    list_filter = ('is_system', 'date_envoi')
