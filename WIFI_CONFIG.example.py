# Copy this file to WIFI_CONFIG.py on the Pico W and fill in your network.
# WIFI_CONFIG.py is gitignored so your secrets never leak.

SSID = "your-network"
PSK  = "your-password"

# Optional: override the URL the Pico fetches PNGs from in HTTP mode.
# Default (if this is omitted) is baked into main.py — point it at your own
# fork's gh-pages deployment if you publish your own renders.
# BASE_URL = "https://yourname.github.io/himekuri/himekuri"
