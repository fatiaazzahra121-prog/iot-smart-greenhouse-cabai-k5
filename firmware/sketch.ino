#include <Arduino.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <DHT.h>
#include <math.h>

// ===================== KONFIGURASI JARINGAN & EMQX =====================
const char* WIFI_SSID      = "Wokwi-GUEST";
const char* WIFI_PASS      = "";

const char* MQTT_HOST      = "e60ffc6f.ala.asia-southeast1.emqxsl.com";
const int   MQTT_PORT      = 8883;
const char* MQTT_CLIENT_ID = "esp32_cabai_node1_k5";
const char* MQTT_USER      = "node_cabai";
const char* MQTT_PASS      = "#Fatia02";

const char* TOPIC_TELEMETRY = "nursery/cabai/node1/telemetry";
const char* TOPIC_CMD       = "nursery/cabai/node1/cmd";
const char* TOPIC_ACK       = "nursery/cabai/node1/ack";
const char* TOPIC_STATUS    = "nursery/cabai/node1/status";

// Tempel isi file broker-config/emqxsl-ca.crt di antara R"EOF( dan )EOF"
const char* EMQX_ROOT_CA = R"EOF(
-----BEGIN CERTIFICATE-----
"ISI_PASSWORD_NODE_CABAI_DISINI"
-----END CERTIFICATE-----
)EOF";

// ===================== PIN & PARAMETER KONTROL =====================
#define DHT_PIN        15
#define DHT_TYPE       DHT22
#define SOIL_ADC_PIN   34
#define RELAY_PIN      26
#define WIFI_SW_PIN    27

float threshOn                       = 50.0f;
float threshOff                      = 70.0f;
const unsigned long FAILSAFE_MAX_MS  = 30000;
const unsigned long READ_INTERVAL_MS = 2000;

const float NOISE_STD_DEV    = 2.5f;
const int   SPIKE_CHANCE_PCT = 5;
const float SPIKE_MAGNITUDE  = 15.0f;

const int MA_WINDOW = 5;
float maBuffer[MA_WINDOW];
int maIndex = 0;
int maCount = 0;

// ===================== STORE-AND-FORWARD BUFFER =====================
struct TelemetryRecord {
  unsigned long seq;
  float soilNoisy;
  float soilFilt;
  float temp;
  float hum;
  bool pump;
  bool failsafe;
  bool isAuto;
};

const int QUEUE_CAP = 60;
TelemetryRecord offlineQueue[QUEUE_CAP];
int qHead = 0, qTail = 0, qCount = 0;

// ===================== OBJEK & STATE =====================
DHT dht(DHT_PIN, DHT_TYPE);
WiFiClientSecure tlsClient;
PubSubClient mqtt(tlsClient);

bool pumpState       = false;
bool failsafeActive  = false;
bool autoMode        = true;
bool lastWifiAllowed = true;

unsigned long pumpStartTime  = 0;
unsigned long lastReadTime   = 0;
unsigned long lastMqttRetry  = 0;
unsigned long lastFlushTime  = 0;
unsigned long sampleSeq      = 0;

float lastValidTemp = 28.0f;
float lastValidHum  = 70.0f;
float lastPotPct = -10.0f;

// ===================== UTILITAS SENSOR & FILTER =====================
float generateGaussianNoise(float stdDev) {
  float u1 = max(1e-6f, random(1, 10000) / 10000.0f);
  float u2 = random(1, 10000) / 10000.0f;
  float z0 = sqrt(-2.0f * log(u1)) * cos(2.0f * PI * u2);
  return z0 * stdDev;
}

float injectSyntheticNoise(float cleanVal, bool &isSpike) {
  float noise = generateGaussianNoise(NOISE_STD_DEV);
  float spike = 0.0f;
  isSpike = false;

  if (random(0, 100) < SPIKE_CHANCE_PCT) {
    spike = (random(0, 2) == 0 ? 1.0f : -1.0f) * SPIKE_MAGNITUDE;
    isSpike = true;
  }
  return constrain(cleanVal + noise + spike, 0.0f, 100.0f);
}

float updateMovingAverage(float newVal) {
  maBuffer[maIndex] = newVal;
  maIndex = (maIndex + 1) % MA_WINDOW;
  if (maCount < MA_WINDOW) maCount++;

  float sum = 0.0f;
  for (int i = 0; i < maCount; i++) sum += maBuffer[i];
  return sum / maCount;
}

void setPump(bool on) {
  if (on && !pumpState) {
    pumpState = true;
    pumpStartTime = millis();
    digitalWrite(RELAY_PIN, HIGH);
  } else if (!on && pumpState) {
    pumpState = false;
    digitalWrite(RELAY_PIN, LOW);
  }
}

// ===================== STORE-AND-FORWARD QUEUE =====================
void enqueueRecord(const TelemetryRecord &rec) {
  if (qCount == QUEUE_CAP) {
    qHead = (qHead + 1) % QUEUE_CAP;
    qCount--;
  }
  offlineQueue[qTail] = rec;
  qTail = (qTail + 1) % QUEUE_CAP;
  qCount++;
}

bool publishTelemetry(const TelemetryRecord &rec, bool isBuffered) {
  JsonDocument doc;
  doc["seq"]        = rec.seq;
  doc["soil_noisy"] = roundf(rec.soilNoisy * 100.0f) / 100.0f;
  doc["soil_filt"]  = roundf(rec.soilFilt * 100.0f) / 100.0f;
  doc["temp"]       = roundf(rec.temp * 100.0f) / 100.0f;
  doc["hum"]        = roundf(rec.hum * 100.0f) / 100.0f;
  doc["pump"]       = rec.pump;
  doc["failsafe"]   = rec.failsafe;
  doc["mode"]       = rec.isAuto ? "AUTO" : "MANUAL";
  doc["buffered"]   = isBuffered;

  char payload[256];
  serializeJson(doc, payload, sizeof(payload));
  return mqtt.publish(TOPIC_TELEMETRY, payload);
}

void sendAck(const String &cmd, const String &cmdId, const String &status) {
  JsonDocument doc;
  doc["cmd"]       = cmd;
  if (cmdId.length() > 0) doc["cmd_id"] = cmdId;
  doc["status"]    = status;
  doc["pump"]      = pumpState;
  doc["mode"]      = autoMode ? "AUTO" : "MANUAL";
  doc["failsafe"]  = failsafeActive;
  doc["uptime_ms"] = millis();

  char payload[256];
  serializeJson(doc, payload, sizeof(payload));
  mqtt.publish(TOPIC_ACK, payload);
  Serial.printf("[ACK] %s\n", payload);
}

// ===================== HANDLER PERINTAH MQTT =====================
void mqttCallback(char* topic, byte* payload, unsigned int length) {
  String msg;
  msg.reserve(length + 1);
  for (unsigned int i = 0; i < length; i++) msg += (char)payload[i];
  msg.trim();

  Serial.printf("[CMD] Masuk di %s: %s\n", topic, msg.c_str());

  String cmd   = "";
  String cmdId = "";
  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, msg);

  if (!err && doc.is<JsonObject>()) {
    if (doc["cmd"].is<const char*>())         cmd = doc["cmd"].as<String>();
    else if (doc["action"].is<const char*>()) cmd = doc["action"].as<String>();
    else if (doc["mode"].is<const char*>())   cmd = doc["mode"].as<String>();

    if (doc["cmd_id"].is<const char*>())      cmdId = doc["cmd_id"].as<String>();
    else if (doc["cmd_id"].is<long>())        cmdId = String(doc["cmd_id"].as<long>());

    if (cmd.equalsIgnoreCase("SET_THRESH")) {
      if (doc["on"].is<float>())  threshOn  = doc["on"].as<float>();
      if (doc["off"].is<float>()) threshOff = doc["off"].as<float>();
    }
  } else {
    cmd = msg;
  }

  cmd.toUpperCase();
  String status = "OK";

  if (cmd == "PUMP_ON" || cmd == "ON" || cmd == "MANUAL_ON") {
    if (failsafeActive) {
      status = "REJECTED_FAILSAFE_ACTIVE";
    } else {
      autoMode = false;
      setPump(true);
    }
  } else if (cmd == "PUMP_OFF" || cmd == "OFF" || cmd == "MANUAL_OFF") {
    autoMode = false;
    setPump(false);
  } else if (cmd == "AUTO" || cmd == "MODE_AUTO") {
    autoMode = true;
  } else if (cmd == "RESET_FAILSAFE" || cmd == "RESET") {
    failsafeActive = false;
    setPump(false);
    autoMode = true;
  } else if (cmd == "SET_THRESH") {
    status = "THRESH_UPDATED";
  } else {
    status = "UNKNOWN_CMD";
  }

  sendAck(cmd, cmdId, status);
}

// ===================== KONEKSI WIFI & MQTT TLS =====================
void connectWiFi() {
  if (WiFi.status() == WL_CONNECTED) return;
  Serial.print("[WIFI] Menghubungkan ke Wokwi-GUEST");
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS, 6);

  unsigned long t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 8000) {
    delay(250);
    Serial.print(".");
  }
  if (WiFi.status() == WL_CONNECTED) {
    Serial.printf(" TERHUBUNG! IP=%s\n", WiFi.localIP().toString().c_str());
  } else {
    Serial.println(" GAGAL (lanjut mode offline).");
  }
}

void ensureMqttConnected() {
  if (WiFi.status() != WL_CONNECTED) return;
  if (mqtt.connected()) return;

  unsigned long now = millis();
  if (now - lastMqttRetry < 4000) return;
  lastMqttRetry = now;

  Serial.print("[MQTT] Konek TLS ke EMQX Cloud... ");
  // LWT: topik status, QoS 1, retained=true, pesan="offline"
  bool ok = mqtt.connect(
    MQTT_CLIENT_ID,
    MQTT_USER,
    MQTT_PASS,
    TOPIC_STATUS,
    1,
    true,
    "offline"
  );

  if (ok) {
    Serial.println("CONNECTED!");
    mqtt.publish(TOPIC_STATUS, "online", true);
    mqtt.subscribe(TOPIC_CMD, 1); // QoS 1 untuk perintah
  } else {
    Serial.printf("GAGAL (rc=%d)\n", mqtt.state());
  }
}

// ===================== SETUP & LOOP =====================
void setup() {
  Serial.begin(115200);
  pinMode(RELAY_PIN, OUTPUT);
  digitalWrite(RELAY_PIN, LOW);
  pinMode(WIFI_SW_PIN, INPUT_PULLUP);
  pinMode(SOIL_ADC_PIN, INPUT);

  dht.begin();
  randomSeed(analogRead(0) + micros());

  tlsClient.setCACert(EMQX_ROOT_CA);
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(mqttCallback);
  mqtt.setBufferSize(512);
  mqtt.setKeepAlive(10); // LWT cepat terpicu (~15 detik) saat koneksi putus

  Serial.println("\n=== SMART GREENHOUSE CABAI K5 (MQTT TLS + S&F) ===");
  lastWifiAllowed = (digitalRead(WIFI_SW_PIN) == HIGH);
  if (lastWifiAllowed) {
    connectWiFi();
    ensureMqttConnected();
  } else {
    Serial.println("[NET] Switch GPIO 27 di posisi OFFLINE.");
  }
}

void loop() {
  unsigned long now = millis();
  bool wifiAllowed = (digitalRead(WIFI_SW_PIN) == HIGH);
  float potNow = (analogRead(SOIL_ADC_PIN) / 4095.0f) * 100.0f;
if (fabs(potNow - lastPotPct) >= 1.5f) {
  lastPotPct = potNow;
  Serial.printf("[POT] Posisi sekarang: %.1f%%\n", potNow);
}

  // Deteksi perubahan Slide Switch simulasi putus internet
  if (wifiAllowed != lastWifiAllowed) {
    lastWifiAllowed = wifiAllowed;
    if (!wifiAllowed) {
      Serial.println("[NET] SIMULASI INTERNET PUTUS! Kontrol lokal tetap jalan, data dibuffer.");
      // Putus Wi-Fi mendadak (tanpa graceful mqtt.disconnect) agar LWT 'offline' terpicu di broker
      WiFi.disconnect(true);
    } else {
      Serial.println("[NET] INTERNET PULIH! Menyambung ulang & flush buffer Store-and-Forward...");
      connectWiFi();
    }
  }

  // Jaga koneksi saat internet aktif
  if (wifiAllowed) {
    if (WiFi.status() != WL_CONNECTED) {
      connectWiFi();
    } else {
      ensureMqttConnected();
      if (mqtt.connected()) {
        mqtt.loop();
      }
    }
  }

  // Flush antrean Store-and-Forward satu per satu (strict FIFO -> seq urut, nol duplikat)
  if (wifiAllowed && mqtt.connected() && qCount > 0 && (now - lastFlushTime >= 300)) {
    lastFlushTime = now;
    if (publishTelemetry(offlineQueue[qHead], true)) {
      Serial.printf("[S&F] Flush seq=%lu terkirim (sisa antrean=%d)\n", offlineQueue[qHead].seq, qCount - 1);
      qHead = (qHead + 1) % QUEUE_CAP;
      qCount--;
    }
  }

  // Cek Failsafe (berlaku di mode AUTO maupun MANUAL)
  if (pumpState && (millis() - pumpStartTime >= FAILSAFE_MAX_MS)) {
    failsafeActive = true;
    setPump(false);
    Serial.println("[FAILSAFE] TRIP! Pompa menyala >30 detik, dimatikan paksa.");
  }

  // Pembacaan sensor & kontrol lokal tiap 2 detik
  if (now - lastReadTime >= READ_INTERVAL_MS) {
    lastReadTime = now;

    int adcRaw = analogRead(SOIL_ADC_PIN);
    float soilClean = (adcRaw / 4095.0f) * 100.0f;

    bool isSpike = false;
    float soilNoisy = injectSyntheticNoise(soilClean, isSpike);
    float soilFilt  = updateMovingAverage(soilNoisy);

    float t = dht.readTemperature();
    float h = dht.readHumidity();
    if (!isnan(t)) lastValidTemp = t;
    if (!isnan(h)) lastValidHum  = h;

    // Kontrol Hysteresis Lokal (tetap berjalan walau internet mati)
    if (autoMode && !failsafeActive) {
      if (!pumpState && soilFilt < threshOn) {
        setPump(true);
      } else if (pumpState && soilFilt > threshOff) {
        setPump(false);
      }
    }

    sampleSeq++;
    TelemetryRecord rec = {
      sampleSeq,
      soilNoisy,
      soilFilt,
      lastValidTemp,
      lastValidHum,
      pumpState,
      failsafeActive,
      autoMode
    };

    Serial.printf("seq=%lu | Clean=%.1f Noisy=%.1f%s Filt=%.1f | T=%.1f H=%.1f | Pump=%s Mode=%s FS=%d\n",
                  rec.seq, soilClean, rec.soilNoisy, isSpike ? "!" : "", rec.soilFilt,
                  rec.temp, rec.hum, rec.pump ? "ON" : "OFF",
                  rec.isAuto ? "AUTO" : "MAN", rec.failsafe ? 1 : 0);

    // Kirim langsung hanya jika online DAN antrean kosong (agar urutan seq tidak tersalip)
    if (wifiAllowed && mqtt.connected() && qCount == 0) {
      if (!publishTelemetry(rec, false)) {
        enqueueRecord(rec);
      }
    } else {
      enqueueRecord(rec);
      Serial.printf("[S&F] Antre di RAM seq=%lu (total=%d)\n", rec.seq, qCount);
    }
  }
}
