import logging.config
from pathlib import Path

import yaml

from src.core.config import get_settings
from src.web.app import create_app
from src.web.lifespans import lifespan_app
from src.web.routers.auth import auth_router
from src.web.routers.demo import demo_router
from src.web.routers.health import health_router
from src.web.routers.history import history_router
from src.web.routers.search import search_router
from src.web.routers.users import users_router

with (Path(__file__).resolve().parents[1] / "log-config.yaml").open(
    encoding="utf-8",
) as config_file:
    logging.config.dictConfig(yaml.safe_load(config_file))

settings = get_settings()
routers = (search_router, health_router, auth_router, users_router, history_router, demo_router)
app = create_app(settings, routers, lifespan=lifespan_app)
