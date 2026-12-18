from flask import Flask, render_template


def create_app(config=None) -> Flask:
    from .api import MAX_REQUEST_BYTES, ScanRequest, api
    from .database import configure_database
    from .detector.email_parser import MAX_BYTES

    app = Flask(__name__)
    app.request_class = ScanRequest
    app.config.update(MAX_CONTENT_LENGTH=MAX_REQUEST_BYTES, MAX_FORM_PARTS=8)
    if config:
        app.config.update(config)
    configure_database(app)
    app.register_blueprint(api)

    @app.get("/")
    def index():
        return render_template("index.html", message_limit=MAX_BYTES)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app
