"""API precios pizarra Rosario."""
from flask import Blueprint, jsonify

from utils.cereales import cereales_rosario_payload

cereales_bp = Blueprint("cereales", __name__)


@cereales_bp.route("/api/cereales-rosario")
def api_cereales_rosario():
    payload, status = cereales_rosario_payload()
    return jsonify(payload), status
