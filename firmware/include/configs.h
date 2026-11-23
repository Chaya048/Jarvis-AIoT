#ifndef CONFIGS_H
#define CONFIGS_H

#include <stddef.h>

// WiFi Configuration
// Structure for pre-configured Wi-Fi networks (e.g. Building A, Building B, Hotspots)
struct KnownWifiNetwork {
  const char* ssid;
  const char* password;
};

// ---------------------------------------------------------------------------
// Secrets (Wi-Fi credentials + Telegram bot token)
// Real values live in include/secrets.h which is git-ignored.
// On a fresh clone without secrets.h, placeholder values from
// secrets.example.h are used so the firmware still compiles.
// To configure your board: copy include/secrets.example.h -> include/secrets.h
// and fill in your own credentials.
// ---------------------------------------------------------------------------
#if defined(__has_include)
#  if __has_include("secrets.h")
#    define CN466_HAVE_SECRETS_H 1
#  endif
#endif

#if defined(CN466_HAVE_SECRETS_H)
#  include "secrets.h"
#else
#  warning "include/secrets.h not found - using placeholder credentials from include/secrets.example.h (copy secrets.example.h to secrets.h)"
#  include "secrets.example.h"
#endif

// Wi-Fi Hotspot (AP Mode) Web Configuration Portal Settings
// Base SSID for the setup hotspot (the board automatically appends its unique MAC address suffix, e.g. "Cucumber-Setup-3A4F")
const char* AP_SSID = "Cucumber-Setup";
const char* AP_PASSWORD = ""; // Open network for seamless initial setup
const unsigned long WIFI_CONNECT_TIMEOUT_MS = 10000; // 10 seconds before starting AP portal

// Onboard WS2812 RGB LED (single pixel on the Cucumber RIS board)
#define RGB_LED_PIN 18
#define RGB_LED_COUNT 1

// Dynamic Server & MQTT Discovery Configuration
// UDP discovery port used by backend discovery service and ESP32
const int  DISCOVERY_PORT = 5005;
#define ENABLE_AUTO_SERVER_DISCOVERY true

// Default fallback IP address of the machine running Mosquitto & REST API in Docker.
// If auto-discovery is enabled, this is automatically updated at runtime when the laptop
// moves to another Wi-Fi network and obtains a new LAN IPv4.
const char* MQTT_SERVER = "192.168.1.35";
const int   MQTT_PORT = 1883;
const char* TOPIC_SENSORS = "/cn466/data";
const char* NODE_ID = "1";

// Optional: Telegram numeric user/chat ID from @userinfobot to restrict access.
// If set to empty string "", commands from all chats will be accepted.
#define CHAT_ID ""

// Set to true to poll for incoming Telegram commands directly on the ESP32.
// Default is false: the backend Python AI agent owns the bot token and polls
// Telegram itself; polling the same token from both sides causes HTTP 409
// Conflict. Set back to true only if the backend bot is not running.
#define ENABLE_TELEGRAM_POLLING false

// REST API Configuration (for ESP32 firmware Telegram bot REST API sensor queries)
const char* REST_HOST = "192.168.1.35";
const int   REST_PORT = 5000;

#endif // CONFIGS_H
