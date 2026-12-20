"""Capture unhandled Flask request exceptions without replacing error handlers."""
from flask import got_request_exception, request

from .. import capture_exception


def _report(sender, exception, **kwargs):
    try:
        rule = request.url_rule
        capture_exception(exception, route=rule.rule if rule else None, method=request.method)
    except Exception:
        # A telemetry failure must never interrupt Flask's exception processing.
        return


def install(app):
    """Connect once per Flask application, including applications built by factories."""
    got_request_exception.connect(_report, sender=app)
