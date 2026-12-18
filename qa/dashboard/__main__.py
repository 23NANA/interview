from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".venv/dashboard"))

import uvicorn
from .server import app

uvicorn.run(app, host="127.0.0.1", port=20130, access_log=False)
