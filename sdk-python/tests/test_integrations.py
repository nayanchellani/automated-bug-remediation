"""Framework tests run only when their optional dependencies are installed."""
from importlib.util import find_spec
import unittest
from unittest.mock import patch


@unittest.skipUnless(find_spec("flask"), "Flask is optional")
class FlaskIntegration(unittest.TestCase):
    def test_app_scope_and_error_handling(self):
        from flask import Flask
        from triage.integrations import flask

        app = Flask(__name__)
        other = Flask("other")
        flask.install(app)
        flask.install(app)

        @app.get("/broken/<name>")
        @other.get("/broken/<name>")
        def broken(name):
            raise ValueError("boom")

        @app.get("/handled")
        def handled():
            raise KeyError()

        @app.errorhandler(KeyError)
        def handle_error(exc):
            return "handled", 400

        with patch.object(flask, "capture_exception") as report:
            self.assertEqual(other.test_client().get("/broken/user").status_code, 500)
            client = app.test_client()
            self.assertEqual(client.get("/handled").status_code, 400)
            self.assertEqual(client.get("/missing").status_code, 404)
            report.assert_not_called()
            self.assertEqual(client.get("/broken/user?key=private").status_code, 500)
            report.assert_called_once()
            self.assertIsInstance(report.call_args.args[0], ValueError)
            self.assertEqual(report.call_args.kwargs, {"route": "/broken/<name>", "method": "GET"})
            report.side_effect = RuntimeError("sender failed")
            app.config["PROPAGATE_EXCEPTIONS"] = True
            with self.assertRaisesRegex(ValueError, "boom"):
                client.get("/broken/user")


@unittest.skipUnless(find_spec("django"), "Django is optional")
class DjangoIntegration(unittest.TestCase):
    def test_signal_preserves_exception(self):
        from types import SimpleNamespace
        from django.core.signals import got_request_exception
        from triage.integrations import django

        django.install()
        django.install()
        request = SimpleNamespace(resolver_match=SimpleNamespace(route="items/<int:id>/"), method="POST")
        with patch.object(django, "capture_exception") as report:
            got_request_exception.send(sender=None, request=request)
            report.assert_not_called()
            try:
                raise ValueError("boom")
            except ValueError as exc:
                got_request_exception.send(sender=None, request=request)
                report.assert_called_once_with(exc, route="/items/<int:id>/", method="POST")
                report.side_effect = RuntimeError("sender failed")
                got_request_exception.send(sender=None, request=request)
