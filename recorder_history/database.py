"""Database connections and dialect-specific behavior for Recorder."""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

REQUIRED = {
    "states": {"state_id", "metadata_id", "state", "old_state_id", "attributes_id",
               "last_updated_ts", "attributes", "context_id_bin", "context_user_id_bin",
               "context_parent_id_bin"},
    "states_meta": {"metadata_id", "entity_id"},
    "state_attributes": {"attributes_id", "shared_attrs"},
}
SCHEMA_ERROR = "Nieobsługiwany schemat bazy Recorder."


class RequestError(ValueError):
    pass


class DatabaseError(RuntimeError):
    pass


class SQLite:
    name = "SQLite"
    byte_cast = "BLOB"

    def __init__(self, path):
        self.path = path

    def identity(self):
        stat = self.path.stat()
        return self.name, stat.st_dev, stat.st_ino

    @contextmanager
    def transaction(self, write):
        mode = "rw" if write else "ro"
        try:
            with closing(sqlite3.connect(f"{self.path.as_uri()}?mode={mode}", uri=True, timeout=5)) as db, db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys = ON")
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                for table, required in REQUIRED.items():
                    columns = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
                    if not required <= columns:
                        raise RequestError(SCHEMA_ERROR)
                yield SQLiteSession(db)
        except (sqlite3.Error, OSError) as error:
            raise DatabaseError(f"Błąd SQLite ({getattr(error, 'sqlite_errorname', 'plik bazy')}).") from None


class SQLiteSession:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, params=()):
        with closing(self.connection.execute(sql, params)) as cursor:
            return cursor.fetchall(), cursor.rowcount

    def stream(self, sql, params):
        return closing(self.connection.execute(sql, params))


class MariaDB:
    name = "MariaDB"
    byte_cast = "BINARY"

    def __init__(self, options):
        self.host = options.get("mariadb_host", "core-mariadb")
        self.port = options.get("mariadb_port", 3306)
        self.database = options.get("mariadb_database", "homeassistant")
        self.user = options.get("mariadb_user", "homeassistant")
        self.password = options.get("mariadb_password", "")
        self.tls = options.get("mariadb_tls", False)

    def identity(self):
        return self.name, self.host, self.port, self.database

    @contextmanager
    def transaction(self, write):
        import pymysql

        try:
            connection = pymysql.connect(
                host=self.host, port=self.port, database=self.database, user=self.user,
                password=self.password, charset="utf8mb4", autocommit=False,
                connect_timeout=5, read_timeout=120, write_timeout=30,
                ssl_disabled=not self.tls, ssl_verify_cert=self.tls, ssl_verify_identity=self.tls,
            )
            with closing(connection):
                session = MariaSession(connection)
                session.execute("SET SESSION innodb_lock_wait_timeout = 5")
                session.execute("SET TRANSACTION ISOLATION LEVEL " +
                                ("SERIALIZABLE" if write else "REPEATABLE READ"))
                session.execute("START TRANSACTION" if write else
                                "START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
                try:
                    session.validate(self.database)
                    yield session
                    connection.commit()
                except BaseException:
                    if connection.open:
                        connection.rollback()
                    raise
        except pymysql.MySQLError as error:
            code = error.args[0] if error.args and isinstance(error.args[0], int) else "połączenie"
            raise DatabaseError(f"Błąd MariaDB ({code}).") from None


class MariaSession:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, params=()):
        from pymysql.cursors import DictCursor

        with self.connection.cursor(DictCursor) as cursor:
            cursor.execute(sql.replace("?", "%s"), tuple(params))
            return cursor.fetchall(), cursor.rowcount

    @contextmanager
    def stream(self, sql, params):
        from pymysql.cursors import SSDictCursor

        with self.connection.cursor(SSDictCursor) as cursor:
            cursor.execute(sql.replace("?", "%s"), tuple(params))
            yield cursor

    def validate(self, database):
        for table, required in REQUIRED.items():
            rows, _ = self.execute("""
                SELECT c.COLUMN_NAME AS name, t.ENGINE AS engine
                FROM information_schema.COLUMNS c
                JOIN information_schema.TABLES t USING (TABLE_SCHEMA, TABLE_NAME)
                WHERE c.TABLE_SCHEMA = ? AND c.TABLE_NAME = ?
            """, (database, table))
            if not required <= {row["name"] for row in rows} or any(
                row["engine"] != "InnoDB" for row in rows
            ):
                raise RequestError(SCHEMA_ERROR + " MariaDB wymaga tabel InnoDB.")


def from_options(options, config_root):
    if options.get("backend", "sqlite") == "mariadb":
        return MariaDB(options)
    root = Path(config_root).resolve()
    path = (root / options["database"]).resolve()
    if not path.is_relative_to(root) or path == root:
        raise ValueError("Ścieżka SQLite musi wskazywać plik w katalogu konfiguracji Home Assistant.")
    return SQLite(path)
