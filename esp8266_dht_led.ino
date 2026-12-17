#include <ESP8266WiFi.h>
#include <PubSubClient.h>
#include <DHT.h>

// ============================================================
// 1. CONFIGURATION MATERIELLE (ESP8266 + DHT11 + LED)
// ============================================================
#define DHTPIN D2                 // Capteur DHT11 sur D2 (GPIO4)
#define DHTTYPE DHT11
#define LED_EXT_PIN D1            // LED externe sur D1 (GPIO5) + resistance 220 Ohm -> GND
#define LED_BOARD_PIN LED_BUILTIN // LED bleue integree sur l'ESP8266 (active LOW)

DHT dht(DHTPIN, DHTTYPE);

// ============================================================
// 2. CONFIGURATION WI-FI (2.4 GHz OBLIGATOIRE) ET BROKER MQTT
// ============================================================
const char* WIFI_SSID     = "RITAJDELICE 2.4G";
const char* WIFI_PASSWORD = "RITAJ2020";

const char* MQTT_BROKER   = "broker.hivemq.com";
const int   MQTT_PORT     = 1883;

const char* DEVICE_ID       = "esp8266-001";
const char* TOPIC_DHT       = "ahmed972/sensors/esp8266-001/dht11";
const char* TOPIC_LED_CMD   = "ahmed972/devices/esp8266-001/cmd/led";
const char* TOPIC_LED_STATE = "ahmed972/devices/esp8266-001/state/led";

const unsigned long PUBLISH_INTERVAL_MS   = 10000; // Envoi toutes les 10 secondes
const unsigned long RECONNECT_INTERVAL_MS = 5000;

WiFiClient espClient;
PubSubClient mqttClient(espClient);

unsigned long lastPublishMs   = 0;
unsigned long lastReconnectMs = 0;
bool firstPublishDone         = false;

// ============================================================
// 3. PILOTAGE DE LA LED (Externe D1 + Integree LED_BUILTIN)
// ============================================================
void setLedState(bool on) {
  digitalWrite(LED_EXT_PIN, on ? HIGH : LOW);    // LED externe : HIGH = allumee
  digitalWrite(LED_BOARD_PIN, on ? LOW : HIGH);  // LED integree : LOW = allumee
}

// ============================================================
// 4. RECEPTION DES COMMANDES MQTT (LED ON / OFF depuis Django)
// ============================================================
void mqttCallback(char* topic, byte* payload, unsigned int length) {
  String message = "";
  for (unsigned int i = 0; i < length; i++) {
    message += (char)payload[i];
  }
  message.trim();
  message.toUpperCase();

  Serial.print("[MQTT RECU] Topic: ");
  Serial.print(topic);
  Serial.print(" | Message: ");
  Serial.println(message);

  if (String(topic) == TOPIC_LED_CMD) {
    if (message == "ON" || message == "1") {
      setLedState(true);
      Serial.println("=> LED ALLUMEE (ON)");
      mqttClient.publish(TOPIC_LED_STATE, "ON");
    } else if (message == "OFF" || message == "0") {
      setLedState(false);
      Serial.println("=> LED ETEINTE (OFF)");
      mqttClient.publish(TOPIC_LED_STATE, "OFF");
    }
  }
}

// ============================================================
// 5. DIAGNOSTIC + CONNEXION WI-FI COMPATIBLE ROUTEURE WI-FI 6
// ============================================================
const char* wifiStatusText(wl_status_t st) {
  switch (st) {
    case WL_NO_SSID_AVAIL:  return "SSID introuvable (hors portee ou 5GHz)";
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

  // Correctifs indispensables pour routeurs Wi-Fi 6 (802.11ax / WPA2-WPA3)
  WiFi.persistent(false);
  WiFi.disconnect(true);
  delay(200);
  WiFi.mode(WIFI_STA);
  WiFi.setSleepMode(WIFI_NONE_SLEEP);
  WiFi.setPhyMode(WIFI_PHY_MODE_11G); // Force mode 802.11g (evite le blocage sur routeurs 802.11ax)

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
      Serial.println("Nouvelle tentative dans 5 secondes (ou utilisez un partage de connexion 2.4 GHz / WPA2)...");
      delay(5000);
    }
  }

  Serial.println("\nWi-Fi connecte !");
  Serial.print("IP ESP8266 : ");
  Serial.println(WiFi.localIP());
}

// ============================================================
// 6. CONNEXION AU BROKER MQTT
// ============================================================
bool reconnectMQTT() {
  String clientId = "ahmed972-" + String(DEVICE_ID) + "-" + String(ESP.getChipId(), HEX) + "-" + String(random(1000, 9999));
  Serial.print("Connexion MQTT vers ");
  Serial.print(MQTT_BROKER);
  Serial.print(":");
  Serial.print(MQTT_PORT);
  Serial.print(" ... ");

  if (mqttClient.connect(clientId.c_str())) {
    Serial.println("CONNECTE !");
    mqttClient.subscribe(TOPIC_LED_CMD);
    Serial.print("Abonne au topic LED : ");
    Serial.println(TOPIC_LED_CMD);
    return true;
  } else {
    Serial.print("ECHEC, code rc=");
    Serial.println(mqttClient.state());
    return false;
  }
}

// ============================================================
// 7. SETUP
// ============================================================
void setup() {
  Serial.begin(115200);
  delay(500);
  randomSeed(micros());

  pinMode(LED_EXT_PIN, OUTPUT);
  pinMode(LED_BOARD_PIN, OUTPUT);
  setLedState(false);

  dht.begin();
  connectWiFi();

  mqttClient.setServer(MQTT_BROKER, MQTT_PORT);
  mqttClient.setCallback(mqttCallback);
  reconnectMQTT();
}

// ============================================================
// 8. LOOP (PUBLIE DHT11 + ECOUTE COMMANDES LED EN TEMPS REEL)
// ============================================================
void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    connectWiFi();
  }

  unsigned long now = millis();

  if (!mqttClient.connected()) {
    if (now - lastReconnectMs >= RECONNECT_INTERVAL_MS) {
      lastReconnectMs = now;
      reconnectMQTT();
    }
    return;
  }

  mqttClient.loop();

  if ((!firstPublishDone && now >= 2000) || (now - lastPublishMs >= PUBLISH_INTERVAL_MS)) {
    firstPublishDone = true;
    lastPublishMs = now;

    float temperature = dht.readTemperature();
    float humidity    = dht.readHumidity();

    if (isnan(temperature) || isnan(humidity)) {
      Serial.println("Erreur lecture DHT11 (verifiez cablage sur D2)");
      return;
    }

    String json = "{\"temperature\":" + String(temperature, 1)
                + ",\"humidity\":" + String(humidity, 1) + "}";

    if (mqttClient.publish(TOPIC_DHT, json.c_str())) {
      Serial.print("[MQTT PUBLIE] ");
      Serial.print(TOPIC_DHT);
      Serial.print(" -> ");
      Serial.println(json);
    } else {
      Serial.println("[MQTT ERREUR] Echec publication DHT11");
    }
  }
}
