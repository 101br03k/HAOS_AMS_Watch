"""Constants for AMS Watch."""
DOMAIN = "ams_watch"

CONF_CLIENT_ID = "client_id"
CONF_CLIENT_SECRET = "client_secret"
CONF_TOKEN_URL = "token_url"
CONF_AUDIENCE = "audience"
CONF_WATCHLIST = "watchlist"
CONF_THRESHOLD = "threshold_minutes"
CONF_SCAN_INTERVAL = "scan_interval_minutes"

DEFAULT_THRESHOLD = 120
DEFAULT_SCAN_INTERVAL = 10

API_URL = "https://api.schiphol.nl/public/public-flights/v4/flights"
EVENT_INBOUND = "ams_watch_inbound"
DONE_STATES = {"LND", "FIB", "ARR", "DIV", "CNX"}
PAGE_SIZE = 20
MAX_PAGES = 40
