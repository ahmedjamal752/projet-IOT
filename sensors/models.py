from django.conf import settings
from django.db import models
from django.utils import timezone


class Dht11(models.Model):
    device_id = models.CharField(max_length=100, default='esp8266-001', blank=True)
    temp = models.FloatField(null=True)
    hum = models.FloatField(null=True)
    dt = models.DateTimeField(auto_now_add=True, null=True)

    def __str__(self):
        return f"[{self.dt}] ({self.device_id}) Temp: {self.temp}°C, Hum: {self.hum}%"


class LedState(models.Model):
    STATE_CHOICES = [
        ('ON', 'Allumée (ON)'),
        ('OFF', 'Éteinte (OFF)'),
    ]

    device_id = models.CharField(max_length=100, unique=True, default='esp8266-001')
    state = models.CharField(max_length=10, choices=STATE_CHOICES, default='OFF')
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"LED [{self.device_id}] : {self.state} ({self.updated_at})"


class Operateur(models.Model):
    class Role(models.TextChoices):
        TECH = "TECH", "Technical Fridge Manager"
        MANAGER = "MANAGER", "Fridge Manager"
        CEO = "CEO", "CEO"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
    )
    role = models.CharField(
        max_length=10,
        choices=Role.choices,
        unique=True,
    )
    telephone = models.CharField(max_length=25)
    token_telegram = models.CharField(max_length=200, blank=True)
    chat_id_telegram = models.CharField(max_length=50, blank=True)

    def __str__(self):
        return self.user.username


class Incident(models.Model):
    debut = models.DateTimeField(default=timezone.now)
    fin = models.DateTimeField(null=True, blank=True)
    en_cours = models.BooleanField(default=True)
    temperature_min = models.FloatField(default=0.0)
    temperature_max = models.FloatField(default=0.0)
    ack1 = models.BooleanField(default=False)
    ack2 = models.BooleanField(default=False)
    ack3 = models.BooleanField(default=False)
    message1 = models.TextField(blank=True)
    message2 = models.TextField(blank=True)
    message3 = models.TextField(blank=True)
    duree = models.DurationField(null=True, blank=True)

    # Champs complémentaires pour le suivi multi-alertes & chatgroup
    compteur_alertes = models.IntegerField(default=1)
    operateurs_invites = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ['-debut']

    def cloturer(self, instant):
        if self.en_cours:
            self.fin = instant
            self.duree = instant - self.debut
            self.en_cours = False
            self.save()

    # Propriétés de compatibilité pour les vues et templates existants
    @property
    def etat(self):
        return 'ACTIF' if self.en_cours else 'RESOLU'

    @property
    def date_debut(self):
        return self.debut

    @property
    def date_fin(self):
        return self.fin

    @property
    def temp_max(self):
        return self.temperature_max

    @property
    def duree_str(self):
        if self.duree is not None:
            diff = self.duree
        else:
            end = self.fin if self.fin else timezone.now()
            diff = end - self.debut
        total_seconds = max(0, int(diff.total_seconds()))
        minutes, seconds = divmod(total_seconds, 60)
        hours, minutes = divmod(minutes, 60)
        if hours > 0:
            return f"{hours}h {minutes:02d}m {seconds:02d}s"
        if minutes > 0:
            return f"{minutes}m {seconds:02d}s"
        return f"{seconds}s"

    def __str__(self):
        statut = "En cours" if self.en_cours else "Clôturé"
        return (
            f"Incident #{self.id} [{statut}] - "
            f"Min: {self.temperature_min}°C / Max: {self.temperature_max}°C"
        )


class IncidentMessage(models.Model):
    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name='messages')
    auteur = models.CharField(max_length=100)
    message = models.TextField()
    is_system = models.BooleanField(default=False)
    date_envoi = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['date_envoi']

    def __str__(self):
        return f"[{self.date_envoi:%d/%m %H:%M:%S}] {self.auteur}: {self.message[:30]}"
