#include <Arduino.h>
#include <DHT.h>
#include <math.h>

#define DHT_PIN        15
#define DHT_TYPE       DHT22
#define SOIL_ADC_PIN   34
#define RELAY_PIN      26
#define WIFI_SW_PIN    27

const float THRESHOLD_ON             = 50.0;
const float THRESHOLD_OFF            = 70.0;
const unsigned long FAILSAFE_MAX_MS  = 30000;
const unsigned long READ_INTERVAL_MS = 2000;

const float NOISE_STD_DEV    = 2.5;
const int   SPIKE_CHANCE_PCT = 5;
const float SPIKE_MAGNITUDE  = 15.0;

const int MA_WINDOW = 5;
float maBuffer[MA_WINDOW];
int maIndex = 0;
int maCount = 0;

DHT dht(DHT_PIN, DHT_TYPE);
bool pumpState = false;
bool failsafeActive = false;
unsigned long pumpStartTime = 0;
unsigned long lastReadTime = 0;
unsigned long sampleSeq = 0;
float lastPotPct = -10.0f;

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

  float noisyVal = cleanVal + noise + spike;
  return constrain(noisyVal, 0.0f, 100.0f);
}

float updateMovingAverage(float newVal) {
  maBuffer[maIndex] = newVal;
  maIndex = (maIndex + 1) % MA_WINDOW;
  if (maCount < MA_WINDOW) maCount++;

  float sum = 0.0f;
  for (int i = 0; i < maCount; i++) {
    sum += maBuffer[i];
  }
  return sum / maCount;
}

void setPump(bool state) {
  if (state != pumpState) {
    pumpState = state;
    digitalWrite(RELAY_PIN, pumpState ? HIGH : LOW);
    if (pumpState) {
      pumpStartTime = millis();
    }
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(RELAY_PIN, OUTPUT);
  digitalWrite(RELAY_PIN, LOW);
  pinMode(WIFI_SW_PIN, INPUT_PULLUP);

  dht.begin();
  randomSeed(analogRead(35) + micros());

  Serial.println("=== SMART GREENHOUSE PEMBIBITAN CABAI RAWIT (LOCAL MODE) ===");
  Serial.println("Ketik 'RESET' di Serial Monitor untuk reset status failsafe.");
  Serial.println("SEQ | TEMP  | HUM   | IDEAL | NOISY | FILT  | SPK | PUMP | SAFE | NET");
  Serial.println("----+-------+-------+-------+-------+-------+-----+------+------+-------");
}

void loop() {
  if (Serial.available()) {
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();
    if (cmd.equalsIgnoreCase("RESET")) {
      failsafeActive = false;
      Serial.println("[INFO] Failsafe di-reset manual.");
    }
  }

  unsigned long now = millis();
  float livePot = (analogRead(SOIL_ADC_PIN) / 4095.0f) * 100.0f;
  if (fabs(livePot - lastPotPct) >= 1.0f) {
    lastPotPct = livePot;
    Serial.printf("[POT] %.1f%%\n", livePot);
  }

  if (pumpState && (now - pumpStartTime >= FAILSAFE_MAX_MS)) {
    setPump(false);
    failsafeActive = true;
    Serial.println("[ALERT] FAILSAFE AKTIF! Pompa dipaksa mati (>30 detik menyala).");
  }

  if (now - lastReadTime >= READ_INTERVAL_MS) {
    lastReadTime = now;
    sampleSeq++;

    float tempC = dht.readTemperature();
    float airHum = dht.readHumidity();
    if (isnan(tempC) || isnan(airHum)) {
      tempC = 28.0f;
      airHum = 65.0f;
    }

    int rawAdc = analogRead(SOIL_ADC_PIN);
    float soilIdeal = (rawAdc / 4095.0f) * 100.0f;

    bool isSpike = false;
    float soilNoisy = injectSyntheticNoise(soilIdeal, isSpike);
    float soilFiltered = updateMovingAverage(soilNoisy);

    if (!failsafeActive) {
      if (!pumpState && soilFiltered < THRESHOLD_ON) {
        setPump(true);
      } else if (pumpState && soilFiltered > THRESHOLD_OFF) {
        setPump(false);
      }
    } else {
      if (soilFiltered > THRESHOLD_OFF) {
        failsafeActive = false;
        Serial.println("[INFO] Kelembapan pulih >70%, failsafe otomatis selesai.");
      }
    }

    bool simOnline = (digitalRead(WIFI_SW_PIN) == HIGH);

    Serial.printf("%3lu | %5.1f | %5.1f | %5.1f | %5.1f | %5.1f |  %d  | %-4s | %-4s | %s\n",
                  sampleSeq, tempC, airHum, soilIdeal, soilNoisy, soilFiltered,
                  isSpike ? 1 : 0,
                  pumpState ? "ON" : "OFF",
                  failsafeActive ? "TRIP" : "OK",
                  simOnline ? "ONLINE" : "OFFLINE");
  }
}