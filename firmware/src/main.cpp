#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <WiFiMulti.h>
#include <WiFiUdp.h>
#include <Preferences.h>
#include <WiFiClientSecure.h>
#include <PubSubClient.h>
#include <UniversalTelegramBot.h>
#include <ArduinoJson.h>
#include <Adafruit_HTS221.h>
#include <Adafruit_BMP280.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_NeoPixel.h>
#include <HTTPClient.h>
#include <WebServer.h>
#include <DNSServer.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "configs.h"

// I2C Pinout for ESP32-S2-Saola-1 / Cucumber
#define sdaPin 41
#define sclPin 40

// Network & Bot Clients
WiFiClient espClient;
PubSubClient mqttClient(espClient);

WiFiClientSecure secured_client;
UniversalTelegramBot bot(BOT_TOKEN, secured_client);

WiFiMulti* wifiMulti = nullptr;
Preferences prefs;

// Dynamic Server & Network State
String currentMqttServer = MQTT_SERVER;
int    currentMqttPort   = MQTT_PORT;
String currentRestHost   = REST_HOST;
int    currentRestPort   = REST_PORT;
String currentConnectedSsid = "";
String currentLocalIp       = "";
String currentNodeId        = NODE_ID;

SemaphoreHandle_t serverConfigMutex = NULL;
volatile bool serverConfigChanged = false;
volatile bool manualConnectInProgress = false;

// Web Configuration Portal State & Objects
WebServer* apServer = nullptr;
DNSServer* apDnsServer = nullptr;
volatile bool inConfigPortal = false;
volatile bool portalRequestTriggered = false;
volatile bool portalCredentialsSubmitted = false;
String portalNewSsid = "";
String portalNewPass = "";
String portalNewNodeId = "";
String portalLastError = "";
String portalLastAttemptedSsid = "";
String portalLastAttemptedNodeId = "";

struct ScannedNetwork {
  String ssid;
  int32_t rssi;
  uint8_t encryptionType;
};
std::vector<ScannedNetwork> portalScannedNetworks;

String escapeHtml(const String& str);
void handleCaptivePortalRedirect();

String getServerIp() {
  String ip;
  if (serverConfigMutex != NULL) xSemaphoreTake(serverConfigMutex, portMAX_DELAY);
  ip = currentRestHost;
  if (serverConfigMutex != NULL) xSemaphoreGive(serverConfigMutex);
  return ip;
}

String getCurrentNodeId() {
  String id;
  if (serverConfigMutex != NULL) xSemaphoreTake(serverConfigMutex, portMAX_DELAY);
  id = currentNodeId;
  if (serverConfigMutex != NULL) xSemaphoreGive(serverConfigMutex);
  return id;
}

void saveNodeId(const String& newId) {
  String trimmed = newId;
  trimmed.trim();
  int nid = trimmed.toInt();
  if (nid <= 0 || nid >= 1000) return;
  trimmed = String(nid);

  bool changed = false;
  if (serverConfigMutex != NULL) xSemaphoreTake(serverConfigMutex, portMAX_DELAY);
  if (currentNodeId != trimmed) {
    currentNodeId = trimmed;
    changed = true;
    serverConfigChanged = true;
  }
  if (serverConfigMutex != NULL) xSemaphoreGive(serverConfigMutex);

  if (prefs.begin("cn466", false)) {
    prefs.putString("node_id", trimmed);
    prefs.end();
    Serial.printf("[NVS] Saved Node ID '%s' to flash memory\n", trimmed.c_str());
  } else {
    Serial.println("[NVS] Failed to open Preferences namespace 'cn466' for Node ID");
  }

  if (changed && mqttClient.connected()) {
    Serial.println("[MQTT] Node ID changed. Disconnecting MQTT to reconnect with updated Client ID...");
    mqttClient.disconnect();
  }
}

// Sensor Objects
Adafruit_HTS221 hts;
Adafruit_BMP280 bmp;
bool hts_found = false;
bool bmp_found = false;

// -------------------------------------------------------------
// Sensor Data Structures & Synchronization
// -------------------------------------------------------------
struct SensorReading {
  float temperature;
  float humidity;
  float pressure;
  bool has_temperature;
  bool has_humidity;
  bool has_pressure;
  bool valid;
  unsigned long timestamp;
};

// Latest sensor snapshot. Owned by sensorMqttTask; the MQTT command handler
// also reads it, which is safe because that handler runs on the same task.
static SensorReading latestSensorReading;

// Cross-task communication flags
static volatile bool mqttIsConnected = false;
static volatile bool requestImmediateMqttPublish = false;

// FreeRTOS Task Handles
TaskHandle_t sensorTaskHandle = NULL;
TaskHandle_t telegramTaskHandle = NULL;

// Timers & Intervals
unsigned long lastMqttPublish = 0;
const unsigned long mqttInterval = 2000; // Publish MQTT every 2 seconds

unsigned long lastMqttRetry = 0;
const unsigned long mqttRetryInterval = 5000; // Retry MQTT every 5 seconds

unsigned long lastWifiRetry = 0;
const unsigned long wifiRetryInterval = 5000; // Check WiFi every 5 seconds

// Polling interval for Telegram Bot task (800ms to balance responsiveness and TLS stability)
const int botRequestDelay = 800;

// Maximum number of telegram messages to process in a single batch
#ifndef HANDLE_MESSAGES
#define HANDLE_MESSAGES 5
#endif

// Forward Declarations
bool discoverServer(bool force = false);
bool verifyServerAt(const String& host, int port = 5000, unsigned long timeoutMs = 800);
void applyDiscoveredServer(const String& ip);
String scanAvailableNetworks();
bool chooseAndConnectWifi(String target, String password, String& outMsg);
bool saveWifiNetwork(const String& ssid, const String& password);
void clearSavedWifiNetworks();
void resetWifiMulti();
String getKnownNetworksList();
bool runConfigPortal();
void scanNetworksForPortal();
void startApServer();
void stopApServer();
String getPortalHtml();
void handlePortalRoot();
void handlePortalSave();
void handlePortalRescan();
void handleSerialCli();
void processCliCommand(const String& raw);

bool isMqttConnected() {
  return mqttIsConnected;
}

void triggerMqttPublish() {
  requestImmediateMqttPublish = true;
}

// -------------------------------------------------------------
// Onboard WS2812 RGB LED (MQTT command channel + Serial CLI)
// -------------------------------------------------------------
// All physical NeoPixel writes happen on sensorMqttTask (the MQTT callback
// runs inside mqttClient.loop() on that task, and Serial CLI requests are
// queued via ledCmdPending and applied there too), so no locking is needed.
Adafruit_NeoPixel rgbLed(RGB_LED_COUNT, RGB_LED_PIN, NEO_GRB + NEO_KHZ800);

struct LedState {
  char color[12];      // "off", a named color, or "#rrggbb"
  uint8_t r, g, b;
  uint8_t brightness;  // NeoPixel brightness 0-255 (protocol default: 60)
  bool blink;          // 500 ms on/off, driven non-blockingly by ledTaskUpdate()
};

static LedState ledState = { "off", 0, 0, 0, 60, false };
static bool ledBlinkLit = false;
static unsigned long lastBlinkToggleMs = 0;

// Pending LED change queued from the Arduino loop task (Serial CLI).
static volatile bool ledCmdPending = false;
static char     pendingLedColor[12] = "off";
static uint8_t  pendingLedR = 0, pendingLedG = 0, pendingLedB = 0;
static uint8_t  pendingLedBrightness = 60;
static bool     pendingLedBlink = false;

// Parse a color token (red/green/blue/yellow/orange/purple/cyan/white/pink,
// "off", or "#rrggbb") into RGB components plus a canonical name.
static bool parseLedColor(const String& name, uint8_t* r, uint8_t* g, uint8_t* b, char* canonical) {
  String c = name;
  c.trim();
  c.toLowerCase();
  struct NamedColor { const char* name; uint8_t r, g, b; };
  static const NamedColor kLedColors[] = {
    {"red", 255, 0, 0}, {"green", 0, 255, 0}, {"blue", 0, 0, 255},
    {"yellow", 255, 255, 0}, {"orange", 255, 165, 0}, {"purple", 128, 0, 128},
    {"cyan", 0, 255, 255}, {"white", 255, 255, 255}, {"pink", 255, 105, 180},
    {"off", 0, 0, 0},
  };
  for (size_t i = 0; i < sizeof(kLedColors) / sizeof(kLedColors[0]); i++) {
    if (c == kLedColors[i].name) {
      *r = kLedColors[i].r;
      *g = kLedColors[i].g;
      *b = kLedColors[i].b;
      strncpy(canonical, kLedColors[i].name, 11);
      canonical[11] = '\0';
      return true;
    }
  }
  if (c.length() == 7 && c.charAt(0) == '#') {
    char* endPtr = NULL;
    long v = strtol(c.c_str() + 1, &endPtr, 16);
    if (endPtr != NULL && *endPtr == '\0') {
      *r = (uint8_t)((v >> 16) & 0xFF);
      *g = (uint8_t)((v >> 8) & 0xFF);
      *b = (uint8_t)(v & 0xFF);
      strncpy(canonical, c.c_str(), 11);
      canonical[11] = '\0';
      return true;
    }
  }
  return false;
}

// Push the current logical state to the physical pixel.
static void ledWritePixel(bool lit) {
  if (lit) {
    rgbLed.setBrightness(ledState.brightness);
    rgbLed.setPixelColor(0, rgbLed.Color(ledState.r, ledState.g, ledState.b));
  } else {
    rgbLed.setPixelColor(0, 0);
  }
  rgbLed.show();
}

// Apply a validated color/mode/brightness right now (sensorMqttTask or setup()).
static void ledApplyState(uint8_t r, uint8_t g, uint8_t b, bool blink,
                          uint8_t brightness, const char* canonical) {
  strncpy(ledState.color, canonical, sizeof(ledState.color) - 1);
  ledState.color[sizeof(ledState.color) - 1] = '\0';
  ledState.r = r;
  ledState.g = g;
  ledState.b = b;
  ledState.brightness = brightness;
  ledState.blink = blink && strcmp(ledState.color, "off") != 0;
  ledBlinkLit = true;
  lastBlinkToggleMs = millis();
  ledWritePixel(true); // an "off" color has r=g=b=0, so this writes black
}

static const char* ledModeName() {
  return ledState.blink ? "blink" : "solid";
}

// Queue a validated LED change to be applied on sensorMqttTask
// (used by the Serial CLI, which runs on the Arduino loop task).
static void ledQueueCommand(uint8_t r, uint8_t g, uint8_t b, bool blink,
                            uint8_t brightness, const char* canonical) {
  strncpy(pendingLedColor, canonical, sizeof(pendingLedColor) - 1);
  pendingLedColor[sizeof(pendingLedColor) - 1] = '\0';
  pendingLedR = r;
  pendingLedG = g;
  pendingLedB = b;
  pendingLedBrightness = brightness;
  pendingLedBlink = blink;
  ledCmdPending = true;
}

// Non-blocking LED driver: drains pending commands and toggles blink every
// 500 ms. Called each ~50 ms iteration of sensorMqttTask.
static void ledTaskUpdate() {
  if (ledCmdPending) {
    ledCmdPending = false;
    ledApplyState(pendingLedR, pendingLedG, pendingLedB, pendingLedBlink,
                  pendingLedBrightness, pendingLedColor);
  }
  if (!ledState.blink) return;
  unsigned long now = millis();
  if (now - lastBlinkToggleMs >= 500) {
    lastBlinkToggleMs = now;
    ledBlinkLit = !ledBlinkLit;
    ledWritePixel(ledBlinkLit);
  }
}

static void setup_led() {
  rgbLed.begin();
  rgbLed.clear();
  rgbLed.show();
}

// -------------------------------------------------------------
// Persistent Storage (Preferences / NVS)
// -------------------------------------------------------------
void loadSavedConfig() {
  if (!prefs.begin("cn466", false)) {
    Serial.println("[NVS] Warning: Failed to open Preferences namespace 'cn466'");
    return;
  }

  // 1. Load saved server IP if present
  String savedIp = prefs.getString("srv_ip", "");
  if (savedIp.length() > 0) {
    if (serverConfigMutex != NULL) xSemaphoreTake(serverConfigMutex, portMAX_DELAY);
    currentMqttServer = savedIp;
    currentRestHost = savedIp;
    if (serverConfigMutex != NULL) xSemaphoreGive(serverConfigMutex);
    Serial.printf("[NVS] Loaded remembered Server IP: %s\n", savedIp.c_str());
  } else {
    if (serverConfigMutex != NULL) xSemaphoreTake(serverConfigMutex, portMAX_DELAY);
    currentMqttServer = MQTT_SERVER;
    currentRestHost = REST_HOST;
    if (serverConfigMutex != NULL) xSemaphoreGive(serverConfigMutex);
  }

  // 2. Load custom Wi-Fi networks saved by user
  uint8_t count = prefs.getUChar("w_cnt", 0);
  Serial.printf("[NVS] Found %d saved Wi-Fi network(s) in flash\n", count);
  for (uint8_t i = 0; i < count && i < 10; i++) {
    String sKey = "ws_" + String(i);
    String pKey = "wp_" + String(i);
    String s = prefs.getString(sKey.c_str(), "");
    String p = prefs.getString(pKey.c_str(), "");
    if (s.length() > 0 && wifiMulti != nullptr) {
      wifiMulti->addAP(s.c_str(), p.length() > 0 ? p.c_str() : NULL);
      Serial.printf("[NVS] Registered saved Wi-Fi: %s\n", s.c_str());
    }
  }

  // 3. Load saved Node ID if present, otherwise default to NODE_ID from configs.h ("1")
  String savedNode = prefs.getString("node_id", "");
  if (savedNode.length() > 0) {
    if (serverConfigMutex != NULL) xSemaphoreTake(serverConfigMutex, portMAX_DELAY);
    currentNodeId = savedNode;
    if (serverConfigMutex != NULL) xSemaphoreGive(serverConfigMutex);
    Serial.printf("[NVS] Loaded remembered Node ID: %s\n", savedNode.c_str());
  } else {
    if (serverConfigMutex != NULL) xSemaphoreTake(serverConfigMutex, portMAX_DELAY);
    currentNodeId = NODE_ID;
    if (serverConfigMutex != NULL) xSemaphoreGive(serverConfigMutex);
    Serial.printf("[NVS] Using default Node ID from configs.h: %s\n", NODE_ID);
  }
  prefs.end();
}

void resetWifiMulti() {
  if (wifiMulti != nullptr) {
    delete wifiMulti;
  }
  wifiMulti = new WiFiMulti();

  // Register built-in networks from configs.h
  for (size_t i = 0; i < KNOWN_WIFI_NETWORKS_COUNT; i++) {
    wifiMulti->addAP(KNOWN_WIFI_NETWORKS[i].ssid, KNOWN_WIFI_NETWORKS[i].password);
    Serial.printf("[WiFi] Registered built-in AP: %s\n", KNOWN_WIFI_NETWORKS[i].ssid);
  }

  // Backwards compatibility fallback if not already in list
  bool defaultInList = false;
  for (size_t i = 0; i < KNOWN_WIFI_NETWORKS_COUNT; i++) {
    if (strcmp(KNOWN_WIFI_NETWORKS[i].ssid, WIFI_SSID) == 0) {
      defaultInList = true;
      break;
    }
  }
  if (!defaultInList && strlen(WIFI_SSID) > 0) {
    wifiMulti->addAP(WIFI_SSID, WIFI_PASSWORD);
  }

  // Load custom networks from NVS flash
  loadSavedConfig();
}

void saveServerIp(const String& ip) {
  if (ip.length() == 0 || ip == "0.0.0.0") return;
  if (prefs.begin("cn466", false)) {
    prefs.putString("srv_ip", ip);
    prefs.end();
    Serial.printf("[NVS] Saved Server IP to flash: %s\n", ip.c_str());
  }
}

bool saveWifiNetwork(const String& ssid, const String& password) {
  if (ssid.length() == 0) return false;
  if (!prefs.begin("cn466", false)) return false;

  uint8_t count = prefs.getUChar("w_cnt", 0);
  int existingIdx = -1;

  // Check if SSID already exists in NVS
  for (uint8_t i = 0; i < count && i < 10; i++) {
    String sKey = "ws_" + String(i);
    if (prefs.getString(sKey.c_str(), "") == ssid) {
      existingIdx = i;
      break;
    }
  }

  if (existingIdx >= 0) {
    // Update password for existing SSID
    String pKey = "wp_" + String(existingIdx);
    prefs.putString(pKey.c_str(), password);
    Serial.printf("[NVS] Updated credentials for existing network: %s\n", ssid.c_str());
  } else {
    // Add new network
    uint8_t targetIdx = (count < 10) ? count : 0; // Wrap around if full
    String sKey = "ws_" + String(targetIdx);
    String pKey = "wp_" + String(targetIdx);
    prefs.putString(sKey.c_str(), ssid);
    prefs.putString(pKey.c_str(), password);
    if (count < 10) {
      prefs.putUChar("w_cnt", count + 1);
    }
    Serial.printf("[NVS] Saved new network to flash: %s (slot %d)\n", ssid.c_str(), targetIdx);
  }
  prefs.end();

  // Register with active WiFiMulti instance
  if (wifiMulti != nullptr) {
    wifiMulti->addAP(ssid.c_str(), password.length() > 0 ? password.c_str() : NULL);
  }
  return true;
}

void clearSavedWifiNetworks() {
  if (prefs.begin("cn466", false)) {
    uint8_t count = prefs.getUChar("w_cnt", 0);
    for (uint8_t i = 0; i < count && i < 10; i++) {
      prefs.remove(("ws_" + String(i)).c_str());
      prefs.remove(("wp_" + String(i)).c_str());
    }
    prefs.putUChar("w_cnt", 0);
    prefs.end();
    Serial.println("[NVS] Cleared all custom saved Wi-Fi networks from flash.");
  }
  // Reset WiFiMulti in RAM so cleared networks are genuinely removed
  resetWifiMulti();
}

String getKnownNetworksList() {
  String out = "📋 *Configured Wi-Fi Networks:*\n";
  out += "*Built-in:*\n";
  for (size_t i = 0; i < KNOWN_WIFI_NETWORKS_COUNT; i++) {
    out += "• `" + String(KNOWN_WIFI_NETWORKS[i].ssid) + "`\n";
  }

  if (prefs.begin("cn466", true)) {
    uint8_t count = prefs.getUChar("w_cnt", 0);
    if (count > 0) {
      out += "\n*Remembered in Flash (NVS):*\n";
      for (uint8_t i = 0; i < count && i < 10; i++) {
        String s = prefs.getString(("ws_" + String(i)).c_str(), "");
        if (s.length() > 0) {
          out += "• `" + s + "`\n";
        }
      }
    }
    prefs.end();
  }
  return out;
}

// -------------------------------------------------------------
// Wi-Fi Scanning, Selection & Connection
// -------------------------------------------------------------
String escapeHtml(const String& str) {
  String out = "";
  out.reserve(str.length() + 16);
  for (unsigned int i = 0; i < str.length(); i++) {
    char c = str[i];
    switch (c) {
      case '&':  out += "&amp;"; break;
      case '<':  out += "&lt;"; break;
      case '>':  out += "&gt;"; break;
      case '"':  out += "&quot;"; break;
      case '\'': out += "&#39;"; break;
      default:   out += c; break;
    }
  }
  return out;
}

void scanNetworksForPortal() {
  portalScannedNetworks.clear();
  Serial.println("[WiFi] Scanning surrounding networks...");
  int n = WiFi.scanNetworks(false, false);
  Serial.printf("[WiFi] Found %d networks in raw scan\n", n);
  if (n > 0) {
    std::vector<ScannedNetwork> uniqueNets;
    for (int i = 0; i < n; i++) {
      String s = WiFi.SSID(i);
      s.trim();
      if (s.length() == 0) continue;
      int32_t r = WiFi.RSSI(i);
      uint8_t enc = WiFi.encryptionType(i);

      bool found = false;
      for (auto& item : uniqueNets) {
        if (item.ssid == s) {
          found = true;
          if (r > item.rssi) {
            item.rssi = r;
            item.encryptionType = enc;
          }
          break;
        }
      }
      if (!found) {
        ScannedNetwork net;
        net.ssid = s;
        net.rssi = r;
        net.encryptionType = enc;
        uniqueNets.push_back(net);
      }
    }

    // Sort by signal strength descending (strongest networks first)
    std::sort(uniqueNets.begin(), uniqueNets.end(), [](const ScannedNetwork& a, const ScannedNetwork& b) {
      return a.rssi > b.rssi;
    });

    portalScannedNetworks = uniqueNets;
  }
  WiFi.scanDelete();
  Serial.printf("[WiFi] Retained %d unique networks\n", (int)portalScannedNetworks.size());
}

String scanAvailableNetworks() {
  scanNetworksForPortal();

  if (portalScannedNetworks.empty()) {
    return "No Wi-Fi networks found in range.";
  }

  String res = "📡 Surrounding Wi-Fi Networks (" + String(portalScannedNetworks.size()) + " found):\n";
  int maxList = (portalScannedNetworks.size() > 15) ? 15 : portalScannedNetworks.size();
  for (int i = 0; i < maxList; ++i) {
    String enc = "";
    switch (portalScannedNetworks[i].encryptionType) {
      case WIFI_AUTH_OPEN: enc = "Open"; break;
      case WIFI_AUTH_WEP: enc = "WEP"; break;
      case WIFI_AUTH_WPA_PSK: enc = "WPA"; break;
      case WIFI_AUTH_WPA2_PSK: enc = "WPA2"; break;
      case WIFI_AUTH_WPA_WPA2_PSK: enc = "WPA/WPA2"; break;
      case WIFI_AUTH_WPA2_ENTERPRISE: enc = "Enterprise"; break;
      case WIFI_AUTH_WPA3_PSK: enc = "WPA3"; break;
      default: enc = "Secured"; break;
    }
    res += String(i + 1) + ". `" + portalScannedNetworks[i].ssid + "` (" + String(portalScannedNetworks[i].rssi) + " dBm, " + enc + ")\n";
  }
  res += "\n💡 To connect: Use Setup Hotspot Web Portal (192.168.4.1) or Serial: CONNECT_WIFI:<num|ssid>[,password]";
  return res;
}

bool chooseAndConnectWifi(String target, String password, String& outMsg) {
  target.trim();
  password.trim();

  String targetSsid = target;
  bool isNumber = true;
  for (unsigned int i = 0; i < target.length(); i++) {
    if (!isDigit(target[i])) { isNumber = false; break; }
  }

  if (isNumber && target.length() > 0) {
    int idx = target.toInt();
    if (idx >= 1 && idx <= (int)portalScannedNetworks.size()) {
      targetSsid = portalScannedNetworks[idx - 1].ssid;
    } else {
      outMsg = "⚠️ Invalid network index " + target + ". Run SCAN_WIFI first.";
      return false;
    }
  }

  if (targetSsid.length() == 0) {
    outMsg = "⚠️ SSID cannot be empty.";
    return false;
  }

  Serial.printf("[WiFi] User connecting to network: '%s'...\n", targetSsid.c_str());

  manualConnectInProgress = true;
  WiFi.disconnect(false, false);
  delay(100);
  WiFi.mode(WIFI_STA);

  if (password.length() > 0) {
    WiFi.begin(targetSsid.c_str(), password.c_str());
  } else {
    WiFi.begin(targetSsid.c_str());
  }

  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && (millis() - start < 12000)) {
    delay(300);
    Serial.print(".");
  }
  manualConnectInProgress = false;

  if (WiFi.status() == WL_CONNECTED) {
    currentConnectedSsid = WiFi.SSID();
    currentLocalIp = WiFi.localIP().toString();
    Serial.printf("\n[WiFi] Connected successfully to '%s' (IP: %s)!\n",
                  currentConnectedSsid.c_str(), currentLocalIp.c_str());

    // If portal was active, shut it down cleanly
    if (inConfigPortal) {
      stopApServer();
      inConfigPortal = false;
      portalLastError = "";
      portalLastAttemptedSsid = "";
    }

    // Save to persistent flash memory (NVS)
    saveWifiNetwork(targetSsid, password);

    // Register with active WiFiMulti instance so future boots auto-connect
    if (wifiMulti != nullptr) {
      wifiMulti->addAP(targetSsid.c_str(), password.length() > 0 ? password.c_str() : NULL);
    }

    // Discover server on the new network immediately
    bool srvFound = discoverServer(true);

    outMsg = "✅ *Connected to Wi-Fi!*\n";
    outMsg += "• SSID: `" + currentConnectedSsid + "`\n";
    outMsg += "• Board IP: `" + currentLocalIp + "`\n";
    outMsg += "• Signal RSSI: `" + String(WiFi.RSSI()) + " dBm`\n";
    outMsg += "• Server IPv4: `" + getServerIp() + "` (" + (srvFound ? "Discovered ✅" : "Fallback") + ")\n";
    outMsg += "Saved to non-volatile flash (NVS). Board will automatically connect here when in range.";
    return true;
  } else {
    Serial.printf("\n[WiFi] Failed to connect to '%s' (Status: %d)\n", targetSsid.c_str(), WiFi.status());
    outMsg = "❌ Failed to connect to `" + targetSsid + "` (Status code: " + String(WiFi.status()) + ").\n";
    outMsg += "Please verify the password or signal strength and try again.";
    return false;
  }
}

// -------------------------------------------------------------
// Wi-Fi Hotspot (AP Mode) Web Configuration Portal
// -------------------------------------------------------------
String getApSsid() {
  String mac = WiFi.macAddress();
  mac.replace(":", "");
  mac.toUpperCase();
  String macSuffix = (mac.length() >= 4) ? mac.substring(mac.length() - 4) : "ESP";
  return String(AP_SSID) + "-" + macSuffix;
}

String getPortalHtml() {
  String apSsidName = getApSsid();
  String escApSsid = escapeHtml(apSsidName);

  String netListHtml = "";
  if (portalScannedNetworks.empty()) {
    netListHtml = "<div style='padding:16px; color:#94a3b8; text-align:center;'>No networks found. Click Rescan below.</div>";
  } else {
    for (size_t i = 0; i < portalScannedNetworks.size() && i < 25; i++) {
      const auto& net = portalScannedNetworks[i];
      String enc = (net.encryptionType == WIFI_AUTH_OPEN) ? "Open" : "Secured";
      int rssi = net.rssi;
      int pct = (rssi <= -100) ? 0 : ((rssi >= -50) ? 100 : (2 * (rssi + 100)));
      String escSsid = escapeHtml(net.ssid);

      netListHtml += "<div class='wifi-item' data-ssid=\"" + escSsid + "\">";
      netListHtml += "<span class='wifi-name'>" + escSsid + "</span>";
      netListHtml += "<div class='wifi-meta'>";
      netListHtml += "<span class='rssi-pill'>" + String(pct) + "%</span>";
      netListHtml += "<span>" + enc + "</span>";
      netListHtml += "</div></div>";
    }
  }

  String errorBanner = "";
  if (portalLastError.length() > 0) {
    errorBanner = "<div class='alert-error'>" + escapeHtml(portalLastError) + "</div>";
  }

  String prefillSsid = escapeHtml(portalLastAttemptedSsid);
  String prefillNode = escapeHtml(portalLastAttemptedNodeId.length() > 0 ? portalLastAttemptedNodeId : getCurrentNodeId());
  String mac = WiFi.macAddress();

  String html = R"rawliteral(<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>)rawliteral" + escApSsid + R"rawliteral( Wi-Fi Setup</title>
<style>
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  background: #0f172a;
  color: #f1f5f9;
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 16px;
}
.card {
  background: #1e293b;
  border: 1px solid #334155;
  border-radius: 16px;
  padding: 24px;
  width: 100%;
  max-width: 420px;
  box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.4);
}
.header { text-align: center; margin-bottom: 20px; }
.header .icon { font-size: 36px; margin-bottom: 6px; }
.header h1 { font-size: 20px; font-weight: 700; color: #34d399; }
.header p { font-size: 13px; color: #94a3b8; margin-top: 4px; }
.alert-error {
  background: rgba(239, 68, 68, 0.15);
  border: 1px solid #ef4444;
  color: #fca5a5;
  border-radius: 8px;
  padding: 12px;
  font-size: 13px;
  margin-bottom: 16px;
  line-height: 1.4;
}
.section-title {
  font-size: 12px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  color: #94a3b8;
  margin-bottom: 8px;
}
.wifi-list {
  max-height: 200px;
  overflow-y: auto;
  border: 1px solid #334155;
  border-radius: 8px;
  background: #0f172a;
  margin-bottom: 16px;
}
.wifi-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 12px;
  border-bottom: 1px solid #1e293b;
  cursor: pointer;
  transition: background 0.15s ease;
}
.wifi-item:last-child { border-bottom: none; }
.wifi-item:hover { background: #1e293b; }
.wifi-name {
  font-size: 14px;
  font-weight: 500;
  color: #f8fafc;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  margin-right: 8px;
}
.wifi-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: #94a3b8;
  white-space: nowrap;
}
.rssi-pill {
  background: #334155;
  padding: 2px 6px;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 600;
  color: #38bdf8;
}
.form-group { margin-bottom: 14px; }
label { display: block; font-size: 12px; font-weight: 500; color: #cbd5e1; margin-bottom: 6px; }
input[type="text"], input[type="password"], input[type="number"] {
  width: 100%;
  padding: 10px 12px;
  background: #0f172a;
  border: 1px solid #334155;
  border-radius: 8px;
  color: #f8fafc;
  font-size: 14px;
  outline: none;
}
input[type="text"]:focus, input[type="password"]:focus, input[type="number"]:focus {
  border-color: #10b981;
}
.pass-container { position: relative; }
.toggle-pass {
  position: absolute;
  right: 8px;
  top: 50%;
  transform: translateY(-50%);
  background: #334155;
  border: none;
  border-radius: 4px;
  color: #cbd5e1;
  cursor: pointer;
  font-size: 11px;
  padding: 4px 8px;
}
.btn {
  width: 100%;
  padding: 12px;
  border: none;
  border-radius: 8px;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
  text-align: center;
  display: block;
  text-decoration: none;
}
.btn-primary {
  background: #059669;
  color: #ffffff;
  margin-top: 6px;
}
.btn-primary:hover { background: #047857; }
.btn-secondary {
  background: transparent;
  color: #94a3b8;
  border: 1px solid #334155;
  margin-top: 8px;
  padding: 8px;
  font-size: 13px;
}
.btn-secondary:hover { background: #334155; color: #f8fafc; }
.footer { margin-top: 16px; font-size: 11px; color: #64748b; text-align: center; line-height: 1.5; }
</style>
</head>
<body>
<div class="card">
  <div class="header">
    <div class="icon">🥒</div>
    <h1>)rawliteral" + escApSsid + R"rawliteral(</h1>
    <p>Configure Wi-Fi connection and Board Node ID</p>
  </div>
)rawliteral" + errorBanner + R"rawliteral(
  <div class="section-title">Detected Wi-Fi Networks</div>
  <div class="wifi-list">
)rawliteral" + netListHtml + R"rawliteral(
  </div>
  <form method="POST" action="/save">
    <div class="form-group">
      <label for="ssid">Selected Network (SSID)</label>
      <input type="text" id="ssid" name="ssid" value=")rawliteral" + prefillSsid + R"rawliteral(" required placeholder="Click a network above or type SSID">
    </div>
    <div class="form-group">
      <label for="password">Password</label>
      <div class="pass-container">
        <input type="password" id="password" name="password" placeholder="Leave blank if open">
        <button type="button" class="toggle-pass" onclick="togglePass()">Show</button>
      </div>
    </div>
    <div class="form-group">
      <label for="node_id">Board Node ID (e.g. 1, 2, 3)</label>
      <input type="number" id="node_id" name="node_id" min="1" max="999" value=")rawliteral" + prefillNode + R"rawliteral(" required placeholder="Default: 1">
    </div>
    <button type="submit" class="btn btn-primary">Save & Connect</button>
    <a href="/rescan" class="btn btn-secondary">🔄 Rescan Networks</a>
  </form>
  <div class="footer">
    ESP32-S2 Saola • MAC: )rawliteral" + mac + R"rawliteral(<br>Portal IP: 192.168.4.1
  </div>
</div>
<script>
document.querySelectorAll('.wifi-item').forEach(function(el) {
  el.addEventListener('click', function() {
    var s = this.getAttribute('data-ssid');
    if (s) {
      document.getElementById('ssid').value = s;
      document.getElementById('password').focus();
    }
  });
});
function togglePass() {
  var p = document.getElementById('password');
  var b = event.target;
  if (p.type === 'password') { p.type = 'text'; b.innerText = 'Hide'; }
  else { p.type = 'password'; b.innerText = 'Show'; }
}
</script>
</body></html>)rawliteral";
  return html;
}

void handlePortalRoot() {
  if (apServer == nullptr) return;
  apServer->sendHeader("Cache-Control", "no-cache, no-store, must-revalidate");
  apServer->sendHeader("Pragma", "no-cache");
  apServer->sendHeader("Expires", "-1");
  apServer->send(200, "text/html", getPortalHtml());
}

void handlePortalSave() {
  if (apServer == nullptr) return;
  if (!apServer->hasArg("ssid")) {
    apServer->send(400, "text/plain", "Missing SSID parameter.");
    return;
  }

  String ssid = apServer->arg("ssid");
  String pass = apServer->hasArg("password") ? apServer->arg("password") : "";
  String nodeId = apServer->hasArg("node_id") ? apServer->arg("node_id") : "";
  ssid.trim();
  nodeId.trim();
  // Note: We do NOT trim password: IEEE 802.11 allows valid leading/trailing spaces in WPA passphrases

  if (ssid.length() == 0) {
    apServer->send(400, "text/plain", "SSID cannot be empty.");
    return;
  }

  portalNewSsid = ssid;
  portalNewPass = pass;
  if (nodeId.length() > 0) {
    int nid = nodeId.toInt();
    if (nid > 0 && nid < 1000) {
      portalNewNodeId = String(nid);
      saveNodeId(portalNewNodeId);
    }
  }
  portalCredentialsSubmitted = true;

  String escSsid = escapeHtml(ssid);
  String escNode = escapeHtml(getCurrentNodeId());
  String respHtml = R"rawliteral(<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Connecting...</title>
<style>
body {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  background: #0f172a; color: #f1f5f9;
  min-height: 100vh; display: flex; align-items: center; justify-content: center; padding: 20px;
}
.card {
  background: #1e293b; border: 1px solid #334155; border-radius: 16px;
  padding: 30px; text-align: center; max-width: 400px; width: 100%;
}
h2 { color: #34d399; margin-bottom: 12px; font-size: 20px; }
p { font-size: 14px; color: #cbd5e1; line-height: 1.5; margin-bottom: 8px; }
.sub { font-size: 12px; color: #94a3b8; }
.spinner {
  border: 4px solid #334155; border-top: 4px solid #10b981; border-radius: 50%;
  width: 40px; height: 40px; animation: spin 1s linear infinite; margin: 20px auto;
}
@keyframes spin { 0% { transform: rotate(0deg); } 100% { transform: rotate(360deg); } }
</style>
</head>
<body>
<div class="card">
  <h2>Credentials Saved!</h2>
  <div class="spinner"></div>
  <p>Connecting to <strong>)rawliteral" + escSsid + R"rawliteral(</strong>...</p>
  <p class="sub">Node ID configured: <strong>)rawliteral" + escNode + R"rawliteral(</strong></p>
  <p class="sub">The setup hotspot is now shutting down.<br>Please reconnect your device to <strong>)rawliteral" + escSsid + R"rawliteral(</strong> or your regular network.</p>
</div>
</body></html>)rawliteral";

  apServer->sendHeader("Cache-Control", "no-cache, no-store, must-revalidate");
  apServer->send(200, "text/html", respHtml);
}

void handlePortalRescan() {
  if (apServer == nullptr) return;
  scanNetworksForPortal();
  apServer->sendHeader("Location", "http://192.168.4.1/", true);
  apServer->send(302, "text/plain", "");
}

void handleCaptivePortalRedirect() {
  if (apServer == nullptr) return;
  String host = apServer->hostHeader();
  if (host.length() > 0 && host.indexOf("192.168.4.1") == -1) {
    apServer->sendHeader("Location", "http://192.168.4.1/", true);
    apServer->send(302, "text/plain", "");
    return;
  }
  handlePortalRoot();
}

void startApServer() {
  if (apServer != nullptr || apDnsServer != nullptr) {
    stopApServer();
  }

  String apSsid = getApSsid();
  Serial.printf("\n[AP Portal] Starting Access Point: %s (IP: 192.168.4.1)...\n", apSsid.c_str());

  if (portalScannedNetworks.empty()) {
    scanNetworksForPortal();
  }

  WiFi.disconnect(false, false);
  delay(100);
  WiFi.mode(WIFI_AP_STA);

  IPAddress apIP(192, 168, 4, 1);
  IPAddress apNetmask(255, 255, 255, 0);
  WiFi.softAPConfig(apIP, apIP, apNetmask);
  WiFi.softAP(apSsid.c_str(), (strlen(AP_PASSWORD) > 0) ? AP_PASSWORD : NULL);
  delay(200);

  Serial.printf("[AP Portal] Hotspot active! SSID: %s | IP: %s\n",
                apSsid.c_str(), WiFi.softAPIP().toString().c_str());

  if (apDnsServer == nullptr) {
    apDnsServer = new DNSServer();
  }
  apDnsServer->setErrorReplyCode(DNSReplyCode::NoError);
  apDnsServer->start(53, "*", apIP);

  if (apServer == nullptr) {
    apServer = new WebServer(80);
  }

  apServer->on("/", HTTP_GET, handlePortalRoot);
  apServer->on("/save", HTTP_POST, handlePortalSave);
  apServer->on("/rescan", HTTP_GET, handlePortalRescan);

  // Captive portal probes for Android, iOS, Windows, Chrome
  apServer->on("/generate_204", HTTP_GET, handleCaptivePortalRedirect);
  apServer->on("/gen_204", HTTP_GET, handleCaptivePortalRedirect);
  apServer->on("/hotspot-detect.html", HTTP_GET, handleCaptivePortalRedirect);
  apServer->on("/canonical.html", HTTP_GET, handleCaptivePortalRedirect);
  apServer->on("/connecttest.txt", HTTP_GET, handleCaptivePortalRedirect);
  apServer->on("/ncsi.txt", HTTP_GET, handleCaptivePortalRedirect);
  apServer->on("/redirect", HTTP_GET, handleCaptivePortalRedirect);

  apServer->onNotFound([]() {
    if (apServer != nullptr) {
      apServer->sendHeader("Location", "http://192.168.4.1/", true);
      apServer->send(302, "text/plain", "");
    }
  });

  apServer->begin();
  Serial.println("[AP Portal] WebServer & DNS Captive Portal started successfully.");
}

void stopApServer() {
  if (apServer != nullptr) {
    apServer->stop();
    delete apServer;
    apServer = nullptr;
  }
  if (apDnsServer != nullptr) {
    apDnsServer->stop();
    delete apDnsServer;
    apDnsServer = nullptr;
  }
  WiFi.softAPdisconnect(true);
  delay(100);
  Serial.println("[AP Portal] Setup Hotspot stopped.");
}

bool runConfigPortal() {
  if (inConfigPortal) {
    Serial.println("[AP Portal] Wi-Fi Hotspot Web Portal is already active!");
    return false;
  }

  inConfigPortal = true;
  portalCredentialsSubmitted = false;
  startApServer();

  String apSsid = getApSsid();
  Serial.println("==========================================================");
  Serial.printf("  Cucumber Wi-Fi Setup Hotspot is ACTIVE: %s\n", apSsid.c_str());
  Serial.printf("  1. Connect your phone/laptop Wi-Fi to: %s\n", apSsid.c_str());
  Serial.println("  2. Open browser to: http://192.168.4.1 (or wait for Captive Portal)");
  Serial.println("  3. Select your Wi-Fi network, enter password, and click Save");
  Serial.println("==========================================================");

  while (inConfigPortal) {
    if (apDnsServer != nullptr) {
      apDnsServer->processNextRequest();
    }
    if (apServer != nullptr) {
      apServer->handleClient();
    }

    handleSerialCli();

    // Check if Wi-Fi connected via CLI command while portal is active
    if (WiFi.status() == WL_CONNECTED && !portalCredentialsSubmitted) {
      Serial.println("[AP Portal] Wi-Fi connected via CLI. Exiting setup portal.");
      stopApServer();
      inConfigPortal = false;
      portalLastError = "";
      portalLastAttemptedSsid = "";
      portalLastAttemptedNodeId = "";
      portalNewNodeId = "";
      return true;
    }

    if (portalCredentialsSubmitted) {
      Serial.printf("[AP Portal] Credentials received for '%s' (Node ID: %s). Preparing connection...\n",
                    portalNewSsid.c_str(), portalNewNodeId.length() > 0 ? portalNewNodeId.c_str() : getCurrentNodeId().c_str());

      // Service client to allow HTTP response to fully flush before stopping server
      unsigned long flushStart = millis();
      while (millis() - flushStart < 1500) {
        if (apServer != nullptr) {
          apServer->handleClient();
        }
        vTaskDelay(pdMS_TO_TICKS(50));
      }

      stopApServer();
      inConfigPortal = false;

      Serial.printf("[AP Portal] Connecting to '%s' in Station mode...\n", portalNewSsid.c_str());
      WiFi.mode(WIFI_STA);
      WiFi.disconnect(false, false);
      delay(100);

      if (portalNewPass.length() > 0) {
        WiFi.begin(portalNewSsid.c_str(), portalNewPass.c_str());
      } else {
        WiFi.begin(portalNewSsid.c_str());
      }

      unsigned long startTry = millis();
      while (WiFi.status() != WL_CONNECTED && (millis() - startTry < 15000)) {
        delay(300);
        Serial.print(".");
      }

      if (WiFi.status() == WL_CONNECTED) {
        currentConnectedSsid = WiFi.SSID();
        currentLocalIp = WiFi.localIP().toString();
        Serial.printf("\n[AP Portal] Connected successfully to '%s' (IP: %s)!\n",
                      currentConnectedSsid.c_str(), currentLocalIp.c_str());

        // Save credentials to NVS Preferences and active WiFiMulti
        saveWifiNetwork(portalNewSsid, portalNewPass);

        // Immediately trigger server discovery on the new network
        discoverServer(true);

        portalLastError = "";
        portalLastAttemptedSsid = "";
        portalLastAttemptedNodeId = "";
        portalNewNodeId = "";
        return true;
      } else {
        Serial.printf("\n[AP Portal] Connection to '%s' failed (status: %d). Restarting Setup Hotspot...\n",
                      portalNewSsid.c_str(), WiFi.status());
        portalLastError = "Failed to connect to \"" + portalNewSsid + "\". Incorrect password or weak signal. Please try again.";
        portalLastAttemptedSsid = portalNewSsid;
        portalLastAttemptedNodeId = portalNewNodeId;
        portalCredentialsSubmitted = false;
        inConfigPortal = true;
        startApServer();
      }
    }

    vTaskDelay(pdMS_TO_TICKS(10));
  }
  return (WiFi.status() == WL_CONNECTED);
}

void setup_wifi() {
  Serial.println("\n[WiFi] Initializing Wi-Fi subsystems...");
  WiFi.mode(WIFI_STA);

  resetWifiMulti();

  // Scan and log visible SSIDs
  scanNetworksForPortal();

  // Connect to the best available network
  Serial.println("[WiFi] Connecting to strongest known Wi-Fi network...");
  uint32_t connectStart = millis();
  while (wifiMulti != nullptr && wifiMulti->run() != WL_CONNECTED && (millis() - connectStart < WIFI_CONNECT_TIMEOUT_MS)) {
    delay(500);
    Serial.print(".");
  }

  if (WiFi.status() == WL_CONNECTED) {
    currentConnectedSsid = WiFi.SSID();
    currentLocalIp = WiFi.localIP().toString();
    Serial.println("\n[WiFi] Connected successfully!");
    Serial.printf("[WiFi] Connected SSID : %s\n", currentConnectedSsid.c_str());
    Serial.printf("[WiFi] Signal RSSI    : %d dBm\n", WiFi.RSSI());
    Serial.printf("[WiFi] Local IP       : %s\n", currentLocalIp.c_str());
    Serial.printf("[WiFi] Gateway IP     : %s\n", WiFi.gatewayIP().toString().c_str());
    Serial.printf("[WiFi] Subnet Mask    : %s\n", WiFi.subnetMask().toString().c_str());
  } else {
    Serial.println("\n[WiFi] No known Wi-Fi networks reachable within timeout.");
    Serial.println("[WiFi] Automatically launching Wi-Fi Hotspot Web Configuration Portal...");
    runConfigPortal();
  }
}

void checkWiFi() {
  if (manualConnectInProgress || inConfigPortal) {
    return;
  }

  static int wifiFailCount = 0;

  if (WiFi.status() != WL_CONNECTED) {
    unsigned long now = millis();
    if (now - lastWifiRetry > wifiRetryInterval) {
      lastWifiRetry = now;
      Serial.println("[WiFi] Lost connection or searching for known network...");
      if (wifiMulti != nullptr && wifiMulti->run(5000) == WL_CONNECTED) {
        wifiFailCount = 0;
        currentConnectedSsid = WiFi.SSID();
        currentLocalIp = WiFi.localIP().toString();
        Serial.println("\n[WiFi] Reconnected successfully!");
        Serial.printf("[WiFi] Connected to: %s (IP: %s)\n", currentConnectedSsid.c_str(), currentLocalIp.c_str());
        // Trigger server discovery because network and IP might have changed
        discoverServer(true);
      } else {
        wifiFailCount++;
        Serial.printf("[WiFi] Reconnect attempt %d failed.\n", wifiFailCount);
        if (wifiFailCount >= 12) {
          wifiFailCount = 0;
          Serial.println("[WiFi] No known network reachable for >60s. Requesting AP setup portal...");
          portalRequestTriggered = true;
        }
      }
    }
  } else {
    wifiFailCount = 0;
    // If connected, check if SSID or IP changed (e.g. roamed to another AP)
    String activeSsid = WiFi.SSID();
    String activeIp = WiFi.localIP().toString();
    if (activeSsid != currentConnectedSsid || activeIp != currentLocalIp) {
      Serial.printf("[WiFi] Network change detected: %s (%s) -> %s (%s)\n",
                    currentConnectedSsid.c_str(), currentLocalIp.c_str(),
                    activeSsid.c_str(), activeIp.c_str());
      currentConnectedSsid = activeSsid;
      currentLocalIp = activeIp;
      // Re-run discovery for new network subnet
      discoverServer(true);
    }
  }
}

// -------------------------------------------------------------
// Dynamic Server IPv4 Discovery & Fallback
// -------------------------------------------------------------
bool verifyServerAt(const String& host, int port, unsigned long timeoutMs) {
  if (host.length() == 0 || host == "0.0.0.0" || host == "255.255.255.255") {
    return false;
  }

  HTTPClient http;
  WiFiClient testClient;
  http.setFollowRedirects(HTTPC_STRICT_FOLLOW_REDIRECTS);
  http.setConnectTimeout(timeoutMs);
  http.setTimeout(timeoutMs);

  // Check /discovery first
  String url = "http://" + host + ":" + String(port) + "/discovery";
  http.begin(testClient, url);
  int code = http.GET();

  // Fallback to / if /discovery not recognized
  if (code != HTTP_CODE_OK && code > 0) {
    http.end();
    testClient.stop();
    url = "http://" + host + ":" + String(port) + "/";
    http.begin(testClient, url);
    code = http.GET();
  }

  bool verified = false;
  if (code == HTTP_CODE_OK) {
    String payload = http.getString();
    if (payload.indexOf("cn466_server") != -1 || payload.indexOf("Cucumber ESP32-S2") != -1) {
      verified = true;
    }
  }
  http.end();
  testClient.stop();
  return verified;
}

void applyDiscoveredServer(const String& ip) {
  if (ip.length() == 0 || ip == "0.0.0.0") return;

  if (serverConfigMutex != NULL) xSemaphoreTake(serverConfigMutex, portMAX_DELAY);
  currentMqttServer = ip;
  currentRestHost   = ip;
  serverConfigChanged = true;
  if (serverConfigMutex != NULL) xSemaphoreGive(serverConfigMutex);

  saveServerIp(ip);

  Serial.printf("\n[Discovery] >>> Successfully updated Server IPv4 to: %s <<<\n", ip.c_str());
  Serial.printf("[Discovery] MQTT Broker: %s:%d\n", ip.c_str(), currentMqttPort);
  Serial.printf("[Discovery] REST API   : http://%s:%d\n\n", ip.c_str(), currentRestPort);
}

bool discoverServer(bool force) {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[Discovery] Cannot discover server: Wi-Fi not connected.");
    return false;
  }

  String currentHost = getServerIp();

  // If not forcing, check if currently configured server is still alive
  if (!force) {
    if (currentHost.length() > 0 && verifyServerAt(currentHost, currentRestPort, 400)) {
      Serial.printf("[Discovery] Current server at %s is active and verified.\n", currentHost.c_str());
      return true;
    }
  }

  Serial.println("[Discovery] Initiating dynamic server discovery on local network...");

  // Phase 1: Gateway IP probe (e.g. Windows Mobile Hotspot or local gateway server)
  IPAddress gw = WiFi.gatewayIP();
  if (gw != IPAddress(0, 0, 0, 0)) {
    Serial.printf("[Discovery] Testing gateway IP %s on port %d...\n", gw.toString().c_str(), currentRestPort);
    if (verifyServerAt(gw.toString(), currentRestPort, 400)) {
      applyDiscoveredServer(gw.toString());
      return true;
    }
  }

  // Phase 2: UDP Broadcast, Directed Broadcast & Full Subnet Probe
  WiFiUDP udp;
  if (udp.begin(DISCOVERY_PORT)) {
    StaticJsonDocument<128> probeDoc;
    probeDoc["cmd"] = "DISCOVER_SERVER";
    probeDoc["node"] = getCurrentNodeId();
    probeDoc["ip"] = WiFi.localIP().toString();
    char probePayload[128];
    serializeJson(probeDoc, probePayload);

    // 1. Global broadcast
    udp.beginPacket(IPAddress(255, 255, 255, 255), DISCOVERY_PORT);
    udp.write((const uint8_t*)probePayload, strlen(probePayload));
    udp.endPacket();

    // 2. Subnet directed broadcast (e.g. 192.168.1.255)
    IPAddress myIp = WiFi.localIP();
    IPAddress netmask = WiFi.subnetMask();
    IPAddress subnetBcast = IPAddress((uint32_t)myIp | ~(uint32_t)netmask);
    udp.beginPacket(subnetBcast, DISCOVERY_PORT);
    udp.write((const uint8_t*)probePayload, strlen(probePayload));
    udp.endPacket();

    // 3. Fallback & Gateway unicast probes
    IPAddress fallbackIp;
    if (fallbackIp.fromString(MQTT_SERVER) && fallbackIp != myIp && fallbackIp != gw) {
      udp.beginPacket(fallbackIp, DISCOVERY_PORT);
      udp.write((const uint8_t*)probePayload, strlen(probePayload));
      udp.endPacket();
    }
    if (gw != IPAddress(0, 0, 0, 0)) {
      udp.beginPacket(gw, DISCOVERY_PORT);
      udp.write((const uint8_t*)probePayload, strlen(probePayload));
      udp.endPacket();
    }

    // 4. Subnet unicast sweep: connectionless UDP to all 254 IPs on local /24 subnet.
    // This pierces Wi-Fi AP broadcast suppression and reaches laptops on any DHCP IP!
    for (int i = 1; i <= 254; i++) {
      if (i == myIp[3] || i == gw[3]) continue;
      IPAddress cand(myIp[0], myIp[1], myIp[2], i);
      udp.beginPacket(cand, DISCOVERY_PORT);
      udp.write((const uint8_t*)probePayload, strlen(probePayload));
      udp.endPacket();
    }

    Serial.printf("[Discovery] Sent UDP discovery probes (broadcast + subnet sweep on %d.%d.%d.0/24)\n",
                  myIp[0], myIp[1], myIp[2]);

    unsigned long startWait = millis();
    while (millis() - startWait < 1800) {
      int packetSize = udp.parsePacket();
      if (packetSize > 0) {
        char rxBuf[256];
        int len = udp.read(rxBuf, sizeof(rxBuf) - 1);
        if (len > 0) rxBuf[len] = '\0';
        IPAddress remote = udp.remoteIP();
        Serial.printf("[Discovery] Received UDP response from %s: %s\n", remote.toString().c_str(), rxBuf);

        String candidateIp = remote.toString();
        StaticJsonDocument<256> respDoc;
        if (!deserializeJson(respDoc, rxBuf)) {
          if (respDoc.containsKey("server_ip") && !respDoc["server_ip"].isNull()) {
            const char* explicitIp = respDoc["server_ip"];
            if (explicitIp && strlen(explicitIp) > 0 && String(explicitIp) != "127.0.0.1") {
              candidateIp = String(explicitIp);
            }
          }
        }

        if (verifyServerAt(candidateIp, currentRestPort, 800)) {
          udp.stop();
          applyDiscoveredServer(candidateIp);
          return true;
        }
      }
      delay(20);
    }
    udp.stop();
  }

  // Phase 3: Fast HTTP Fallback Scan (if UDP was completely blocked by host firewall)
  Serial.println("[Discovery] UDP discovery timed out. Running prioritized HTTP probe fallback...");
  IPAddress myIp = WiFi.localIP();
  int myLastOctet = myIp[3];

  if (currentHost.length() > 0 && verifyServerAt(currentHost, currentRestPort, 200)) {
    applyDiscoveredServer(currentHost);
    return true;
  }
  if (String(MQTT_SERVER).length() > 0 && verifyServerAt(MQTT_SERVER, currentRestPort, 200)) {
    applyDiscoveredServer(MQTT_SERVER);
    return true;
  }

  // Prioritized candidates: surrounding DHCP window + common host octets
  std::vector<int> probeOctets;
  for (int d = 1; d <= 5; d++) {
    if (myLastOctet - d > 1) probeOctets.push_back(myLastOctet - d);
    if (myLastOctet + d < 255) probeOctets.push_back(myLastOctet + d);
  }
  int commonOctets[] = {2, 3, 4, 5, 10, 20, 35, 50, 75, 100, 101, 102, 103, 150, 200, 254};
  for (int oct : commonOctets) {
    bool exists = false;
    for (int p : probeOctets) { if (p == oct) { exists = true; break; } }
    if (!exists && oct != myLastOctet && oct != gw[3]) {
      probeOctets.push_back(oct);
    }
  }

  for (int octet : probeOctets) {
    IPAddress cand(myIp[0], myIp[1], myIp[2], octet);
    if (verifyServerAt(cand.toString(), currentRestPort, 120)) {
      applyDiscoveredServer(cand.toString());
      return true;
    }
  }

  // Phase 4: Retain current server
  Serial.printf("[Discovery] No active server discovered on LAN. Retaining current IP: %s\n", currentHost.c_str());
  return false;
}

// -------------------------------------------------------------
// Sensor Hardware Setup & Reading
// -------------------------------------------------------------
void setup_sensors() {
  Wire.begin(sdaPin, sclPin);

  if (!hts.begin_I2C()) {
    Serial.println("[Sensors] Warning: Failed to find HTS221 chip (pin 41/40).");
    hts_found = false;
  } else {
    Serial.println("[Sensors] HTS221 found and initialized.");
    hts_found = true;
  }

  unsigned status = bmp.begin(0x76);
  if (!status) {
    status = bmp.begin(0x77);
  }

  if (!status) {
    Serial.println("[Sensors] Warning: Failed to find BMP280 chip.");
    bmp_found = false;
  } else {
    Serial.println("[Sensors] BMP280 found and initialized.");
    bmp_found = true;
    bmp.setSampling(Adafruit_BMP280::MODE_NORMAL,
                    Adafruit_BMP280::SAMPLING_X2,
                    Adafruit_BMP280::SAMPLING_X16,
                    Adafruit_BMP280::FILTER_X16,
                    Adafruit_BMP280::STANDBY_MS_500);
  }
}

bool readSensors(SensorReading* out) {
  if (out == NULL) return false;
  memset(out, 0, sizeof(SensorReading));
  out->timestamp = millis();

  bool gotTemp = false;
  bool gotHum = false;
  bool gotPress = false;

  if (hts_found) {
    sensors_event_t temp_event;
    sensors_event_t humidity_event;
    hts.getEvent(&humidity_event, &temp_event);
    if (!isnan(temp_event.temperature)) {
      out->temperature = temp_event.temperature;
      out->has_temperature = true;
      gotTemp = true;
    }
    if (!isnan(humidity_event.relative_humidity)) {
      out->humidity = humidity_event.relative_humidity;
      out->has_humidity = true;
      gotHum = true;
    }
  }

  if (bmp_found) {
    float p = bmp.readPressure();
    if (!isnan(p) && p > 0.0f) {
      out->pressure = p / 100.0F; // Pa -> hPa
      out->has_pressure = true;
      gotPress = true;
    }
    // If HTS221 did not provide temperature, fall back to BMP280 temperature
    if (!gotTemp) {
      float t = bmp.readTemperature();
      if (!isnan(t)) {
        out->temperature = t;
        out->has_temperature = true;
        gotTemp = true;
      }
    }
  }

  out->valid = (gotTemp || gotHum || gotPress);
  return out->valid;
}

// -------------------------------------------------------------
// MQTT Client
// -------------------------------------------------------------
void reconnectMqtt() {
  if (mqttClient.connected()) {
    return;
  }

  unsigned long now = millis();
  if (now - lastMqttRetry < mqttRetryInterval) {
    return;
  }
  lastMqttRetry = now;

  static int mqttConsecutiveFailures = 0;

  String srv = getServerIp();
  String nodeId = getCurrentNodeId();
  String mac = WiFi.macAddress();
  mac.replace(":", "");
  String macSuffix = mac.length() >= 4 ? mac.substring(mac.length() - 4) : String(random(0xffff), HEX);
  String clientId = "CucumberESP32-Node" + nodeId + "-" + macSuffix;
  Serial.printf("[MQTT] Connecting to broker at %s:%d (Client ID: %s)...\n",
                srv.c_str(), currentMqttPort, clientId.c_str());

  if (mqttClient.connect(clientId.c_str())) {
    Serial.println("[MQTT] Connected successfully!");
    mqttConsecutiveFailures = 0;

    // (Re)subscribe to the command topics for this node and the broadcast address
    String cmdNodeTopic = "/cn466/cmd/" + getCurrentNodeId();
    if (mqttClient.subscribe(cmdNodeTopic.c_str())) {
      Serial.printf("[MQTT] Subscribed to %s\n", cmdNodeTopic.c_str());
    } else {
      Serial.printf("[MQTT] Failed to subscribe to %s\n", cmdNodeTopic.c_str());
    }
    if (mqttClient.subscribe("/cn466/cmd/all")) {
      Serial.println("[MQTT] Subscribed to /cn466/cmd/all");
    } else {
      Serial.println("[MQTT] Failed to subscribe to /cn466/cmd/all");
    }
  } else {
    Serial.print("[MQTT] Connection failed, rc=");
    Serial.print(mqttClient.state());
    Serial.println(" (will retry in 5s)");
    mqttConsecutiveFailures++;

    // If MQTT fails repeatedly, the server IP may have changed dynamically
    if (mqttConsecutiveFailures >= 3) {
      Serial.println("[MQTT] Multiple connection failures. Searching for active server IPv4...");
      mqttConsecutiveFailures = 0;
      discoverServer(true);
    }
  }
}

void publishMqtt(const SensorReading& reading) {
  if (!reading.valid) {
    Serial.println("[MQTT] No valid sensor readings to publish.");
    return;
  }

  StaticJsonDocument<384> doc;
  String nodeIdStr = getCurrentNodeId();
  int nId = nodeIdStr.toInt();
  doc["node"] = (nId > 0) ? nId : 1;
  if (reading.has_temperature) {
    doc["temp"] = round(reading.temperature * 100.0f) / 100.0f;
  } else {
    doc["temp"] = nullptr;
  }
  if (reading.has_humidity) {
    doc["humidity"] = round(reading.humidity * 100.0f) / 100.0f;
  } else {
    doc["humidity"] = nullptr;
  }
  if (reading.has_pressure) {
    doc["pressure"] = round(reading.pressure * 100.0f) / 100.0f;
  } else {
    doc["pressure"] = nullptr;
  }
  doc["led"] = ledState.color;

  char payload[384];
  serializeJson(doc, payload, sizeof(payload));

  Serial.println("--- Sensor Readings (Published to MQTT) ---");
  Serial.printf("Temp: %s | Humidity: %s | Pressure: %s\n",
                reading.has_temperature ? (String(reading.temperature, 2) + " °C").c_str() : "N/A",
                reading.has_humidity ? (String(reading.humidity, 2) + " %").c_str() : "N/A",
                reading.has_pressure ? (String(reading.pressure, 2) + " hPa").c_str() : "N/A");

  if (mqttClient.publish(TOPIC_SENSORS, payload)) {
    Serial.println("[MQTT] Published payload successfully.");
  } else {
    Serial.println("[MQTT] Failed to publish payload.");
  }
}

// -------------------------------------------------------------
// MQTT Command Channel
// Subscriptions: /cn466/cmd/<node> and /cn466/cmd/all
// Acks:          /cn466/ack/<node>
// This callback runs inside mqttClient.loop() on sensorMqttTask — keep it
// short (parse -> apply -> publish ack); no delay() or blocking calls.
// -------------------------------------------------------------
static int nodeIdAsInt() {
  int nId = getCurrentNodeId().toInt();
  return (nId > 0) ? nId : 1;
}

static void publishCmdAck(JsonDocument& ack) {
  char buf[384];
  serializeJson(ack, buf, sizeof(buf));
  String ackTopic = "/cn466/ack/" + getCurrentNodeId();
  mqttClient.publish(ackTopic.c_str(), buf);
}

static void sendCmdErrorAck(JsonVariantConst cmdId, const char* error) {
  StaticJsonDocument<192> ack;
  if (cmdId.isNull()) {
    ack["id"] = nullptr;
  } else {
    ack["id"] = cmdId;
  }
  ack["node"] = nodeIdAsInt();
  ack["ok"] = false;
  ack["error"] = error;
  publishCmdAck(ack);
}

static void onMqttCommand(char* topic, byte* payload, unsigned int length) {
  (void)topic;
  StaticJsonDocument<256> cmd;
  if (deserializeJson(cmd, reinterpret_cast<const char*>(payload), (size_t)length) != DeserializationError::Ok) {
    sendCmdErrorAck(JsonVariantConst(), "bad json");
    return;
  }

  JsonVariantConst cmdId = cmd["id"];
  const char* action = cmd["action"].as<const char*>();
  if (action == nullptr || action[0] == '\0') {
    sendCmdErrorAck(cmdId, "unknown action");
    return;
  }

  if (strcmp(action, "led") == 0) {
    const char* colorStr = cmd["color"].as<const char*>();
    if (colorStr == nullptr || colorStr[0] == '\0') {
      sendCmdErrorAck(cmdId, "missing color");
      return;
    }

    const char* mode = cmd["mode"] | "solid";
    bool blink;
    if (strcmp(mode, "solid") == 0) {
      blink = false;
    } else if (strcmp(mode, "blink") == 0) {
      blink = true;
    } else {
      sendCmdErrorAck(cmdId, "unknown mode");
      return;
    }

    int brightness = cmd["brightness"] | 60;
    brightness = constrain(brightness, 0, 255);

    uint8_t r, g, b;
    char canonical[12];
    if (!parseLedColor(colorStr, &r, &g, &b, canonical)) {
      sendCmdErrorAck(cmdId, "unknown color");
      return;
    }

    ledApplyState(r, g, b, blink, (uint8_t)brightness, canonical);
    Serial.printf("[LED] MQTT cmd -> %s (%s, brightness %d)\n",
                  ledState.color, ledModeName(), ledState.brightness);

    StaticJsonDocument<256> ack;
    if (cmdId.isNull()) {
      ack["id"] = nullptr;
    } else {
      ack["id"] = cmdId;
    }
    ack["node"] = nodeIdAsInt();
    ack["ok"] = true;
    ack["action"] = "led";
    ack["color"] = ledState.color;
    ack["mode"] = ledModeName();
    publishCmdAck(ack);
  }
  else if (strcmp(action, "ping") == 0) {
    StaticJsonDocument<384> ack;
    if (cmdId.isNull()) {
      ack["id"] = nullptr;
    } else {
      ack["id"] = cmdId;
    }
    ack["node"] = nodeIdAsInt();
    ack["ok"] = true;
    ack["action"] = "ping";
    ack["rssi"] = WiFi.RSSI();
    ack["uptime_s"] = millis() / 1000;
    JsonObject led = ack.createNestedObject("led");
    led["color"] = ledState.color;
    led["mode"] = ledModeName();
    if (latestSensorReading.has_temperature) {
      ack["temp"] = round(latestSensorReading.temperature * 100.0f) / 100.0f;
    } else {
      ack["temp"] = nullptr;
    }
    if (latestSensorReading.has_humidity) {
      ack["humidity"] = round(latestSensorReading.humidity * 100.0f) / 100.0f;
    } else {
      ack["humidity"] = nullptr;
    }
    if (latestSensorReading.has_pressure) {
      ack["pressure"] = round(latestSensorReading.pressure * 100.0f) / 100.0f;
    } else {
      ack["pressure"] = nullptr;
    }
    publishCmdAck(ack);
  }
  else {
    sendCmdErrorAck(cmdId, "unknown action");
  }
}

// -------------------------------------------------------------
// REST API Client (Path A: Telegram Bot queries REST API)
// -------------------------------------------------------------
struct RestSensorResult {
  bool success;
  int httpCode;
  String error;
  int itemId;
  bool hasTemp;
  bool hasHum;
  bool hasPress;
  float temp;
  float humidity;
  float pressure;
};

bool sendMarkdownMessage(const String& chatId, const String& text, const String& fallbackPlain = "") {
  if (!bot.sendMessage(chatId, text, "Markdown")) {
    if (fallbackPlain.length() > 0) {
      return bot.sendMessage(chatId, fallbackPlain, "");
    }
    String stripped = text;
    stripped.replace("*", "");
    stripped.replace("`", "");
    stripped.replace("_", "");
    return bot.sendMessage(chatId, stripped, "");
  }
  return true;
}

RestSensorResult fetchRestSensorData(const String& node) {
  RestSensorResult res;
  res.success = false;
  res.httpCode = 0;
  res.hasTemp = false;
  res.hasHum = false;
  res.hasPress = false;
  res.temp = 0.0f;
  res.humidity = 0.0f;
  res.pressure = 0.0f;

  String target = node;
  target.trim();
  if (target.length() == 0) {
    target = getCurrentNodeId();
  }
  res.itemId = target.toInt();

  if (WiFi.status() != WL_CONNECTED) {
    res.error = "WiFi not connected";
    return res;
  }

  String restHost = getServerIp();
  int restPort = currentRestPort;

  String restUrl = "http://" + restHost + ":" + String(restPort) + "/items/" + target;
  Serial.printf("[REST API] Fetching sensor data from: %s\n", restUrl.c_str());

  HTTPClient http;
  WiFiClient httpClient;
  http.setFollowRedirects(HTTPC_STRICT_FOLLOW_REDIRECTS);
  http.begin(httpClient, restUrl);
  http.setTimeout(5000);
  int httpCode = http.GET();

  if (httpCode != HTTP_CODE_OK && httpCode > 0) {
    http.end();
    httpClient.stop();
    String altUrl = "http://" + restHost + ":" + String(restPort) + "/data/" + target;
    WiFiClient altClient;
    http.begin(altClient, altUrl);
    http.setTimeout(5000);
    httpCode = http.GET();
  }

  res.httpCode = httpCode;
  if (httpCode == HTTP_CODE_OK) {
    String payload = http.getString();
    Serial.printf("[REST API] Response (200): %s\n", payload.c_str());

    StaticJsonDocument<512> doc;
    DeserializationError err = deserializeJson(doc, payload);
    if (!err) {
      res.itemId = doc["item_id"] | target.toInt();
      res.hasTemp = !doc["temp"].isNull();
      res.hasHum = !doc["humidity"].isNull();
      res.hasPress = !doc["pressure"].isNull();
      if (res.hasTemp) res.temp = doc["temp"].as<float>();
      if (res.hasHum) res.humidity = doc["humidity"].as<float>();
      if (res.hasPress) res.pressure = doc["pressure"].as<float>();
      res.success = true;
    } else {
      res.error = "Invalid JSON received from REST API: " + String(err.c_str());
    }
  } else if (httpCode > 0) {
    res.error = "REST API returned HTTP " + String(httpCode);
  } else {
    res.error = "Failed to connect to REST API at " + restHost + ":" + String(restPort) + " (" + http.errorToString(httpCode) + ")";
  }
  http.end();
  httpClient.stop();
  return res;
}

struct NodeSummaryItem {
  int node;
  float temp;
  float hum;
  float press;
  bool hasTemp;
  bool hasHum;
  bool hasPress;
  String timestamp;
};

struct RestNodesResult {
  bool success;
  int httpCode;
  String error;
  int count;
  std::vector<NodeSummaryItem> nodes;
};

RestNodesResult fetchRestNodesList() {
  RestNodesResult res;
  res.success = false;
  res.httpCode = 0;
  res.count = 0;

  if (WiFi.status() != WL_CONNECTED) {
    res.error = "WiFi not connected";
    return res;
  }

  String restHost = getServerIp();
  int restPort = currentRestPort;
  String restUrl = "http://" + restHost + ":" + String(restPort) + "/nodes";
  Serial.printf("[REST API] Fetching active nodes from: %s\n", restUrl.c_str());

  HTTPClient http;
  WiFiClient httpClient;
  http.setFollowRedirects(HTTPC_STRICT_FOLLOW_REDIRECTS);
  http.begin(httpClient, restUrl);
  http.setTimeout(5000);
  int httpCode = http.GET();
  res.httpCode = httpCode;

  if (httpCode == HTTP_CODE_OK) {
    String payload = http.getString();
    Serial.printf("[REST API] Response /nodes (200): %s\n", payload.c_str());
    DynamicJsonDocument doc(4096);
    DeserializationError err = deserializeJson(doc, payload);
    if (!err) {
      JsonArray arr = doc["nodes"].as<JsonArray>();
      for (JsonObject obj : arr) {
        NodeSummaryItem item;
        item.node = obj["node"] | 0;
        item.hasTemp = !obj["temp"].isNull();
        item.hasHum = !obj["humidity"].isNull();
        item.hasPress = !obj["pressure"].isNull();
        item.temp = item.hasTemp ? obj["temp"].as<float>() : 0.0f;
        item.hum = item.hasHum ? obj["humidity"].as<float>() : 0.0f;
        item.press = item.hasPress ? obj["pressure"].as<float>() : 0.0f;
        item.timestamp = obj["timestamp"].isNull() ? "" : obj["timestamp"].as<String>();
        res.nodes.push_back(item);
      }
      res.count = res.nodes.size();
      res.success = true;
    } else {
      res.error = "Invalid JSON from REST API: " + String(err.c_str());
    }
  } else if (httpCode > 0) {
    res.error = "REST API returned HTTP " + String(httpCode);
  } else {
    res.error = "Failed to connect to REST API at " + restHost + ":" + String(restPort) + " (" + http.errorToString(httpCode) + ")";
  }
  http.end();
  httpClient.stop();
  return res;
}

// -------------------------------------------------------------
// Telegram Bot Message Processing
// -------------------------------------------------------------
void handleNewMessages(int numNewMessages) {
  Serial.printf("[Telegram] Processing %d new message(s)\n", numNewMessages);

  int maxMessages = (numNewMessages > HANDLE_MESSAGES) ? HANDLE_MESSAGES : numNewMessages;

  for (int i = 0; i < maxMessages; i++) {
    String chat_id = String(bot.messages[i].chat_id);
    String from_name = bot.messages[i].from_name;
    String text = bot.messages[i].text;

    // Security check: Ignore commands from unauthorized users if CHAT_ID configured
    String authorized_chat_id = String(CHAT_ID);
    if (authorized_chat_id.length() > 0 && authorized_chat_id != "YOUR_CHAT_ID" && chat_id != authorized_chat_id) {
      bot.sendMessage(chat_id, "⚠️ Unauthorized user.", "");
      continue;
    }

    if (text.length() == 0) {
      continue;
    }

    // Extract base command and optional argument: remove @botname suffix
    String full_cmd = text;
    String cmd = full_cmd;
    String arg = "";
    int spaceIndex = full_cmd.indexOf(' ');
    if (spaceIndex != -1) {
      cmd = full_cmd.substring(0, spaceIndex);
      arg = full_cmd.substring(spaceIndex + 1);
      arg.trim();
    }
    int atIndex = cmd.indexOf('@');
    if (atIndex != -1) {
      cmd = cmd.substring(0, atIndex);
    }
    cmd.toLowerCase();

    // Parse targetNode
    String targetNode = getCurrentNodeId();
    if (arg.length() > 0) {
      String cleanArg = arg;
      cleanArg.toLowerCase();
      if (cleanArg.startsWith("node ") || cleanArg.startsWith("node_id ") || cleanArg.startsWith("id ")) {
        cleanArg = cleanArg.substring(cleanArg.indexOf(' ') + 1);
        cleanArg.trim();
      } else if (cleanArg.startsWith("node=") || cleanArg.startsWith("node_id=") || cleanArg.startsWith("id=")) {
        cleanArg = cleanArg.substring(cleanArg.indexOf('=') + 1);
        cleanArg.trim();
      } else if (cleanArg.startsWith("#")) {
        cleanArg = cleanArg.substring(1);
        cleanArg.trim();
      }
      String digits = "";
      for (unsigned int c = 0; c < cleanArg.length(); c++) {
        if (isDigit(cleanArg[c])) {
          digits += cleanArg[c];
        }
      }
      if (digits.length() > 0 && digits.toInt() > 0) {
        targetNode = digits;
      }
    }

    // Sanitize user name to prevent Telegram Markdown parsing syntax errors
    String clean_name = from_name;
    clean_name.replace("_", " ");
    clean_name.replace("*", "");
    clean_name.replace("`", "'");
    clean_name.replace("[", "(");
    clean_name.replace("]", ")");

    if (cmd == "/start") {
      String welcome = "🌿 *Cucumber ESP32-S2 IoT Monitor*\n";
      if (clean_name.length() > 0) {
        welcome += "Hello, " + clean_name + "!\n\n";
      } else {
        welcome += "Hello!\n\n";
      }
      welcome += "Available Commands:\n";
      welcome += "📊 `/data [node]` - รับคำสั่ง /data แล้วไปดึงข้อมูลจาก Cucumber ผ่าน REST API มาแสดงผล\n";
      welcome += "📡 `/nodes` - List all detected nodes & latest metrics\n";
      welcome += "⚙️ `/status` - System & network status\n";
      welcome += "📡 `/mqtt` - Trigger immediate MQTT publish\n";
      welcome += "📶 `/wifi` - Wi-Fi connection status\n";
      welcome += "🖥 `/server [discover|<ip>]` - Check or update Server IPv4\n";
      welcome += "ℹ️ `/help` - Show command help\n";
      sendMarkdownMessage(chat_id, welcome);
    }
    else if (cmd == "/help") {
      String help = "📖 *Available Commands:*\n";
      help += "• `/data [node]` - รับคำสั่ง /data แล้วไปดึงข้อมูลจาก Cucumber ผ่าน REST API มาแสดงผล\n";
      help += "• `/nodes` - List all active nodes in the system\n";
      help += "• `/status` - System memory, Wi-Fi RSSI, MQTT state, REST API\n";
      help += "• `/mqtt` - Trigger immediate MQTT publish\n";
      help += "• `/wifi` - Current Wi-Fi connection details\n";
      help += "• `/server` - Show active Server IPv4 & status\n";
      help += "• `/server discover` - Auto-discover Server IPv4 on local network\n";
      help += "• `/server <ip>` - Manually set Server IPv4\n";
      sendMarkdownMessage(chat_id, help);
    }
    else if (cmd == "/status") {
      String srv = getServerIp();
      String statusMsg = "⚙️ *System Status:*\n";
      statusMsg += "• Board: `Cucumber ESP32-S2`\n";
      statusMsg += "• Node ID: `" + getCurrentNodeId() + "`\n";
      statusMsg += "• Free Heap: `" + String(ESP.getFreeHeap()) + " bytes`\n";
      statusMsg += "• WiFi SSID: `" + String(WiFi.SSID()) + "`\n";
      statusMsg += "• WiFi RSSI: `" + String(WiFi.RSSI()) + " dBm`\n";
      statusMsg += "• Board IP: `" + WiFi.localIP().toString() + "`\n";
      statusMsg += "• Gateway: `" + WiFi.gatewayIP().toString() + "`\n";
      statusMsg += "• MQTT Server: `" + srv + ":" + String(currentMqttPort) + "` (" + (isMqttConnected() ? "Connected ✅" : "Disconnected ❌") + ")\n";
      statusMsg += "• REST API: `http://" + srv + ":" + String(currentRestPort) + "`\n";
      statusMsg += "• Uptime: `" + String(millis() / 1000) + " s`\n";
      statusMsg += "• Architecture: `FreeRTOS Multi-task + Dynamic LAN Discovery`\n";
      sendMarkdownMessage(chat_id, statusMsg);
    }
    else if (cmd == "/wifi") {
      String wifiInfo = "📶 *Wi-Fi Connection Status*\n\n";
      if (WiFi.status() == WL_CONNECTED) {
        wifiInfo += "• Status: `Connected ✅`\n";
        wifiInfo += "• SSID: `" + WiFi.SSID() + "`\n";
        wifiInfo += "• Signal RSSI: `" + String(WiFi.RSSI()) + " dBm`\n";
        wifiInfo += "• Board IP: `" + WiFi.localIP().toString() + "`\n";
        wifiInfo += "• Gateway: `" + WiFi.gatewayIP().toString() + "`\n";
      } else {
        wifiInfo += "• Status: `Disconnected ❌`\n";
      }
      sendMarkdownMessage(chat_id, wifiInfo);
    }
    else if (cmd == "/server") {
      if (arg.equalsIgnoreCase("discover") || arg.equalsIgnoreCase("find") || arg.equalsIgnoreCase("scan")) {
        bot.sendMessage(chat_id, "🔍 Searching local network for Mosquitto & REST server...", "");
        bool found = discoverServer(true);
        String srv = getServerIp();
        if (found) {
          String srvMsg = "✅ *Server Discovered & Connected!*\n";
          srvMsg += "• MQTT Server: `" + srv + ":" + String(currentMqttPort) + "`\n";
          srvMsg += "• REST API: `http://" + srv + ":" + String(currentRestPort) + "`\n";
          srvMsg += "Configuration saved to flash memory.";
          sendMarkdownMessage(chat_id, srvMsg);
        } else {
          String srvMsg = "⚠️ Automatic discovery did not locate an active server on the LAN.\n";
          srvMsg += "Current Server remains: `" + srv + "`\n";
          srvMsg += "You can set it manually via `/server <ip>` (e.g. `/server 192.168.1.50`).";
          sendMarkdownMessage(chat_id, srvMsg);
        }
      } else if (arg.length() > 0) {
        // User supplied an explicit IP address
        applyDiscoveredServer(arg);
        String srv = getServerIp();
        String srvMsg = "✅ *Server IPv4 Manually Configured!*\n";
        srvMsg += "• MQTT Server: `" + srv + ":" + String(currentMqttPort) + "`\n";
        srvMsg += "• REST API: `http://" + srv + ":" + String(currentRestPort) + "`\n";
        srvMsg += "Saved to flash memory.";
        sendMarkdownMessage(chat_id, srvMsg);
      } else {
        // Just show current server config and health
        String srv = getServerIp();
        bool alive = verifyServerAt(srv, currentRestPort, 600);
        String srvMsg = "🖥 *Server Configuration:*\n";
        srvMsg += "• Host IP: `" + srv + "`\n";
        srvMsg += "• MQTT Port: `" + String(currentMqttPort) + "` (" + (isMqttConnected() ? "Connected ✅" : "Disconnected ❌") + ")\n";
        srvMsg += "• REST API Port: `" + String(currentRestPort) + "` (" + (alive ? "Online 🟢" : "Unreachable 🔴") + ")\n\n";
        srvMsg += "Commands:\n";
        srvMsg += "• `/server discover` - Auto-detect server IPv4 on LAN\n";
        srvMsg += "• `/server <ip>` - Manually set new server IP";
        sendMarkdownMessage(chat_id, srvMsg);
      }
    }
    else if (cmd == "/data" || cmd == "/api") {
      RestSensorResult r = fetchRestSensorData(targetNode);
      if (!r.success) {
        bot.sendMessage(chat_id, "⚠️ " + r.error, "");
      } else if (!r.hasTemp && !r.hasHum && !r.hasPress) {
        String emptyMsg = "ℹ️ Node " + String(r.itemId) + " found in REST API, but no sensor readings recorded yet.\n";
        emptyMsg += "Make sure Cucumber ESP32-S2 is connected and publishing to MQTT.";
        bot.sendMessage(chat_id, emptyMsg, "");
      } else {
        String tempStr  = r.hasTemp  ? (String(r.temp, 2) + " °C") : "N/A";
        String humStr   = r.hasHum   ? (String(r.humidity, 2) + " %") : "N/A";
        String pressStr = r.hasPress ? (String(r.pressure, 2) + " hPa") : "N/A";

        String msg = "📊 *Cucumber Environment Data (Node " + String(r.itemId) + ")*\n";
        msg += "*(ดึงข้อมูลผ่าน REST API)*\n\n";
        msg += "🌡 *Temperature:* " + tempStr + "\n";
        msg += "💧 *Humidity:* " + humStr + "\n";
        msg += "🧭 *Pressure:* " + pressStr;

        String plainMsg = "📊 Cucumber Environment Data (Node " + String(r.itemId) + ")\n";
        plainMsg += "(ดึงข้อมูลผ่าน REST API)\n\n";
        plainMsg += "🌡 Temperature: " + tempStr + "\n";
        plainMsg += "💧 Humidity: " + humStr + "\n";
        plainMsg += "🧭 Pressure: " + pressStr;
        sendMarkdownMessage(chat_id, msg, plainMsg);
      }
    }
    else if (cmd == "/nodes") {
      RestNodesResult r = fetchRestNodesList();
      if (!r.success) {
        bot.sendMessage(chat_id, "⚠️ " + r.error, "");
      } else if (r.nodes.empty()) {
        bot.sendMessage(chat_id, "ℹ️ No nodes detected in database yet.\nEnsure boards are powered on and publishing to MQTT.", "");
      } else {
        String md = "📡 *Active Environmental Nodes (" + String(r.count) + " detected)*\n\n";
        String plain = "📡 Active Environmental Nodes (" + String(r.count) + " detected)\n\n";
        for (const auto& item : r.nodes) {
          String tStr = item.hasTemp ? (String(item.temp, 2) + " °C") : "N/A";
          String hStr = item.hasHum ? (String(item.hum, 2) + " %") : "N/A";
          String pStr = item.hasPress ? (String(item.press, 2) + " hPa") : "N/A";
          String ts = item.timestamp.length() > 0 ? item.timestamp : "N/A";

          md += "🟢 *Node " + String(item.node) + ":*\n";
          md += "• 🌡 Temp: `" + tStr + "`\n";
          md += "• 💧 Hum: `" + hStr + "`\n";
          md += "• 🧭 Press: `" + pStr + "`\n";
          md += "• 🕒 Recorded: `" + ts + "`\n\n";

          plain += "🟢 Node " + String(item.node) + ":\n";
          plain += "• Temp: " + tStr + "\n";
          plain += "• Hum: " + hStr + "\n";
          plain += "• Press: " + pStr + "\n";
          plain += "• Recorded: " + ts + "\n\n";
        }
        sendMarkdownMessage(chat_id, md, plain);
      }
    }
    else if (cmd == "/mqtt") {
      triggerMqttPublish();
      sendMarkdownMessage(chat_id, "📡 Triggered immediate MQTT publish for topic `" + String(TOPIC_SENSORS) + "`");
    }
    else if (cmd == "/scanwifi" || cmd == "/connectwifi" || cmd == "/addwifi" || cmd == "/listwifi" || cmd == "/clearwifi") {
      String msg = "ℹ️ *Wi-Fi management via Telegram has been retired.*\n\n";
      msg += "Please connect your phone/laptop to the *" + getApSsid() + "* Wi-Fi Hotspot (`http://192.168.4.1`) or use USB Serial CLI to configure Wi-Fi credentials.";
      sendMarkdownMessage(chat_id, msg);
    }
    else {
      bot.sendMessage(chat_id, "Unknown command. Send /help for available commands.", "");
    }
  }
}

// -------------------------------------------------------------
// FreeRTOS Task: Sensor Reading & MQTT Publishing
// -------------------------------------------------------------
void sensorMqttTask(void *pvParameters) {
  Serial.printf("[Task] Sensor & MQTT Task running on Core %d\n", xPortGetCoreID());

  unsigned long lastSensorRead = 0;
  const unsigned long sensorReadInterval = 2000; // Sample sensors every 2 seconds
  memset(&latestSensorReading, 0, sizeof(SensorReading));

  while (true) {
    unsigned long now = millis();

    // 1. Periodically sample physical I2C sensors independent of network state
    bool immediate = false;
    if (requestImmediateMqttPublish) {
      immediate = true;
      requestImmediateMqttPublish = false;
    }

    if (immediate || (now - lastSensorRead >= sensorReadInterval) || lastSensorRead == 0) {
      lastSensorRead = now;
      readSensors(&latestSensorReading);
    }

    // 2. Manage WiFi & MQTT connectivity and publishing
    checkWiFi();

    if (WiFi.status() == WL_CONNECTED) {
      if (serverConfigChanged) {
        serverConfigChanged = false;
        mqttClient.disconnect();
        String srv = getServerIp();
        IPAddress srvIp;
        if (srvIp.fromString(srv)) {
          mqttClient.setServer(srvIp, currentMqttPort);
        } else {
          mqttClient.setServer(srv.c_str(), currentMqttPort);
        }
      }

      if (!mqttClient.connected()) {
        reconnectMqtt();
        mqttIsConnected = mqttClient.connected();
      } else {
        mqttClient.loop();
        mqttIsConnected = true;
      }

      if (mqttIsConnected && (immediate || (now - lastMqttPublish >= mqttInterval))) {
        lastMqttPublish = now;
        publishMqtt(latestSensorReading);
      }
    } else {
      mqttIsConnected = false;
    }

    // Drive the onboard RGB LED (apply queued CLI changes + blink toggle)
    ledTaskUpdate();

    // Yield CPU (50ms) to allow other tasks to execute without starving IDLE task
    vTaskDelay(pdMS_TO_TICKS(50));
  }
}

// -------------------------------------------------------------
// FreeRTOS Task: Telegram Bot Handler
// -------------------------------------------------------------
void telegramBotTask(void *pvParameters) {
  Serial.printf("[Task] Telegram Bot Task running on Core %d\n", xPortGetCoreID());

  // Allow network and sensor subsystems to initialize
  vTaskDelay(pdMS_TO_TICKS(1500));

  // Send boot notification if CHAT_ID configured and WiFi connected
  String authChat = String(CHAT_ID);
  if (WiFi.status() == WL_CONNECTED && authChat.length() > 0 && authChat != "YOUR_CHAT_ID") {
    bot.sendMessage(authChat, "🌿 Cucumber ESP32-S2 Bot Initialized!\nMulti-WiFi & Dynamic IPv4 Discovery active.", "");
  }

  while (true) {
    if (WiFi.status() != WL_CONNECTED || manualConnectInProgress || inConfigPortal) {
      vTaskDelay(pdMS_TO_TICKS(500));
      continue;
    }

    int numNewMessages = bot.getUpdates(bot.last_message_received + 1);
    while (numNewMessages > 0) {
      handleNewMessages(numNewMessages);
      vTaskDelay(pdMS_TO_TICKS(20)); // Yield to prevent TWDT starvation during burst messages
      numNewMessages = bot.getUpdates(bot.last_message_received + 1);
    }

    // Polling delay without blocking sensor reading or MQTT
    vTaskDelay(pdMS_TO_TICKS(botRequestDelay));
  }
}

// -------------------------------------------------------------
// Serial CLI Command Processor
// -------------------------------------------------------------
void processCliCommand(const String& raw) {
  String line = raw;
  line.trim();
  if (line.length() == 0) return;

  Serial.printf("[CLI] Command received: %s\n", line.c_str());

  if (line.equalsIgnoreCase("STATUS")) {
    String srv = getServerIp();
    Serial.println("\n=== System Status ===");
    Serial.printf("Board        : Cucumber ESP32-S2\n");
    Serial.printf("Node ID      : %s\n", getCurrentNodeId().c_str());
    Serial.printf("Free Heap    : %d bytes\n", ESP.getFreeHeap());
    Serial.printf("WiFi Status  : %s\n", (WiFi.status() == WL_CONNECTED) ? "CONNECTED" : "DISCONNECTED");
    Serial.printf("SSID         : %s\n", WiFi.SSID().c_str());
    Serial.printf("RSSI         : %d dBm\n", WiFi.RSSI());
    Serial.printf("Local IP     : %s\n", WiFi.localIP().toString().c_str());
    Serial.printf("Gateway IP   : %s\n", WiFi.gatewayIP().toString().c_str());
    Serial.printf("Subnet Mask  : %s\n", WiFi.subnetMask().toString().c_str());
    Serial.printf("MQTT Server  : %s:%d (Status: %s)\n", srv.c_str(), currentMqttPort, isMqttConnected() ? "CONNECTED" : "DISCONNECTED");
    Serial.printf("REST Host    : %s:%d\n", srv.c_str(), currentRestPort);
    Serial.printf("Uptime       : %lu s\n", millis() / 1000);
    Serial.println("=====================\n");
  }
  else if (line.equalsIgnoreCase("SCAN_WIFI")) {
    String scan = scanAvailableNetworks();
    Serial.println(scan);
  }
  else if (line.startsWith("CONNECT_WIFI:") || line.startsWith("connect_wifi:")) {
    String payload = line.substring(13);
    int comma = payload.indexOf(',');
    String target = "";
    String p = "";
    if (comma != -1) {
      target = payload.substring(0, comma);
      p = payload.substring(comma + 1);
      p.trim();
    } else {
      target = payload;
    }
    target.trim();
    if (target.length() > 0) {
      String outMsg = "";
      chooseAndConnectWifi(target, p, outMsg);
      Serial.println(outMsg);
    } else {
      Serial.println("[CLI] Usage: CONNECT_WIFI:<number|ssid>[,<password>]");
    }
  }
  else if (line.startsWith("ADD_WIFI:") || line.startsWith("add_wifi:")) {
    String payload = line.substring(9);
    int comma = payload.indexOf(',');
    String s = "";
    String p = "";
    if (comma != -1) {
      s = payload.substring(0, comma);
      p = payload.substring(comma + 1);
      p.trim();
    } else {
      s = payload;
    }
    s.trim();
    if (s.length() > 0) {
      saveWifiNetwork(s, p);
      Serial.printf("[CLI] Wi-Fi network '%s' saved to flash memory!\n", s.c_str());
    } else {
      Serial.println("[CLI] Error: Invalid SSID format.");
    }
  }
  else if (line.equalsIgnoreCase("LIST_WIFI")) {
    String list = getKnownNetworksList();
    list.replace("*", "");
    list.replace("`", "");
    Serial.println(list);
  }
  else if (line.equalsIgnoreCase("CLEAR_WIFI")) {
    clearSavedWifiNetworks();
    Serial.println("[CLI] Custom Wi-Fi networks cleared from flash.");
  }
  else if (line.equalsIgnoreCase("START_AP") || line.equalsIgnoreCase("PORTAL")) {
    if (inConfigPortal) {
      Serial.println("[CLI] Setup Hotspot Web Portal is already active at http://192.168.4.1");
    } else {
      Serial.println("[CLI] Launching Wi-Fi Hotspot Web Setup Portal...");
      portalRequestTriggered = true;
    }
  }
  else if (line.equalsIgnoreCase("STOP_AP") || line.equalsIgnoreCase("EXIT_AP")) {
    if (inConfigPortal) {
      Serial.println("[CLI] Stopping Setup Hotspot Web Portal...");
      stopApServer();
      inConfigPortal = false;
      portalLastError = "";
      portalLastAttemptedSsid = "";
      portalLastAttemptedNodeId = "";
      portalNewNodeId = "";
      WiFi.mode(WIFI_STA);
      Serial.println("[CLI] Hotspot stopped. Switched back to Station mode.");
    } else {
      Serial.println("[CLI] AP Portal is not active.");
    }
  }
  else if (line.equalsIgnoreCase("DISCOVER_SERVER")) {
    Serial.println("[CLI] Running dynamic server discovery...");
    bool found = discoverServer(true);
    Serial.printf("[CLI] Discovery result: %s (Server: %s)\n", found ? "SUCCESS" : "FAILED", getServerIp().c_str());
  }
  else if (line.startsWith("SET_SERVER:") || line.startsWith("set_server:")) {
    String ip = line.substring(11);
    ip.trim();
    if (ip.length() > 0) {
      applyDiscoveredServer(ip);
      Serial.printf("[CLI] Server IP set to %s and saved to flash.\n", ip.c_str());
    }
  }
  else if (line.startsWith("SET_NODE:") || line.startsWith("set_node:") ||
           line.startsWith("SET_NODE=") || line.startsWith("set_node=") ||
           line.startsWith("SET_NODE ") || line.startsWith("set_node ")) {
    String id = line.substring(9);
    id.trim();
    int nid = id.toInt();
    if (nid > 0 && nid < 1000) {
      saveNodeId(String(nid));
      Serial.printf("[CLI] Node ID set to %d and saved to flash memory.\n", nid);
    } else {
      Serial.println("[CLI] Usage: SET_NODE:<id> (e.g. SET_NODE:1, SET_NODE:2) where <id> is 1-999");
    }
  }
  else if (line.equalsIgnoreCase("GET_NODE") || line.equalsIgnoreCase("NODE")) {
    Serial.printf("[CLI] Current Node ID: %s\n", getCurrentNodeId().c_str());
  }
  else if (line.startsWith("LED:") || line.startsWith("led:")) {
    String args = line.substring(4);
    int comma = args.indexOf(',');
    String color = (comma >= 0) ? args.substring(0, comma) : args;
    String opt = (comma >= 0) ? args.substring(comma + 1) : "";
    color.trim();
    opt.trim();
    opt.toLowerCase();
    bool blink = (opt == "blink");
    if (color.length() == 0 || (opt.length() > 0 && !blink)) {
      Serial.println("[CLI] Usage: LED:<color>[,blink]  e.g. LED:red, LED:blue,blink, LED:#ff8800, LED:off");
    } else {
      uint8_t r, g, b;
      char canonical[12];
      if (!parseLedColor(color, &r, &g, &b, canonical)) {
        Serial.printf("[CLI] Unknown LED color: '%s'\n", color.c_str());
      } else {
        ledQueueCommand(r, g, b, blink, 60, canonical);
        Serial.printf("[CLI] LED set to %s (%s)\n", canonical, blink ? "blink" : "solid");
      }
    }
  }
  else if (line.equalsIgnoreCase("HELP")) {
    Serial.println("\n=== Serial CLI Commands ===");
    Serial.println("STATUS                         - Show detailed system, WiFi, and Server status");
    Serial.println("SET_NODE:<id>                  - Configure board Node ID in flash (e.g. SET_NODE:2)");
    Serial.println("GET_NODE                       - Show current board Node ID");
    Serial.println("SCAN_WIFI                      - Scan surrounding WiFi networks");
    Serial.println("CONNECT_WIFI:<num|ssid>[,<pw>] - Connect to chosen network and remember in flash");
    Serial.println("ADD_WIFI:<ssid>,<pass>         - Add and remember WiFi network in flash");
    Serial.println("LIST_WIFI                      - List all configured WiFi networks");
    Serial.println("CLEAR_WIFI                     - Clear custom saved WiFi networks");
    Serial.println("START_AP                       - Start Wi-Fi Hotspot Web Setup Portal (192.168.4.1)");
    Serial.println("STOP_AP                        - Stop Wi-Fi Hotspot and return to Station mode");
    Serial.println("DISCOVER_SERVER                - Auto-discover Mosquitto / REST server on LAN");
    Serial.println("SET_SERVER:<ip>                - Manually set Server IPv4 address");
    Serial.println("LED:<color>[,blink]            - Set onboard RGB LED (red/green/blue/.../#rrggbb/off)");
    Serial.println("===========================\n");
  }
  else {
    Serial.printf("[CLI] Unknown command: '%s'. Type HELP for available commands.\n", line.c_str());
  }
}

void handleSerialCli() {
  static String cliBuffer = "";
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\r' || c == '\n') {
      if (cliBuffer.length() > 0) {
        processCliCommand(cliBuffer);
        cliBuffer = "";
      }
    } else {
      cliBuffer += c;
    }
  }
}

// -------------------------------------------------------------
// Arduino Setup & Main Loop
// -------------------------------------------------------------
void setup() {
  Serial.begin(115200);
  while (!Serial && millis() < 3000) { delay(10); }

  Serial.println("\n--- Starting Cucumber ESP32-S2 IoT Firmware ---");
  Serial.println("Features: Multi-WiFi Roaming, NVS Memory, Dynamic IPv4 Server Discovery");

  serverConfigMutex = xSemaphoreCreateMutex();

  // Hardware and network setup
  setup_sensors();
  setup_led();
  setup_wifi();

  // Brief green flash on the onboard RGB LED once WiFi connects (visual cue)
  if (WiFi.status() == WL_CONNECTED) {
    ledApplyState(0, 255, 0, false, 60, "green");
    delay(400);
    ledApplyState(0, 0, 0, false, 60, "off");
  }

  // Skip CA certificate verification for Telegram HTTPS
  secured_client.setInsecure();

  // If Wi-Fi is connected, run dynamic server discovery to locate laptop/server IP
  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("[Setup] Checking server connectivity on local network...");
    discoverServer(false);
  }

  mqttClient.setServer(currentMqttServer.c_str(), currentMqttPort);
  mqttClient.setBufferSize(768); // headroom for command payloads and ping acks
  mqttClient.setCallback(onMqttCommand);

  // Spawn FreeRTOS Task 1: Sensor & MQTT Task (Priority 2, Stack 8KB)
  BaseType_t resSensor = xTaskCreate(
    sensorMqttTask,
    "SensorMqttTask",
    8192,
    NULL,
    2,
    &sensorTaskHandle
  );
  if (resSensor != pdPASS) {
    Serial.println("[FreeRTOS] Failed to create SensorMqttTask!");
  }

#if ENABLE_TELEGRAM_POLLING
  // Spawn FreeRTOS Task 2: Telegram Bot Task (Priority 1, Stack 12KB)
  BaseType_t resBot = xTaskCreate(
    telegramBotTask,
    "TelegramBotTask",
    12288,
    NULL,
    1,
    &telegramTaskHandle
  );
  if (resBot != pdPASS) {
    Serial.println("[FreeRTOS] Failed to create TelegramBotTask!");
  }
#endif

  Serial.println("[System] FreeRTOS tasks started successfully.");
  Serial.println("[System] Ready. Type HELP in Serial Monitor for CLI commands.\n");
}

void loop() {
  // Process incoming CLI commands from Serial monitor
  handleSerialCli();

  // Handle asynchronous request to launch AP setup portal
  if (portalRequestTriggered && !inConfigPortal) {
    portalRequestTriggered = false;
    runConfigPortal();
  }

  // Yield CPU to background FreeRTOS tasks
  vTaskDelay(pdMS_TO_TICKS(100));
}