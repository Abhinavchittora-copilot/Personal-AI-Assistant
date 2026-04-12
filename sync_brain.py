"""One-time script: Download latest brain files from GCS to local Gemini_Brain/."""

import os
from pathlib import Path
from google.cloud import storage

BUCKET_NAME = os.getenv("GCS_BUCKET", "your-gcs-bucket-name")
PREFIX = "Gemini_Brain"
LOCAL_DIR = Path("./Gemini_Brain")


def sync_from_gcs():
    project_id = os.getenv("GCP_PROJECT_ID", "your-gcp-project-id")
    client = storage.Client(project=project_id)
    bucket = client.bucket(BUCKET_NAME)

    blobs = list(client.list_blobs(bucket, prefix=f"{PREFIX}/"))
    if not blobs:
        print(f"No files found in gs://{BUCKET_NAME}/{PREFIX}/")
        return

    for blob in blobs:
        # Get relative path (e.g., "TASKS.md" or "CRM/Rahul.md")
        rel_path = blob.name[len(PREFIX) + 1:]  # strip "Gemini_Brain/"
        if not rel_path:
            continue

        local_path = LOCAL_DIR / rel_path
        local_path.parent.mkdir(parents=True, exist_ok=True)
        blob.download_to_filename(str(local_path))
        print(f"  ✅ {rel_path} ({blob.size} bytes)")

    print(f"\nDone — {len(blobs)} files synced to {LOCAL_DIR.resolve()}")


if __name__ == "__main__":
    sync_from_gcs()
