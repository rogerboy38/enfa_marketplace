"""Framing headers (instructions-26121715): the quote widget may be framed by any carrier site; everything else
stays SAMEORIGIN. Runs as an after_request hook, so it travels with the app; an nginx in front must not add its own
X-Frame-Options for /widget/ (it would win over this)."""

RUTAS_INCRUSTABLES = ("/widget/",)
RUTAS_EXACTAS_INCRUSTABLES = ("/widget", "/transportista-no-encontrado")  # unknown slug lands here inside the iframe


def incrustable(ruta):
	return (ruta or "").startswith(RUTAS_INCRUSTABLES) or (ruta or "").rstrip("/") in RUTAS_EXACTAS_INCRUSTABLES


def encabezados_marco(response=None, request=None):
	if response is None or request is None:
		return
	if incrustable(request.path):
		response.headers.pop("X-Frame-Options", None)
		response.headers["Content-Security-Policy"] = "frame-ancestors *"
	elif "X-Frame-Options" not in response.headers:
		response.headers["X-Frame-Options"] = "SAMEORIGIN"
