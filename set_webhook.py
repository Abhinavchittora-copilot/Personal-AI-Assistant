import requests
from dotenv import dotenv_values

env = dotenv_values(".env")
bot_token = env.get("TELEGRAM_BOT_TOKEN", "").strip("\"' ")
url = env.get("CLOUD_RUN_URL", "").strip("\"' ")

if not url:
    print("ERROR: Set CLOUD_RUN_URL in your .env file")
    exit(1)

print("Setting webhook...")
res = requests.post(f"https://api.telegram.org/bot{bot_token}/setWebhook?url={url}/webhook")
print(res.json())

print("Testing health...")
try:
    health = requests.get(f"{url}/health", timeout=10)
    print("Health:", health.text)
except Exception as e:
    print("Health check failed:", e)
