#include <ESP8266WiFi.h>
#include <ESP8266HTTPClient.h>
#include <WiFiClient.h>
#include <PubSubClient.h>
#include <DHT.h>

// ============================================================
// 1. CONFIGURATION MATERIELLE (ESP8266 + DHT11)
// ============================================================
#define DHTPIN D2       // Capteur DHT11 sur D2 (GPIO4)
#define DHTTYPE DHT11

DHT dht(DHTPIN, DHTTYPE);

// ============================================================
// 2. CONFIGURATION WI-FI (2.4 GHz OBLIGATOIRE)
// ============================================================
const char* WIFI_SSID     = "Et@ehei";
const char* WIFI_PASSWORD = "eheio2023";

// ============================================================
// 3. DOUBLE ENVOI : PYTHONANYWHERE (HTTP) + PC LOCAL (MQTT)
// ============================================================
const char* DEVICE_ID  = "esp8266-001";

// Serveur PythonAnywhere (fonctionne sur plan gratuit, port 80)
const char* SERVER_URL = "http://ahmed972.pythonanywhere.com/api/post";

// Broker MQTT public (pour reception instantanee sur votre PC local)
const char* MQTT_BROKER = "broker.hivemq.com";
const int   MQTT_PORT   = 1883;
const char* TOPIC_DHT   = "ahmed972/sensors/esp8266-001/dht11";

const unsigned long SEND_INTERVAL_MS      = 5000;  // Une mesure toutes les 5 secondes (synchro temps reel)
const unsigned long RECONNECT_INTERVAL_MS = 10000;

WiFiClient mqttNetClient;
PubSubClient mqttClient(mqttNetClient);

unsigned long lastSendMs      = 0;
unsigned long lastReconnectMs = 0;
bool firstSendDone            = false;

// ============================================================
// 4. DIAGNOSTIC + CONNEXION WI-FI (COMPATIBLE WI-FI 6 / WPA2)
// ============================================================
const char* wifiStatusText(wl_status_t st) {
  switch (st) {
    case WL_NO_SSID_AVAIL:  return "SSID introuvable (hors portee ou reseau 5GHz)";
    case WL_CONNECT_FAILED: return "Echec connexion (WPA3/Wi-Fi 6 ou mot de passe refuse)";
    case WL_WRONG_PASSWORD: return "Mot de passe incorrect";
    case WL_DISCONNECTED:   return "Deconnecte (handshake refuse par le routeur)";
    case WL_IDLE_STATUS:    return "En attente";
    case WL_CONNECTED:      return "Connecte";
    default:                return "Erreur inconnue";
  }
}

void scanAndPrintNetworks() {
  Serial.println("\n--- Scan des reseaux 2.4 GHz vus par l'ESP8266 ---");
  int n = WiFi.scanNetworks();
  if (n <= 0) {
    Serial.println("Aucun reseau 2.4 GHz detecte !");
  } else {
    for (int i = 0; i < n; i++) {
      Serial.print("  ");
      Serial.print(i + 1);
      Serial.print(") ");
      Serial.print(WiFi.SSID(i));
      Serial.print(" | Signal: ");
      Serial.print(WiFi.RSSI(i));
      Serial.print(" dBm | Canal: ");
      Serial.println(WiFi.channel(i));
    }
  }
  Serial.println("--------------------------------------------------");
}

void connectWiFi() {
  if (WiFi.status() == WL_CONNECTED) return;

  WiFi.persistent(false);
  WiFi.disconnect(true);
  delay(200);
  WiFi.mode(WIFI_STA);
  WiFi.setSleepMode(WIFI_NONE_SLEEP);
  WiFi.setPhyMode(WIFI_PHY_MODE_11G);

  while (WiFi.status() != WL_CONNECTED) {
    Serial.print("\nConnexion Wi-Fi a [");
    Serial.print(WIFI_SSID);
    Serial.print("] ");
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

    unsigned long startAttempt = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - startAttempt < 15000) {
      delay(500);
      Serial.print(".");
    }

    if (WiFi.status() != WL_CONNECTED) {
      wl_status_t st = WiFi.status();
      Serial.println();
      Serial.print("[ERREUR WI-FI] Code=");
      Serial.print(st);
      Serial.print(" -> ");
      Serial.println(wifiStatusText(st));
      scanAndPrintNetworks();
      Serial.println("Nouvelle tentative dans 5 secondes...");
      delay(5000);
    }
  }

  Serial.println("\nWi-Fi connecte !");
  Serial.print("IP ESP8266 : ");
  Serial.println(WiFi.localIP());
}

// ============================================================
// 5. CONNEXION MQTT NON-BLOQUANTE (POUR PC LOCAL)
// ============================================================
void tryConnectMQTT() {
  if (mqttClient.connected()) return;
  String clientId = "ahmed972-" + String(DEVICE_ID) + "-" + String(ESP.getChipId(), HEX) + "-" + String(random(1000, 9999));
  Serial.print("[MQTT] Connexion a ");
  Serial.print(MQTT_BROKER);
  Serial.print(":");
  Serial.print(MQTT_PORT);
  Serial.print(" ... ");

  if (mqttClient.connect(clientId.c_str())) {
    Serial.println("CONNECTE !");
  } else {
    Serial.print("Indisponible (rc=");
    Serial.print(mqttClient.state());
    Serial.println(") - HTTP PythonAnywhere reste actif.");
  }
}

// ============================================================
// 6. ENVOI HTTP POST VERS PYTHONANYWHERE
// ============================================================
void sendToPythonAnywhere(float temperature, float humidity) {
  WiFiClient httpClient;
  HTTPClient http;
  http.setTimeout(8000);

  String json = "{\"device_id\":\"" + String(DEVICE_ID)
              + "\",\"temp\":" + String(temperature, 1)
              + ",\"hum\":" + String(humidity, 1) + "}";

  if (http.begin(httpClient, SERVER_URL)) {
    http.addHeader("Content-Type", "application/json");
    int httpCode = http.POST(json);
    Serial.print("[HTTP PythonAnywhere] Code=");
    Serial.print(httpCode);
    if (httpCode > 0) {
      Serial.print(" | Reponse=");
      Serial.println(http.getString());
    } else {
      Serial.print(" | Erreur=");
      Serial.println(http.errorToString(httpCode));
    }
    http.end();
  } else {
    Serial.println("[HTTP PythonAnywhere] Impossible d'initialiser la connexion");
  }
}

// ============================================================
// 7. ENVOI MQTT VERS PC LOCAL (HIVEMQ)
// ============================================================
void sendToMQTT(float temperature, float humidity) {
  if (!mqttClient.connected()) return;

  String json = "{\"temperature\":" + String(temperature, 1)
              + ",\"humidity\":" + String(humidity, 1) + "}";

  if (mqttClient.publish(TOPIC_DHT, json.c_str())) {
    Serial.print("[MQTT Local] ");
    Serial.print(TOPIC_DHT);
    Serial.print(" -> ");
    Serial.println(json);
  } else {
    Serial.println("[MQTT Local] Echec publication");
  }
}

// ============================================================
// 8. SETUP & LOOP
// ============================================================
void setup() {
  Serial.begin(115200);
  delay(500);
  randomSeed(micros());

  dht.begin();
  connectWiFi();

  mqttClient.setServer(MQTT_BROKER, MQTT_PORT);
  tryConnectMQTT();
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    connectWiFi();
  }

  unsigned long now = millis();

  // Reconnexion MQTT non-bloquante (ne bloque jamais l'envoi HTTP PythonAnywhere)
  if (!mqttClient.connected()) {
    if (now - lastReconnectMs >= RECONNECT_INTERVAL_MS) {
      lastReconnectMs = now;
      tryConnectMQTT();
    }
  } else {
    mqttClient.loop();
  }

  // Envoi d'une mesure apres 2s, puis toutes les 10s
  if ((!firstSendDone && now >= 2000) || (now - lastSendMs >= SEND_INTERVAL_MS)) {
    firstSendDone = true;
    lastSendMs = now;

    float temperature = dht.readTemperature();
    float humidity    = dht.readHumidity();

    if (isnan(temperature) || isnan(humidity)) {
      Serial.println("[DHT11] Erreur lecture capteur (verifiez cablage sur D2)");
      return;
    }

    // 1. Envoi direct vers PythonAnywhere (HTTP POST /api/post)
    sendToPythonAnywhere(temperature, humidity);

    // 2. Envoi direct vers PC local via MQTT (HiveMQ)
    sendToMQTT(temperature, humidity);
  }
}
