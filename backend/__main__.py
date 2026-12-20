"""Lancement : python -m backend"""
import logging

import uvicorn

from . import config

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s : %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
print(f"\n  Interface : http://{config.HOST}:{config.PORT}\n")
uvicorn.run("backend.app:app", host=config.HOST, port=config.PORT, access_log=False)
