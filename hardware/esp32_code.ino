/*
 * Banana2Bio IoT — ESP32 Sensor & Safety Relay Node
 * ==================================================
 * Hardware setup:
 *   1. Analog pH sensor module       -> GPIO 34 (ADC1, 0–3.3V max! Use voltage divider if >3.3V)
 *   2. Analog TDS/EC sensor module   -> GPIO 35 (ADC1, 0–3.3V)
 *   3. 3-pin single-channel relay    -> IN: GPIO 18 (Bottling Safety Lock; VCC & GND per board spec)
 *      (Optional 2nd 3-pin relay for Dilution Pump -> set ENABLE_DILUTION_PUMP 1 on GPIO 17)
 *
 * Sends HTTP POST JSON every 5 minutes (real monitoring) to your PC over local Wi-Fi (Option A):
 *   POST http://<YOUR_PC_LAN_IP>:8000/api/sensor-data
 *   Payload: {"sample_id":"SAMPLE_01","device_id":"ESP32-BANANA-01","ph":5.42,"tds":640.5}
 *   (Server assigns its own local timestamp so IST/timezone never causes false "stale/offline" status!)
 *
 * Required Arduino IDE Library (ONLY ONE!):
 *   - ArduinoJson (by Benoit Blanchon, v6 or v7)
 *
 * Setup:
 *   1. Edit `config.h` in this folder with your 2.4 GHz Wi-Fi name, password, and PC LAN IP.
 *   2. Start `START_WINDOWS.bat` on your laptop/PC.
 *   3. Select Board: "ESP32 Dev Module" and click Upload.
 *   4. Open Serial Monitor at 115200 baud.
 *
 * Serial Monitor Commands:
 *   CAL   -> Prints live ADC raw value, voltage (V), pH, and TDS for easy buffer calibration
 *   NOW   -> Sends a sensor reading immediately (without waiting 5 minutes)
 *
 * IMPORTANT SAFETY & HONESTY NOTES:
 *   - ESP32 ADC pins are NOT 5V tolerant. Use a resistor voltage divider for 5V pH boards.
 *   - Relay stays LOCKED at boot, on sensor fault, or if Wi-Fi/backend is unreachable.
 *   - TDS/EC tracks total dissolved conductive ions — NOT exact NPK percentages.
 */

#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>

#include "config.h"

unsigned long lastSendMillis = 0;

void writeRelay(int pin, bool turnOn) {
  int level = RELAY_ACTIVE_HIGH ? (turnOn ? HIGH : LOW) : (turnOn ? LOW : HIGH);
  digitalWrite(pin, level);
}

void lockAllRelaysFailSafe() {
  writeRelay(BOTTLING_VALVE_PIN, false);
#if ENABLE_DILUTION_PUMP
  writeRelay(DILUTION_PUMP_PIN, false);
#endif
}

void connectWiFi() {
  if (WiFi.status() == WL_CONNECTED) return;

  Serial.print("Connecting to Wi-Fi: ");
  Serial.println(WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  int attempts = 0;
  while (WiFi.status() != WL_CONNECTED && attempts < 30) {
    delay(500);
    Serial.print(".");
    attempts++;
  }
  Serial.println();

  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("Wi-Fi connected! ESP32 IP: ");
    Serial.println(WiFi.localIP());
    Serial.print("Target API: ");
    Serial.println(API_ENDPOINT);
  } else {
    Serial.println("Wi-Fi failed. Check 2.4 GHz network name/password in config.h.");
  }
}

// Median-trimmed ADC voltage average (filters spikes in submerged fermentation jars)
float readStableVoltage(int pin, int &rawMedianOut) {
  const int N = 25;
  int buf[N];
  for (int i = 0; i < N; i++) {
    buf[i] = analogRead(pin);
    delay(15);
  }
  // Insertion sort (small array, fast and zero heap allocation)
  for (int i = 1; i < N; i++) {
    int key = buf[i];
    int j = i - 1;
    while (j >= 0 && buf[j] > key) {
      buf[j + 1] = buf[j];
      j--;
    }
    buf[j + 1] = key;
  }
  rawMedianOut = buf[N / 2];

  // Average middle 15 samples (trim lowest 5 and highest 5)
  long sum = 0;
  for (int i = 5; i < N - 5; i++) {
    sum += buf[i];
  }
  float avgRaw = (float)sum / (float)(N - 10);
  return (avgRaw * TDS_VREF) / TDS_ADC_RES;
}

float voltageToPH(float voltage, bool &valid) {
  float ph = (PH_SLOPE * voltage) + PH_OFFSET;
  if (isnan(ph) || ph < 0.0f || ph > 14.0f) {
    valid = false;
    return NAN;
  }
  valid = true;
  return ph;
}

float voltageToTDS(float voltage, bool &valid) {
  // Standard Gravity TDS cubic curve at 25 C reference (ppm, NaCl 0.5 factor)
  float tds = (133.42f * voltage * voltage * voltage
             - 255.86f * voltage * voltage
             + 857.39f * voltage) * 0.5f * TDS_CAL_FACTOR;
  if (isnan(tds) || tds < 0.0f || tds > 20000.0f) {
    valid = false;
    return NAN;
  }
  valid = true;
  return tds;
}

void applyFailSafeRelays(float ph, bool phValid, float tds, bool tdsValid, bool serverValveUnlocked) {
#if ENABLE_DILUTION_PUMP
  bool pumpOn = tdsValid && (tds > TDS_SAFE_HIGH_PPM);
  writeRelay(DILUTION_PUMP_PIN, pumpOn);
#endif

  // 3-pin relay (GPIO 18): unlocks ONLY when pH, TDS, AND backend QC checks ALL pass
  bool phOk = phValid && (ph >= PH_SAFE_LOW) && (ph <= PH_SAFE_HIGH);
  bool tdsOk = tdsValid && (tds >= 0.0f) && (tds <= TDS_SAFE_HIGH_PPM);
  bool valveUnlock = phOk && tdsOk && serverValveUnlocked;
  writeRelay(BOTTLING_VALVE_PIN, valveUnlock);

  Serial.printf("3-Pin Relay (GPIO %d) -> %s\n",
                BOTTLING_VALVE_PIN, valveUnlock ? "UNLOCKED (READY TO BOTTLE)" : "LOCKED (FAIL-SAFE)");
#if ENABLE_DILUTION_PUMP
  Serial.printf("Dilution Pump Relay (GPIO %d) -> %s\n",
                DILUTION_PUMP_PIN, pumpOn ? "ON" : "OFF");
#endif
}

void printCalibrationSnapshot() {
  int rawPh = 0, rawTds = 0;
  float vPh = readStableVoltage(PH_SENSOR_PIN, rawPh);
  float vTds = readStableVoltage(TDS_SENSOR_PIN, rawTds);
  bool phValid = false, tdsValid = false;
  float ph = voltageToPH(vPh, phValid);
  float tds = voltageToTDS(vTds, tdsValid);

  Serial.println("=== LIVE CALIBRATION SNAPSHOT ===");
  Serial.printf("pH  (GPIO %d): raw=%d | V=%.3f V | calc pH=%s\n",
                PH_SENSOR_PIN, rawPh, vPh, phValid ? String(ph, 2).c_str() : "OUT_OF_RANGE");
  Serial.printf("TDS (GPIO %d): raw=%d | V=%.3f V | calc TDS=%s ppm\n",
                TDS_SENSOR_PIN, rawTds, vTds, tdsValid ? String(tds, 1).c_str() : "OUT_OF_RANGE");
  Serial.println("Tip: Record V7 (pH 6.86/7.00 buffer) and V4 (pH 4.01 buffer), then update PH_SLOPE & PH_OFFSET in config.h.");
  Serial.println("=================================");
}

void sendReading() {
  connectWiFi();
  if (WiFi.status() != WL_CONNECTED) {
    applyFailSafeRelays(NAN, false, NAN, false, false);
    return;
  }

  int rawPh = 0, rawTds = 0;
  float vPh = readStableVoltage(PH_SENSOR_PIN, rawPh);
  float vTds = readStableVoltage(TDS_SENSOR_PIN, rawTds);
  bool phValid = false, tdsValid = false;
  float ph = voltageToPH(vPh, phValid);
  float tds = voltageToTDS(vTds, tdsValid);

  Serial.println("--- Sensor Reading ---");
  Serial.printf("pH: %s (%.3f V) | TDS: %s ppm (%.3f V)\n",
                phValid ? String(ph, 2).c_str() : "INVALID", vPh,
                tdsValid ? String(tds, 1).c_str() : "INVALID", vTds);

  if (!phValid && !tdsValid) {
    Serial.println("No valid pH/TDS readings; keeping relay LOCKED.");
    applyFailSafeRelays(NAN, false, NAN, false, false);
    return;
  }

#if ARDUINOJSON_VERSION_MAJOR >= 7
  JsonDocument doc;
#else
  StaticJsonDocument<256> doc;
#endif
  doc["sample_id"] = SAMPLE_ID;
  doc["device_id"] = DEVICE_ID;
  if (phValid)  doc["ph"]  = serialized(String(ph, 2));
  if (tdsValid) doc["tds"] = serialized(String(tds, 1));
  // Timestamp omitted intentionally so FastAPI assigns local PC time (matches IST dashboard status!)

  String jsonBody;
  serializeJson(doc, jsonBody);
  Serial.println("POST -> " + jsonBody);

  HTTPClient http;
  http.begin(API_ENDPOINT);
  http.addHeader("Content-Type", "application/json");
  if (strlen(SENSOR_API_KEY) > 0) {
    http.addHeader("X-API-Key", SENSOR_API_KEY);
  }
  http.setTimeout(10000);

  bool serverValveUnlocked = false;
  int httpCode = http.POST(jsonBody);
  if (httpCode > 0) {
    String respBody = http.getString();
    Serial.printf("HTTP %d response: %s\n", httpCode, respBody.c_str());
#if ARDUINOJSON_VERSION_MAJOR >= 7
    JsonDocument respDoc;
#else
    StaticJsonDocument<1024> respDoc;
#endif
    if (deserializeJson(respDoc, respBody) == DeserializationError::Ok) {
      serverValveUnlocked = respDoc["relay_outputs"]["bottling_valve_gpio18"]["is_unlocked"] | false;
    }
  } else {
    Serial.printf("HTTP POST failed (%d): %s\n", httpCode, http.errorToString(httpCode).c_str());
    Serial.println("Check: 1) START_WINDOWS.bat is running  2) PC LAN IP matches config.h  3) Same 2.4 GHz Wi-Fi  4) Firewall allows port 8000");
  }
  http.end();

  applyFailSafeRelays(ph, phValid, tds, tdsValid, serverValveUnlocked);
}

void handleSerialCommands() {
  if (!Serial.available()) return;
  String cmd = Serial.readStringUntil('\n');
  cmd.trim();
  cmd.toUpperCase();
  if (cmd == "CAL") {
    printCalibrationSnapshot();
  } else if (cmd == "NOW") {
    sendReading();
    lastSendMillis = millis();
  } else if (cmd.length() > 0) {
    Serial.println("Unknown command. Try: CAL or NOW");
  }
}

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("\nBanana2Bio IoT — ESP32 (pH + TDS + 3-Pin Relay) Starting");

  // Initialize relay output(s) in fail-safe LOCKED / OFF state BEFORE Wi-Fi
  pinMode(BOTTLING_VALVE_PIN, OUTPUT);
#if ENABLE_DILUTION_PUMP
  pinMode(DILUTION_PUMP_PIN, OUTPUT);
#endif
  lockAllRelaysFailSafe();

  analogReadResolution(12);
  connectWiFi();

  Serial.println("Commands: type CAL (live voltages) or NOW (send reading immediately)");
  sendReading();
  lastSendMillis = millis();
}

void loop() {
  handleSerialCommands();
  unsigned long now = millis();
  if (now - lastSendMillis >= SEND_INTERVAL_MS) {
    lastSendMillis = now;
    sendReading();
  }
  delay(200);
}
