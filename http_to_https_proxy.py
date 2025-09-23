##############################################################
#
# http to https proxy for homeassistant webhooks from udm pro
#
#
##############################################################

import os
import logging
import requests
from urllib.parse import urljoin, urlsplit, urlunsplit
from flask import Flask, request, Response


# Configuration via environment variables
# TARGET_BASE_URL must be an HTTPS URL, e.g. https://api.example.com/
TARGET_BASE_URL = os.getenv("TARGET_BASE_URL", "")
VERIFY_SSL = os.getenv("VERIFY_SSL", "true").lower() not in {"false", "0", "no"}
BIND_HOST = os.getenv("BIND_HOST", "0.0.0.0")
BIND_PORT = int(os.getenv("BIND_PORT", "8080"))
REQUEST_TIMEOUT = float(os.getenv("REQUEST_TIMEOUT", "60"))

# Inbound auth: if REQUIRE_INBOUND_AUTH is true, incoming Authorization must be Bearer INBOUND_BEARER_TOKEN
REQUIRE_INBOUND_AUTH = os.getenv("REQUIRE_INBOUND_AUTH", "false").lower() in {"true", "1", "yes"}
INBOUND_BEARER_TOKEN = os.getenv("INBOUND_BEARER_TOKEN", "")

# Upstream auth: if UPSTREAM_BEARER_TOKEN is set, set Authorization: Bearer <token> for upstream
UPSTREAM_BEARER_TOKEN = os.getenv("UPSTREAM_BEARER_TOKEN", "")


def ensure_https_base_url(raw_base_url: str) -> str:
	if not raw_base_url:
		raise ValueError("TARGET_BASE_URL is required and must be an HTTPS URL")
	parts = urlsplit(raw_base_url)
	if parts.scheme == "":
		# Default to https if scheme missing
		parts = parts._replace(scheme="https")
	elif parts.scheme != "https":
		raise ValueError("TARGET_BASE_URL must use https scheme")
	# Ensure it ends with a slash to make urljoin behavior consistent
	path = parts.path
	if not path.endswith("/"):
		path = path + "/"
	parts = parts._replace(path=path)
	return urlunsplit(parts)


def build_target_url(base_url: str, incoming_path: str, query_string: bytes) -> str:
	joined = urljoin(base_url, incoming_path.lstrip("/"))
	if query_string:
		return f"{joined}?{query_string.decode('utf-8', errors='ignore')}"
	return joined


# Initialize app
app = Flask(__name__)

# Basic logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("https_to_http_proxy")

# Create target URL
try:
	TARGET_BASE_URL = ensure_https_base_url(TARGET_BASE_URL)
	logger.info("Configured TARGET_BASE_URL=%s", TARGET_BASE_URL)
except Exception as exc:
	logger.error("Invalid TARGET_BASE_URL: %s", exc)
	raise


# get bearer token if it exists
def get_bearer_token_from_header(header_value: str) -> str:
	if not header_value:
		return ""
	parts = header_value.split(" ", 1)
	if len(parts) == 2 and parts[0].lower() == "bearer":
		return parts[1]
	return ""

##########################################
# Forward POST operations
##########################################

@app.route("/<path:path>", methods=["GET","POST"])
def forward_post(path: str):
	# Inbound auth check (if required)
	if REQUIRE_INBOUND_AUTH:
		incoming_auth = request.headers.get("Authorization", "")
		incoming_token = get_bearer_token_from_header(incoming_auth)
		if not INBOUND_BEARER_TOKEN or incoming_token != INBOUND_BEARER_TOKEN:
			resp = Response("Unauthorized", status=401)
			resp.headers["WWW-Authenticate"] = "Bearer"
			return resp

	# Construct target URL
	target_url = build_target_url(TARGET_BASE_URL, request.path, request.query_string)

	# Prepare headers
	out_headers = request.headers

	# Manage Authorization header for upstream
	if UPSTREAM_BEARER_TOKEN:
		# Override any inbound auth with the configured upstream bearer token
		out_headers.pop("Authorization", None)
		out_headers["Authorization"] = f"Bearer {UPSTREAM_BEARER_TOKEN}"
	# else: keep inbound Authorization header if present

	# Forward the request over HTTPS
	logger.info("Forwarding %s", request.method)
	if request.method == 'POST':
	    try:
	    	upstream_response = requests.post(
	    		target_url,
	    		json=request.get_json(),
	    		headers=out_headers,
	    		stream=True,
	    		verify=VERIFY_SSL,
	    		timeout=REQUEST_TIMEOUT,
	    	)
	    except requests.RequestException as exc:
	    	logger.exception("Upstream request failed: %s", exc)
	    	return Response(str(exc), status=502)
	elif request.method == 'GET':
	    try:
	    	upstream_response = requests.get(
	    		target_url,
	    		headers=out_headers,
	    		stream=True,
	    		verify=VERIFY_SSL,
	    		timeout=REQUEST_TIMEOUT,
	    	)
	    except requests.RequestException as exc:
	    	logger.exception("Upstream request failed: %s", exc)
	    	return Response(str(exc), status=502)
	else:
		logger.exception("Unsupported request method: %s", request.method )
		return Response("Unsupported", status=502)

	return Response(
		upstream_response.raw.stream(decode_content=False),
		status=upstream_response.status_code,
		headers=upstream_response.headers,
		direct_passthrough=True,
	)


##########################################
# Health check path /healthz
##########################################

@app.route("/healthz", methods=["GET"])
def healthz():
	return Response("ok", status=200)

##########################################
# Start app
##########################################

if __name__ == "__main__":
	app.run(host=BIND_HOST, port=BIND_PORT) 
