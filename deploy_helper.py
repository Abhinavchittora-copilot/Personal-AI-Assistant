import os
import subprocess
from dotenv import dotenv_values

def deploy():
    env_vars = dotenv_values(".env")
    
    bot_token = env_vars.get("TELEGRAM_BOT_TOKEN", "").strip('"\' ')
    owner_id = env_vars.get("TELEGRAM_OWNER_ID", "").strip('"\' ')
    api_key = env_vars.get("GEMINI_API_KEY", "").strip('"\' ')
    flash_model = env_vars.get("GEMINI_FLASH_MODEL", "gemini-2.0-flash").strip('"\' ')
    pro_model = env_vars.get("GEMINI_PRO_MODEL", "gemini-3.1-pro-preview").strip('"\' ')
    gcs_bucket = os.getenv("GCS_BUCKET", "your-gcs-bucket-name")
    
    env_string = (
        f"TELEGRAM_BOT_TOKEN={bot_token},"
        f"TELEGRAM_OWNER_ID={owner_id},"
        f"GEMINI_API_KEY={api_key},"
        f"GEMINI_FLASH_MODEL={flash_model},"
        f"GEMINI_PRO_MODEL={pro_model},"
        f"GCS_BUCKET={gcs_bucket},"
        f"BRAIN_DIR=./Gemini_Brain,"
        f"BOT_MODE=webhook,"
        f"CALENDAR_ENABLED=true,"
        f"CALENDAR_ID=primary"
    )
    
    gcloud = os.getenv("GCLOUD_PATH", "gcloud")
    project_id = os.getenv("GCP_PROJECT_ID", "your-gcp-project-id")
    region = os.getenv("GCP_REGION", "us-central1")
    service_name = "executive-agent"
    image = f"{region}-docker.pkg.dev/{project_id}/{service_name}/{service_name}:latest"
    
    cmd = [
        gcloud, "run", "deploy", service_name,
        "--image", image,
        "--region", region,
        "--platform", "managed",
        "--allow-unauthenticated",
        "--port", "8080",
        "--memory", "512Mi",
        "--cpu", "1",
        "--min-instances", "0",
        "--max-instances", "2",
        "--timeout", "300",
        "--set-env-vars", env_string
    ]
    
    print("Deploying container to Cloud Run with environment variables...")
    result = subprocess.run(cmd, capture_output=True, text=True)
    print(result.stdout)
    if result.stderr:
        print("ERRORS:")
        print(result.stderr)
        
    if result.returncode == 0:
        url_cmd = [gcloud, "run", "services", "describe", service_name, "--region", region, "--format", "value(status.url)"]
        url_res = subprocess.run(url_cmd, capture_output=True, text=True)
        print("SERVICE_URL:", url_res.stdout.strip())

if __name__ == "__main__":
    deploy()
