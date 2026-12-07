import os
import subprocess
import time
import urllib.request
import urllib.error

def check_service_status(service: str) -> str:
    """Check if a service container is running. service must be one of: web, app, db, redis."""
    result = subprocess.run(
        ["docker", "inspect", "-f", "{{.State.Status}}", service],
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def get_service_logs(service: str, lines: int = 10) -> str:
    """Get the last log lines of a service. service must be one of: web, app, db, redis."""
    result = subprocess.run(
        ["docker", "logs", service, "--tail", str(lines)],
        capture_output=True,
        text=True,
    )
    return result.stdout + result.stderr

def check_website() -> str:
    """Open the website like a user would. Returns the HTTP status code and how long it took."""
    start = time.time()
    try:
        with urllib.request.urlopen("http://localhost:8080", timeout=10) as response:
            code = response.status
    except urllib.error.HTTPError as error:
        code = error.code
    except Exception as error:
        return f"Website unreachable: {error}"
    seconds = round(time.time() - start, 1)
    return f"HTTP {code}, took {seconds}s"

def check_health() -> str:
    """Ask the app for its health report: is the database up, is the cache (redis) up."""
    try:
        with urllib.request.urlopen("http://localhost:8000/health", timeout=10) as response:
            return response.read().decode()
    except urllib.error.HTTPError as error:
        return error.read().decode()
    except Exception as error:
        return f"App unreachable: {error}"
ALLOWED_SERVICES = ["web", "app", "db", "redis"]

GOOD_CONFIG = {
    "DATABASE_URL": "postgresql://resolveops:resolveops@db:5432/company",
    "REDIS_HOST": "redis",
    "REDIS_PORT": "6379",
}


def check_app_config() -> str:
    """Compare the app's settings with the known good settings. Use this when a service is running but the app still cannot reach it."""
    result = subprocess.run(
        ["docker", "inspect", "-f", "{{range .Config.Env}}{{println .}}{{end}}", "app"],
        capture_output=True,
        text=True,
    )
    current = {}
    for line in result.stdout.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            current[key] = value

    problems = []
    for key, good_value in GOOD_CONFIG.items():
        if current.get(key) != good_value:
            problems.append(f"{key} is '{current.get(key)}' but should be '{good_value}'")

    if not problems:
        return "App config is correct."
    return "App config has errors: " + "; ".join(problems)



def restart_service(service):
    if service not in ALLOWED_SERVICES:
        return f"BLOCKED: '{service}' is not an allowed service"
    result = subprocess.run(
        ["docker", "restart", service],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return f"Restart failed: {result.stderr.strip()}"
    return f"Restarted {service}"

def restore_config() -> str:
    project_folder = os.path.dirname(os.path.abspath(__file__))
    good_settings = {key: value for key, value in os.environ.items() if key != "REDIS_PORT"}
    result = subprocess.run(
        ["docker", "compose", "up", "-d", "app"],
        cwd=project_folder,
        env=good_settings,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return f"Restore failed: {result.stderr.strip()}"
    return "Restored the app config to the known good settings"


# quick test: runs only when you do "python3 tools.py"
if __name__ == "__main__":
    for service in ["web", "app", "db", "redis"]:
        print(service, "→", check_service_status(service))

    print("\nwebsite →", check_website())
    print("health  →", check_health())

    print("\n--- app logs ---")
    print(get_service_logs("app", 5))