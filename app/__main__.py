"""Entrypoint eseguibile dell'orchestratore (python -m app).

Usato dal build PyInstaller e per avvii diretti senza uvicorn CLI.
"""

import uvicorn

from app.main import app

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")