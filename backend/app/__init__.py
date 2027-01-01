import logging
import os
from flask import Flask, jsonify
from flask_cors import CORS
from sqlalchemy import text
from app.config import Config
from app.extensions import db, jwt, migrate

def create_app(config_override=None):
    app = Flask(__name__); app.config.from_object(Config)
    if config_override: app.config.update(config_override)
    app.config["DEBUG"] = False
    if not app.config.get("TESTING"): Config.validate()
    # Load model modules so create_all and Alembic see organizations. Do not `import app`
    # here: this function's local name `app` is the Flask instance.
    from app.models import Organization, OrganizationMembership  # noqa: F401
    db.init_app(app); migrate.init_app(app, db); jwt.init_app(app)
    def auth_error(code, message): return jsonify(error={"code":code,"message":message,"details":{}}),401
    jwt.unauthorized_loader(lambda _: auth_error("AUTH_REQUIRED","Authentication is required."))
    jwt.invalid_token_loader(lambda _: auth_error("INVALID_TOKEN","Authentication is invalid."))
    jwt.expired_token_loader(lambda *_: auth_error("TOKEN_EXPIRED","Authentication has expired."))
    origins = app.config.get("FRONTEND_ORIGINS") or ([app.config["FRONTEND_ORIGIN"]] if app.config.get("FRONTEND_ORIGIN") else [])
    CORS(app, origins=origins, supports_credentials=False)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    from app.api.v1.routes import api; app.register_blueprint(api, url_prefix="/api/v1")
    # AI + SMS/USSD integration (Claude scope): /api/v1/ai/*, /api/v1/messaging/*, /api/v1/integrations/status
    from app.integrations.bootstrap import init_integrations; init_integrations(app)
    @app.get("/health")
    def health():
        db.session.execute(text("SELECT 1"))
        return jsonify(data={"status": "ok", "database": "up"}, meta={})
    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if os.environ.get("FLASK_ENV") == "production" or os.environ.get("FUNDBRIDGE_ENV") == "production":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response
    @app.errorhandler(ValueError)
    def value_error(err): return jsonify(error={"code": str(err), "message": "The request could not be completed.", "details": {}}), 400
    @app.errorhandler(PermissionError)
    def permission_error(err):
        code=str(err); status=401 if code == "INVALID_CREDENTIALS" else 403
        return jsonify(error={"code": code, "message": "Authentication failed." if status == 401 else "You are not authorized to perform this action.", "details": {}}), status
    @app.errorhandler(404)
    def not_found(_): return jsonify(error={"code":"NOT_FOUND","message":"Resource not found.","details":{}}),404
    return app
