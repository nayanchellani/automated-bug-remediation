"""Local Flask demo with an intentional KeyError."""
import os
from pathlib import Path

from flask import Flask
import triage
from triage.integrations.flask import install

app = Flask(__name__)
triage.init(project_root=Path(__file__).parent, environment="demo",
            release=os.getenv("TRIAGE_RELEASE", "flask-demo-1"))
install(app)


@app.get("/profile/<username>")
def profile(username):
    """Return a null email when the profile does not have one."""
    user = {"name": username}
    return {"email": user["email"]}
