"""Pruebas de enfa_marketplace.landing.colores (Landing P1). Python puro, sin Frappe ni sitio:

	python3 enfa_marketplace/tests/test_colores.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from enfa_marketplace.landing import colores  # noqa: E402


def _rechaza(parcial, texto):
	try:
		colores.resolver(parcial)
	except ValueError as e:
		assert texto in str(e), (parcial, str(e))
		return
	raise AssertionError(f"no rechazó {parcial!r}")


def test_defaults():
	out = colores.resolver(None)
	for key in ("primario", "secundario", "fondo", "texto"):
		assert out[key] == colores.ENFA[key], (key, out[key])
	assert out["on_primario"] in (colores.WHITE, colores.INK)
	assert out["on_secundario"] in (colores.WHITE, colores.INK)


def test_3digit_normalized():
	out = colores.resolver({"primario": "#abc", "fondo": "#fff", "texto": "#000"})
	assert out["primario"] == "#AABBCC"
	assert out["fondo"] == "#FFFFFF"
	assert out["texto"] == "#000000"


def test_empty_means_enfa_default():
	out = colores.resolver({"primario": None, "fondo": ""})
	assert out["primario"] == "#28BAA4"
	assert out["fondo"] == "#FFFFFF"


def test_invalid_rejected():
	for bad in ("red", "#12", "#12345", "#GGGGGG", "28BAA4", 123, [], {}):
		_rechaza({"primario": bad}, "Color inválido")


def test_low_contrast_rejected():
	_rechaza({"fondo": "#FFFFFF", "texto": "#FFFFFE"}, "Contraste")


def test_contraste_ratio():
	assert round(colores.contraste("#FFFFFF", "#000000"), 2) == 21.0
	assert round(colores.contraste("#FFFFFF", "#FFFFFF"), 2) == 1.0


def test_button_text_better_contrast():
	assert colores.resolver({"primario": "#000000"})["on_primario"] == colores.WHITE
	assert colores.resolver({"primario": "#FFFF00"})["on_primario"] == colores.INK


def test_full_resolve_shape():
	assert set(colores.resolver({"primario": "#28BAA4"})) == {
		"primario",
		"secundario",
		"fondo",
		"texto",
		"on_primario",
		"on_secundario",
	}


if __name__ == "__main__":
	for name, fn in list(globals().items()):
		if name.startswith("test_") and callable(fn):
			fn()
			print("OK", name)
	print("ALL COLOR TESTS PASSED")
