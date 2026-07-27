from __future__ import annotations

from typing import Any

import pymysql

from config.settings import DatabaseConfig, DatabaseProfile, resolve_secret_value


class DatabaseConnectionError(RuntimeError):
    pass


def _build_connection_kwargs(profile: DatabaseProfile) -> dict[str, Any]:
    return {
        "host": profile.host,
        "port": profile.port,
        "user": resolve_secret_value(profile.user, variable_name=f"DB_{profile.name.upper()}_USER"),
        "password": resolve_secret_value(profile.password, variable_name=f"DB_{profile.name.upper()}_PASSWORD"),
        "database": profile.database,
        "charset": profile.charset,
        "connect_timeout": profile.connect_timeout_seconds,
        "cursorclass": pymysql.cursors.DictCursor,
        "autocommit": True,
    }


def connect_mysql(profile_name: str | None = None) -> pymysql.Connection:
    profile = DatabaseConfig.get_profile(profile_name)
    try:
        return pymysql.connect(**_build_connection_kwargs(profile))
    except Exception as exc:
        raise DatabaseConnectionError(
            f"Failed to connect MySQL profile={profile.name} dsn={profile.masked_dsn}: {exc}"
        ) from exc


def ping_mysql(profile_name: str | None = None) -> dict[str, Any]:
    profile = DatabaseConfig.get_profile(profile_name)
    with connect_mysql(profile.name) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT DATABASE() AS current_db, VERSION() AS mysql_version")
            row = cursor.fetchone() or {}
    return {
        "profile": profile.name,
        "dsn": profile.masked_dsn,
        "current_db": row.get("current_db"),
        "mysql_version": row.get("mysql_version"),
    }
