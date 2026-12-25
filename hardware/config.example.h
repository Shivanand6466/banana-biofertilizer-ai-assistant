// Copy this file to `config.h` inside the same folder as `esp32_code.ino`.
// DO NOT commit `config.h` with real Wi-Fi passwords or API keys to Git!

#ifndef CONFIG_H
#define CONFIG_H

// --- Wi-Fi Credentials (ESP32 requires 2.4 GHz Wi-Fi) ---
#define WIFI_SSID       "YOUR_2_4GHZ_WIFI_NAME"
#define WIFI_PASSWORD   "YOUR_WIFI_PASSWORD"

// --- FastAPI Backend Endpoint (Option A: Same Wi-Fi PC/Laptop) ---
// Replace YOUR_PC_LAN_IP with your laptop's IPv4 address (shown by START_WINDOWS.bat or `ipconfig`).
// Example: "http://192.168.1.42:8000/api/sensor-data"
#define API_ENDPOINT    "http://YOUR_PC_LAN_IP:8000/api/sensor-data"

// Optional API key matching SENSOR_API_KEY in `.env` (leave "" if blank in .env)
#define SENSOR_API_KEY  ""

// --- Sample & Device Identification ---
// SAMPLE_01 = Batch M1-3 | SAMPLE_02 = Batch M4-6 | SAMPLE_03 = Batch M7-8 | SAMPLE_04 = Batch M9-10
#define SAMPLE_ID       "SAMPLE_01"
#define DEVICE_ID       "ESP32-BANANA-01"

// --- Real Monitoring Interval (milliseconds) ---
// 300000UL = 5 minutes (recommended for real 12-15 day submerged aqueous fermentation runs)
// You can also type NOW in Serial Monitor (115200 baud) anytime to send a reading immediately.
#define SEND_INTERVAL_MS 300000UL

// --- Sensor Pin Assignments (ADC1 pins recommended with Wi-Fi ON) ---
#define PH_SENSOR_PIN    34   // Analog pH module signal (USE A 0-3.3V VOLTAGE DIVIDER if >3.3V!)
#define TDS_SENSOR_PIN   35   // Analog TDS/EC module signal (0-3.3V)

// --- 3-Pin Single-Channel Relay Module (VCC, GND, IN) ---
#define BOTTLING_VALVE_PIN   18  // IN pin of your 3-pin relay (Bottling Safety Lock; fail-safe LOCKED at boot)
#define RELAY_ACTIVE_HIGH    1   // Set to 0 if your 3-pin relay turns ON when IN is LOW (inverted behavior)

// Optional second 3-pin relay for Water Dilution Pump (keep 0 when using only one 3-pin relay)
#define ENABLE_DILUTION_PUMP 0
#define DILUTION_PUMP_PIN    17

// --- Safety Thresholds (keep matched with Dashboard Settings) ---
#define PH_SAFE_LOW        3.8f
#define PH_SAFE_HIGH       8.0f
#define TDS_SAFE_HIGH_PPM  2500.0f

// --- Calibration Constants (UPDATE AFTER CALIBRATION USING `CAL` IN SERIAL MONITOR) ---
// Linear pH model: pH = PH_SLOPE * voltage + PH_OFFSET
#define PH_SLOPE         -5.70f
#define PH_OFFSET        21.34f

// TDS reference settings (25 C standard curve; check against 1413 uS/cm ≈ 707 ppm standard)
#define TDS_VREF         3.3f
#define TDS_ADC_RES      4095.0f
#define TDS_CAL_FACTOR   1.00f

#endif
