"""Paleta y contraste de las landings (Landing P1, instructions-26122401). Python puro: sin frappe, importable desde
una prueba sin sitio.

None y "" significan "usar el color ENFA por defecto"; cualquier otro valor debe ser un color #RRGGBB (se aceptan 3
dígitos y se normalizan a 6; todo lo demás, incluidos valores que no son texto, es ValueError con MSG_INVALIDO). El
contraste texto/fondo sigue WCAG 2.x (luminancia relativa; mínimo 4.5:1)."""

import re

HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
HEX3_RE = re.compile(r"^#[0-9a-fA-F]{3}$")
ENFA = {"primario": "#28BAA4", "secundario": "#FD7A55", "fondo": "#FFFFFF", "texto": "#212529"}
INK = "#212529"
WHITE = "#FFFFFF"
MIN_CONTRASTE = 4.5
MSG_INVALIDO = "Color inválido: usa formato #RRGGBB (se aceptan 3 dígitos y se normalizan a 6)."
MSG_CONTRASTE = "Contraste insuficiente entre texto y fondo: se requiere al menos 4.5:1."


def _normalizar(valor):
	"""#RRGGBB en mayúsculas; #RGB se expande. Solo se llama con valores no vacíos (resolver)."""
	if not isinstance(valor, str):
		raise ValueError(MSG_INVALIDO)
	v = valor.strip()
	if HEX_RE.match(v):
		return v.upper()
	if HEX3_RE.match(v):
		r, g, b = v[1], v[2], v[3]
		return ("#" + r + r + g + g + b + b).upper()
	raise ValueError(MSG_INVALIDO)


def _luminancia(hex6):
	v = hex6.lstrip("#")
	r, g, b = (int(v[i : i + 2], 16) / 255.0 for i in (0, 2, 4))

	def lin(c):
		return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

	return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contraste(a, b):
	"""Razón de contraste WCAG entre dos colores (1.0 a 21.0)."""
	la = _luminancia(_normalizar(a))
	lb = _luminancia(_normalizar(b))
	hi, lo = max(la, lb), min(la, lb)
	return (hi + 0.05) / (lo + 0.05)


def _on_color(fondo):
	"""Color de texto para un botón sobre `fondo`: blanco o tinta, el que contraste más."""
	return WHITE if contraste(WHITE, fondo) >= contraste(INK, fondo) else INK


def resolver(parcial=None):
	"""Paleta completa a partir de un dict parcial {primario, secundario, fondo, texto}: faltantes y vacíos toman el
	color ENFA; se añaden on_primario y on_secundario. ValueError si un color es inválido o el contraste
	texto/fondo baja de MIN_CONTRASTE."""
	p = parcial or {}
	out = {}
	for key in ("primario", "secundario", "fondo", "texto"):
		raw = p.get(key)
		out[key] = _normalizar(raw) if raw not in (None, "") else ENFA[key]
	if contraste(out["texto"], out["fondo"]) < MIN_CONTRASTE:
		raise ValueError(MSG_CONTRASTE)
	out["on_primario"] = _on_color(out["primario"])
	out["on_secundario"] = _on_color(out["secundario"])
	return out
