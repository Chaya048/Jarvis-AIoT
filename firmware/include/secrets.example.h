#ifndef SECRETS_EXAMPLE_H
#define SECRETS_EXAMPLE_H

// ---------------------------------------------------------------------------
// Placeholder credentials template.
// Copy this file to include/secrets.h (same folder) and fill in real values.
// secrets.h is git-ignored so your credentials never reach GitHub.
// ---------------------------------------------------------------------------

// List of pre-configured Wi-Fi networks.
// The board will automatically connect to whichever known network is in range.
// Additional networks can also be added dynamically via Telegram or Serial and saved to NVS.
const KnownWifiNetwork KNOWN_WIFI_NETWORKS[] = {
  {"YOUR_WIFI_SSID", "YOUR_WIFI_PASSWORD"},
};
const size_t KNOWN_WIFI_NETWORKS_COUNT = sizeof(KNOWN_WIFI_NETWORKS) / sizeof(KNOWN_WIFI_NETWORKS[0]);

// Default / fallback network credentials for backwards compatibility
const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// Telegram Bot token from @BotFather
#define BOT_TOKEN "YOUR_TELEGRAM_BOT_TOKEN"

#endif // SECRETS_EXAMPLE_H
