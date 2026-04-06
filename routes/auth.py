"""Rutas de autenticación (/login, /logout)."""
from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from db.connection import db_conn
from utils.security import safe_redirect_target

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        if not email or len(email) > 254:
            flash("Credenciales inválidas.", "danger")
            return redirect(url_for("auth.login"))

        with db_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, email, password_hash, role, active FROM users WHERE email=%s",
                    (email,),
                )
                u = cur.fetchone()

                if (not u) or (not u["active"]) or (
                    not check_password_hash(u["password_hash"], password)
                ):
                    flash("Credenciales inválidas.", "danger")
                    return redirect(url_for("auth.login"))

                cur.execute(
                    """
                    SELECT farm_id
                    FROM user_farms
                    WHERE user_id=%s
                    ORDER BY is_default DESC, farm_id ASC
                    LIMIT 1
                    """,
                    (u["id"],),
                )
                row = cur.fetchone()
                if not row:
                    flash("Usuario sin granja asignada.", "warning")
                    return redirect(url_for("auth.login"))

        session.clear()
        session["user_id"] = int(u["id"])
        session["email"] = u["email"]
        session["role"] = u["role"]
        session["farm_id"] = int(row["farm_id"])

        # Evitar open-redirect: solo rutas relativas del mismo sitio
        raw_next = request.args.get("next")
        next_url = safe_redirect_target(raw_next)
        return redirect(next_url or url_for("dash.index"))

    return render_template("login.html")


@auth_bp.route("/logout", methods=["GET", "POST"])
def logout():
    """
    Cierre de sesión solo por POST (compatible con CSRF).
    GET /logout no altera la sesión: redirige al dashboard si hay usuario,
    o al login si no (p. ej. bookmark antiguo); evita logout CSRF por enlace.
    """
    if request.method == "POST":
        session.clear()
        return redirect(url_for("auth.login"))
    if session.get("user_id"):
        return redirect(url_for("dash.dashboard"))
    return redirect(url_for("auth.login"))
