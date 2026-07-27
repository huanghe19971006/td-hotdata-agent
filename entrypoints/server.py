import sys
from pathlib import Path

import uvicorn

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.logging_setup import setup_logging
from config.settings import ApiConfig, LoggingConfig


def main() -> None:
    setup_logging()
    uvicorn.run(
        "entrypoints.api:app",
        host=ApiConfig.HOST,
        port=ApiConfig.PORT,
        reload=ApiConfig.RELOAD,
        log_level=LoggingConfig.LEVEL.lower(),
        access_log=False,
        log_config=None,
    )


if __name__ == "__main__":
    main()
