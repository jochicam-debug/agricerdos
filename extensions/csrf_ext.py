"""
Protección CSRF global (Flask-WTF).

No se declaran exenciones salvo casos documentados: el panel público solo usa GET;
cualquier POST futuro anónimo debería re-evaluar CSRF o usar token propio.
"""
from flask_wtf.csrf import CSRFProtect

csrf = CSRFProtect()
