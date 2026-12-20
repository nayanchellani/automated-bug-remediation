"""Standalone local Django WSGI demo with an intentional ZeroDivisionError."""
import os
from pathlib import Path
import secrets

from django.conf import settings
from django.core.wsgi import get_wsgi_application
from django.http import JsonResponse
from django.urls import path

import triage
from triage.integrations.django import install

settings.configure(
    SECRET_KEY=secrets.token_urlsafe(48),
    ROOT_URLCONF=__name__,
    ALLOWED_HOSTS=["localhost", "127.0.0.1"],
    MIDDLEWARE=[],
)


def average(request, category):
    """An empty category should have an average of zero."""
    scores = []
    return JsonResponse({"average": sum(scores) / len(scores)})


urlpatterns = [path("average/<slug:category>/", average)]
application = get_wsgi_application()
triage.init(project_root=Path(__file__).parent, environment="demo",
            release=os.getenv("TRIAGE_RELEASE", "django-demo-1"))
install()
