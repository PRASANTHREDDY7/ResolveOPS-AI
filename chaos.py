import os
import subprocess
import sys

# incident name → which service to stop
INCIDENTS = {
    "web_down": "web",
    "app_down": "app",
    "db_down": "db",
    "cache_down": "redis",
}

action = sys.argv[1]

if action == "break":
    incident = sys.argv[2]

    if incident == "config_error":
        wrong_settings = {**os.environ, "REDIS_PORT": "6380"}
        subprocess.run(["docker", "compose", "up", "-d", "app"], env=wrong_settings)
        print("Broke: config_error (app now uses the wrong Redis port 6380)")
    else:
        service = INCIDENTS[incident]
        subprocess.run(["docker", "compose", "stop", service])
        print(f"Broke: {incident} ({service} stopped)")

elif action == "reset":
    subprocess.run(["docker", "compose", "up", "-d"])
    print("Reset: everything is running")