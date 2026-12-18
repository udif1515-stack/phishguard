"""HTTP input validation and response formatting for the local detector."""

import json
from io import BytesIO
from pathlib import Path

from flask import Blueprint, Request, current_app, request
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import (
    BadRequest, HTTPException, RequestEntityTooLarge, UnsupportedMediaType,
)

from . import repository
from .detector import ScanError, scan_email, scan_file
from .detector.email_parser import MAX_BYTES, MessageTooLarge
from .detector.engine import EmptyMessage, UnsupportedFileType, validate_message

api = Blueprint("api", __name__, url_prefix="/api")
MAX_REQUEST_BYTES = 2 * MAX_BYTES


class ScanRequest(Request):
    """Keep multipart uploads in memory under the application request cap."""

    def _get_file_stream(
        self, total_content_length, content_type, filename=None, content_length=None
    ):
        return BytesIO()


def _error(code, message):
    return {"error": {"code": code, "message": message}}


@api.app_errorhandler(HTTPException)
def http_error(error):
    # Routing errors such as 405 happen before Flask selects a blueprint.
    if not request.path.startswith("/api/"):
        return error
    response = error.get_response()
    code, message = {
        400: ("invalid_request", "Provide one non-empty JSON text field or one multipart file."),
        405: ("method_not_allowed", "This endpoint does not support that method."),
        413: ("request_too_large", "The request exceeds the HTTP size or form limits."),
        415: ("unsupported_media_type", "Use application/json or multipart/form-data."),
    }.get(error.code, ("http_error", error.name))
    response.data = json.dumps(_error(code, message))
    response.content_type = "application/json"
    return response


@api.errorhandler(Exception)
def unexpected_error(error):
    if isinstance(error, HTTPException):
        return http_error(error)
    # Exception details can include user-controlled input.
    current_app.logger.error("Unexpected API failure.")
    if request.endpoint == "api.scan":
        return _error("scan_failed", "The scan could not be completed."), 500
    return _error("request_failed", "The request could not be completed."), 500


@api.errorhandler(SQLAlchemyError)
def storage_unavailable(error):
    current_app.logger.error("Scan history database operation failed.")
    if request.endpoint == "api.scan":
        return _error("save_failed", "Could not confirm that the scan was saved. Check history before retrying."), 503
    return _error("history_unavailable", "Scan history is temporarily unavailable."), 503


@api.after_request
def disable_api_cache(response):
    response.cache_control.no_store = True
    return response


@api.errorhandler(ScanError)
def scan_error(error):
    if isinstance(error, MessageTooLarge):
        return _error("message_too_large", "The message exceeds 1 MiB."), 413
    if isinstance(error, UnsupportedFileType):
        return _error("unsupported_file_type", "Upload a .txt or .eml file."), 415
    if isinstance(error, EmptyMessage):
        return _error("empty_message", "The message cannot be empty."), 400
    return _error("invalid_message", "Cannot parse the message within the supported limits."), 422


def _unique_fields(pairs):
    # JSON decoders normally keep only the last occurrence of a repeated key.
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise BadRequest()
    return fields


def _scan_json():
    try:
        payload = json.loads(request.get_data(cache=False), object_pairs_hook=_unique_fields)
        if not isinstance(payload, dict) or set(payload) != {"text"}:
            raise BadRequest()
        text = payload["text"]
        if not isinstance(text, str):
            raise BadRequest()
        data = text.encode("utf-8")
    except (ValueError, RecursionError) as error:
        raise BadRequest() from error
    validate_message(data)
    return scan_email(data)


def _scan_upload():
    uploads = request.files.getlist("file")
    if request.form or set(request.files) != {"file"} or len(uploads) != 1:
        raise BadRequest()
    upload = uploads[0]
    if not upload.filename or not upload.filename.strip():
        raise BadRequest()
    result = scan_file(upload.filename, stream=upload.stream)
    return result, Path(upload.filename).suffix[1:].upper()


@api.post("/scan")
def scan():
    if request.content_length is not None and request.content_length > MAX_REQUEST_BYTES:
        raise RequestEntityTooLarge()
    if request.args or request.content_length == 0 or (
        request.content_length is None and not request.mimetype
    ):
        raise BadRequest()
    if request.mimetype == "application/json":
        result = _scan_json()
        input_type = "Text"
    elif request.mimetype == "multipart/form-data":
        result, input_type = _scan_upload()
    else:
        raise UnsupportedMediaType()
    if not result["checks_performed"]:
        raise ScanError()
    scan_id = repository.save_scan(current_app.extensions["database"], input_type, result)
    return {**result, "scan_id": scan_id}


def _page_number(key, default, maximum):
    values = request.args.getlist(key)
    if not values:
        return default
    value = values[0]
    if (len(values) != 1 or len(value) > len(str(maximum)) or not value.isascii()
            or not value.isdecimal() or not 1 <= int(value) <= maximum):
        raise ValueError()
    return int(value)


@api.get("/history")
def history():
    try:
        if set(request.args) - {"page", "per_page"}:
            raise ValueError()
        page = _page_number("page", 1, 1_000_000)
        per_page = _page_number("per_page", 10, 50)
    except ValueError:
        return _error("invalid_pagination", "Use page 1–1000000 and per_page 1–50."), 400
    return repository.history(current_app.extensions["database"], page, per_page)


@api.get("/history/<scan_id>")
def history_detail(scan_id):
    if (scan_id.isascii() and scan_id.isdecimal() and len(scan_id) <= 10
            and 1 <= int(scan_id) <= 2_147_483_647):
        result = repository.get_scan(current_app.extensions["database"], int(scan_id))
        if result is not None:
            return result
    return _error("scan_not_found", "Scan not found."), 404


@api.get("/stats")
def stats():
    return repository.stats(current_app.extensions["database"])
