# Triage Engine Python SDK

Requires Python 3.10 or newer. The SDK uses only the standard library at runtime. FastAPI and Uvicorn are demo dependencies. Install the distribution from PyPI with `python -m pip install triage-engine-sdk`. The Python import is `triage`. For local development use `python -m pip install ./sdk-python` from the repository root.

Point the SDK at a running [Triage Engine backend](https://github.com/nayanchellani/automated-bug-remediation#local-setup). Set `TRIAGE_URL` to the API base URL (default `http://localhost:8000`). Use a telemetry key for `TRIAGE_API_KEY`. For source uploads only, set `TRIAGE_UPLOAD_KEY` in a trusted environment and run `python -m triage.cli push --release build-123` from your project root. Use the same release when initializing the SDK.

## Local demo

Start the [Docker stack](https://github.com/nayanchellani/automated-bug-remediation#local-setup). Create a telemetry key and an upload key for the same project in **API Keys & Telemetry**. Keep the upload key private.

Run PowerShell from the repository root. Use a fresh release ID each time you upload new source. The example uses PowerShell 7 masked prompts.

```powershell
python -m venv demo-app-python/.venv
$python = (Resolve-Path demo-app-python/.venv/Scripts/python.exe).Path
& $python -m pip install ./sdk-python -r demo-app-python/requirements.txt
$env:TRIAGE_URL = 'http://localhost:8000'
$env:TRIAGE_RELEASE = 'python-demo-1'
$env:TRIAGE_UPLOAD_KEY = Read-Host 'Private upload key' -MaskInput
Push-Location demo-app-python
try {
    & $python -m triage.cli push --release $env:TRIAGE_RELEASE
} finally {
    Pop-Location
    Remove-Item Env:TRIAGE_UPLOAD_KEY
}
$env:TRIAGE_API_KEY = Read-Host 'Telemetry key' -MaskInput
& $python -m uvicorn app:app --app-dir demo-app-python --port 8010
```

Open `http://localhost:8010/key` or `http://localhost:8010/attribute` for intentional HTTP 500 responses. `/task` starts a failing background task. `/manual` reports a handled exception. Review **Runtime Incidents** in the dashboard and select **Generate AI Fix**. Python verification checks syntax, new undefined names and edit scope without running patches.

## Integrating an application

```python
import triage

triage.init(project_root=".", environment="production", release="build-123")

try:
    process_order()
except Exception as error:
    triage.capture_exception(error)
    raise
```

Set `TRIAGE_API_KEY` and optionally `TRIAGE_URL` in the process environment. Use HTTPS outside localhost. The Python client does not load `.env` files. Set `project_root` to the directory used for `triage push --release build-123`. It defaults to the current working directory.

For FastAPI, add `app.add_middleware(TriageMiddleware)` from `triage.integrations.asgi`. Call `triage.init()` inside the running event loop during startup to capture unhandled asyncio failures. Initialize in each worker after forking. See the [demo](https://github.com/nayanchellani/automated-bug-remediation/blob/main/demo-app-python/app.py). Report an exception manually only if the application handles it. The middleware already captures escaping HTTP exceptions and re-raises them. It never reads request bodies.

The first event queues immediately. Repeats accumulate for one second. A daemon thread sends batches. The queue drops the oldest entry past 100 pending deliveries. `triage.flush(timeout=2)` drains batches and returns false on failure or timeout. The normal exit handler and uncaught main-thread exception hook attempt a final flush. Delivery is best effort.

The SDK removes common email and token patterns. Do not put sensitive values in exception messages. The CLI supports simple nested `.gitignore` rules, globs and negations. It does not implement every Git pattern. Inspect the source directory before uploading. Filename filters cannot find secrets embedded in source.

## Flask

Install the SDK in the Flask application's environment. In your application factory, after creating `app`, connect the [Flask receiver](https://github.com/nayanchellani/automated-bug-remediation/blob/main/sdk-python/src/triage/integrations/flask.py) to that application.

```python
import triage
from triage.integrations.flask import install

triage.init(project_root=".", release="build-123")
install(app)
```

See the [Flask signal reference](https://flask.palletsprojects.com/en/stable/api/#flask.got_request_exception). The [Flask demo](https://github.com/nayanchellani/automated-bug-remediation/blob/main/demo-app-flask/app.py) uses a profile route that raises a KeyError. Flask handles the HTTP response. Exceptions handled by an application error handler generally do not trigger Flask's unhandled exception signal. Use manual capture for those errors.

## Django

In an installed Django application's `apps.py`, register the [Django receiver](https://github.com/nayanchellani/automated-bug-remediation/blob/main/sdk-python/src/triage/integrations/django.py) in your existing `AppConfig.ready()` method.

```python
def ready(self):
    import triage
    from django.conf import settings
    from triage.integrations.django import install

    triage.init(project_root=settings.BASE_DIR, release="build-123")
    install()
```

See the [Django signal reference](https://docs.djangoproject.com/en/5.2/ref/signals/#got-request-exception). The [standalone Django demo](https://github.com/nayanchellani/automated-bug-remediation/blob/main/demo-app-django/app.py) registers the receiver after Django setup and deliberately divides by zero. The receiver reads the current exception synchronously during Django's signal. Exceptions handled inside views or middleware need manual capture.

Both integrations use the framework's `got_request_exception` signal. Repeated installation is safe. The route field uses a matched route template when available. Request bodies, cookies and query parameters are never read by these receivers. Exception messages and stack traces can still contain sensitive values. Initialize once per worker after forking. If your process manager preloads the application, defer `triage.init()` to its post-fork worker hook.

## Tests

After installing the wheel in an isolated environment, run `python -m unittest discover -s sdk-python/tests -v` from the repository root. The backend contract test reads a recorded payload. The optional native integration tests use Flask and Django from their demo requirements files. Neither framework is a runtime dependency of the SDK.

The backend's [live tests](https://github.com/nayanchellani/automated-bug-remediation/blob/main/backend/tests/test_python_sdk.py) need the SDK and all three demo directories beside the backend directory, Flask and Django installed in the test environment, a disposable PostgreSQL test database and `TRIAGE_LIVE_DEMO=1`. Each test uploads its demo snapshot and sends demo code to Gemini. Provider usage can incur charges. Tests drop mapped tables in the test database.
