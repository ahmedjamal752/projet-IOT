from django.db import transaction
from rest_framework import generics
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Dht11
from .serializers import DHT11serialize
from .services import traiter_mesure


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def Dlist(request):
    """Lecture sécurisée de toutes les mesures (authentification requise)."""
    all_data = Dht11.objects.all()
    data = DHT11serialize(all_data, many=True).data
    return Response({'data': data})


class Dhtviews(generics.CreateAPIView):
    """
    Endpoint d'ingestion capteur (/api/post).
    Laissé ouvert pour le capteur local ESP8266 (à sécuriser par token/API key avant déploiement).
    """
    queryset = Dht11.objects.all()
    serializer_class = DHT11serialize

    @transaction.atomic
    def perform_create(self, serializer):
        mesure = serializer.save()
        traiter_mesure(mesure)
