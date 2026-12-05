"""Start the estimator inside a stock python:3.12-slim container (for Docker hosts that cannot build images).

On every container start: download the latest code from GitHub, install OCR + Python packages if needed, run the app.
"""
import io
import os
import shutil
import subprocess
import tarfile
import urllib.request

REPO = os.environ.get("XP_REPO", "xtremepaintspro-cell/xtreme-paints-estimator")
BRANCH = os.environ.get("XP_BRANCH", "main")
APP = "/opt/xp"


def run(cmd):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def fetch_code():
    url = f"https://codeload.github.com/{REPO}/tar.gz/refs/heads/{BRANCH}"
    print("downloading", url, flush=True)
    data = urllib.request.urlopen(url, timeout=120).read()
    new = APP + ".new"
    shutil.rmtree(new, ignore_errors=True)
    os.makedirs(new)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
        for m in tf.getmembers():
            parts = m.name.split("/", 1)
            if len(parts) < 2 or not parts[1]:
                continue
            m.name = parts[1]
            tf.extract(m, new, filter="data")
    shutil.rmtree(APP, ignore_errors=True)
    os.rename(new, APP)


def main():
    try:
        fetch_code()
    except Exception as e:  # keep running the last downloaded version if GitHub is unreachable
        if not os.path.isdir(APP):
            raise
        print("code download failed, using previous copy:", e, flush=True)
    if not shutil.which("tesseract"):
        run(["apt-get", "update"])
        run(["apt-get", "install", "-y", "--no-install-recommends", "tesseract-ocr", "tesseract-ocr-eng"])
    run(["pip", "install", "--no-cache-dir", "-q", "-r", f"{APP}/backend/requirements.txt"])
    os.environ.setdefault("XP_DATA_DIR", "/data")
    os.chdir(APP)
    os.execvp("uvicorn", ["uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000"])


if __name__ == "__main__":
    main()
