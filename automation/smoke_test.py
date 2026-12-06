import argparse
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

import httpx

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / "automation" / "jobfit-intake.n8n.json"


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def wait_for(client, url, process):
    deadline = monotonic() + 25
    while monotonic() < deadline and process.poll() is None:
        try:
            if client.get(url).is_success:
                return
        except httpx.HTTPError:
            pass
        sleep(0.2)
    raise RuntimeError(f"Service did not start at {url}")


def wait_for_webhook(client, url, job):
    deadline = monotonic() + 30
    while monotonic() < deadline:
        response = client.post(url, json=job)
        if response.status_code != 404:
            return response
        sleep(0.5)
    raise RuntimeError(f"Published webhook did not register at {url}")


@contextmanager
def service(command, environment, cwd, log):
    with log.open("w+") as output:
        process = subprocess.Popen(command, env=environment, cwd=cwd, stdout=output, stderr=subprocess.STDOUT)
        try:
            yield process
        except Exception:
            output.seek(0)
            print(output.read()[-4000:], file=sys.stderr)
            raise
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def smoke_test(n8n: str, folder: Path):
    backend_port, n8n_port = free_port(), free_port()
    while n8n_port == backend_port:
        n8n_port = free_port()
    backend_url = f"http://127.0.0.1:{backend_port}"
    n8n_url = f"http://127.0.0.1:{n8n_port}"
    token = secrets.token_urlsafe(32)
    backend_environment = {
        **os.environ, "JOBFIT_MODE": "demo", "JOBFIT_DB_PATH": str(folder / "jobfit.sqlite3"),
        "JOBFIT_GMAIL_CLIENT_ID": "", "JOBFIT_GMAIL_CLIENT_SECRET": "", "JOBFIT_AUTOMATION_TOKEN": token,
    }
    n8n_environment = {
        **os.environ, "N8N_USER_FOLDER": str(folder), "N8N_ENCRYPTION_KEY": secrets.token_hex(32),
        "N8N_LISTEN_ADDRESS": "127.0.0.1", "N8N_HOST": "127.0.0.1", "N8N_PORT": str(n8n_port),
        "N8N_DIAGNOSTICS_ENABLED": "false", "N8N_PERSONALIZATION_ENABLED": "false",
        "N8N_VERSION_NOTIFICATIONS_ENABLED": "false", "N8N_RUNNERS_BROKER_PORT": str(free_port()),
    }
    workflow = json.loads(WORKFLOW.read_text())
    webhook, node, *_rest = workflow["nodes"]
    node["parameters"]["url"] = f"{backend_url}/api/automation/intake"
    workflow_file = folder / "workflow.json"
    workflow_file.write_text(json.dumps(workflow))
    credentials_file = folder / "test-credentials.json"
    credential = webhook["credentials"]["httpHeaderAuth"]
    credentials_file.write_text(json.dumps([{
        **credential, "type": "httpHeaderAuth", "data": {"name": "X-JobFit-Token", "value": token},
    }]))
    credentials_file.chmod(0o600)

    def n8n_command(*args):
        result = subprocess.run([n8n, *args], cwd=folder, env=n8n_environment, capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise RuntimeError((result.stdout + result.stderr)[-4000:])

    n8n_command("import:credentials", f"--input={credentials_file}")
    credentials_file.unlink()
    n8n_command("import:workflow", f"--input={workflow_file}")
    n8n_command("publish:workflow", f"--id={workflow['id']}")
    with ExitStack() as resources:
        backend = resources.enter_context(service([
            sys.executable, "-m", "uvicorn", "jobfit.main:create_app", "--factory",
            "--host", "127.0.0.1", "--port", str(backend_port),
        ], backend_environment, ROOT / "backend", folder / "backend.log"))
        workflow_server = resources.enter_context(service([n8n, "start"], n8n_environment, folder, folder / "n8n.log"))
        client = resources.enter_context(httpx.Client(timeout=20, trust_env=False))
        wait_for(client, f"{backend_url}/api/health", backend)
        wait_for(client, f"{n8n_url}/healthz/readiness", workflow_server)
        corpus = json.loads((ROOT / "evaluation" / "synthetic_cases.json").read_text())
        client.put(f"{backend_url}/api/profile", json={
            "confirmed": True, "needs_sponsorship": "yes", "facts": corpus["profile"],
        }).raise_for_status()
        job = corpus["jobs"][0]["job"]
        url = f"{n8n_url}/webhook/{webhook['parameters']['path']}"
        denied = wait_for_webhook(client, url, job)
        assert denied.status_code in {401, 403}, (denied.status_code, denied.text)
        headers = {"X-JobFit-Token": token}
        invalid = client.post(url, json={**job, "stage": "applied"}, headers=headers)
        assert invalid.status_code == 422, (invalid.status_code, invalid.text)
        accepted = client.post(url, json=job, headers=headers)
        assert accepted.status_code == 201, (accepted.status_code, accepted.text)
        result = accepted.json()
        assert result["status"] == "queued_for_review" and result["sponsorship_status"] == "not_supported", result
        repeated = client.post(url, json=job, headers=headers)
        assert repeated.status_code == 200 and repeated.json()["status"] == "previously_saved", repeated.text
        record, = client.get(f"{backend_url}/api/jobs").json()
        assert record["id"] == result["application_id"] == repeated.json()["application_id"]
        assert record["stage"] == "discovered" and record["applied_at"] is None
        assert record["intake_review"] == "pending"
        reviewed = client.post(f"{backend_url}/api/jobs/{record['id']}/review-intake").json()
        assert reviewed["intake_review"] == "reviewed" and reviewed["applied_at"] is None
    print("n8n webhook authenticated, queued one posting, blocked duplicates and completed manual review.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--n8n", default="n8n")
    options = parser.parse_args()
    executable = shutil.which(options.n8n)
    if executable is None:
        parser.error("n8n must be on PATH or provided using --n8n")
    with TemporaryDirectory(prefix="jobfit-n8n-") as directory:
        smoke_test(executable, Path(directory))
