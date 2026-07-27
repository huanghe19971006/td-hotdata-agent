from __future__ import annotations

import logging

from config.settings import BASE_DIR, DatabaseConfig
from core.db.mysql import connect_mysql

logger = logging.getLogger(__name__)


INIT_SCHEMA_PATH = BASE_DIR / "core" / "db" / "init_schema.sql"


def _load_schema_statements() -> list[str]:
    sql_text = INIT_SCHEMA_PATH.read_text(encoding="utf-8")
    return [statement.strip() for statement in sql_text.split(";") if statement.strip()]


def ensure_database_schema() -> None:
    if not DatabaseConfig.AUTO_CREATE_TABLES:
        logger.info(
            "Skipping database schema initialization because DB_AUTO_CREATE_TABLES is disabled. profile=%s",
            DatabaseConfig.ACTIVE_PROFILE,
        )
        return

    profile = DatabaseConfig.get_profile()
    statements = _load_schema_statements()
    logger.info(
        "Initializing MySQL schema from sql file. profile=%s dsn=%s file=%s statements=%s",
        profile.name,
        profile.masked_dsn,
        INIT_SCHEMA_PATH,
        len(statements),
    )
    with connect_mysql(profile.name) as connection:
        with connection.cursor() as cursor:
            for statement in statements:
                cursor.execute(statement)
        connection.commit()
    logger.info(
        "MySQL schema initialization completed. profile=%s file=%s statements=%s",
        profile.name,
        INIT_SCHEMA_PATH,
        len(statements),
    )
