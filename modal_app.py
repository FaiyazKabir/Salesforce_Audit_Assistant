import os
import modal

# Define Modal App
app = modal.App("sf-flow-documenter")

# Define Container Image with Debian Slim, Python 3.12, Node.js, Chromium, Mermaid CLI & Playwright
image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("nodejs", "npm", "unzip", "curl", "chromium")
    .env({
        "PUPPETEER_SKIP_CHROMIUM_DOWNLOAD": "true",
        "PUPPETEER_SKIP_DOWNLOAD": "true",
        "PUPPETEER_EXECUTABLE_PATH": "/usr/bin/chromium"
    })

    .run_commands(
        "npm install -g @mermaid-js/mermaid-cli",
    )
    .pip_install_from_requirements("requirements.txt")
    .run_commands(
        "playwright install chromium",
        "playwright install-deps chromium",
    )
    .add_local_dir("app", remote_path="/root/app")
    .add_local_dir("alembic", remote_path="/root/alembic")
    .add_local_file("alembic.ini", remote_path="/root/alembic.ini")
)




# Use local .env file secrets if available, or fall back to Modal named secrets
secrets_list = []
if os.path.exists(".env"):
    secrets_list.append(modal.Secret.from_dotenv())
else:
    secrets_list.append(modal.Secret.from_name("sf-flow-documenter-secrets"))


@app.function(
    image=image,
    secrets=secrets_list,
    timeout=300,
    min_containers=0,
)
@modal.concurrent(max_inputs=10)
@modal.asgi_app()
def fastapi_app():
    from app.main import app as web_app
    return web_app
