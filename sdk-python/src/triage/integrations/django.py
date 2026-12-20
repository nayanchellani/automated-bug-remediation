"""Capture unhandled Django request exceptions at the framework boundary."""
import sys

from django.core.signals import got_request_exception

from .. import capture_exception


def _report(sender, request, **kwargs):
    # Django emits the signal inside its except block without passing the exception.
    exc = sys.exc_info()[1]
    if exc is None:
        return
    try:
        match = getattr(request, "resolver_match", None)
        route = getattr(match, "route", None)
        capture_exception(exc, route="/" + route.lstrip("/") if route is not None else None,
                          method=request.method)
    except Exception:
        # Keep Django's normal logging and 500 response intact.
        return


def install():
    """Register the receiver once per process, even across repeated AppConfig.ready calls."""
    got_request_exception.connect(_report, dispatch_uid="triage.django.request_exception")
