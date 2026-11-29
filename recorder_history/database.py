"""Database connections and dialect-specific behavior for Recorder."""

import sqlite3
from contextlib import closing, contextmanager, nullcontext
from pathlib import Path

REQUIRED = {
    "states": {"state_id", "metadata_id", "state", "old_state_id", "attributes_id",
               "last_updated_ts", "attributes", "context_id_bin", "context_user_id_bin",
               "context_parent_id_bin"},
    "states_meta": {"metadata_id", "entity_id"},
    "state_attributes": {"attributes_id", "shared_attrs"},
}


class RequestError(ValueError):
    pass


class DatabaseError(RuntimeError):
    pass


class DatabaseConnectionLost(DatabaseError):
    pass


class SQLite:
    name = "SQLite"
    byte_cast = "BLOB"

    def __init__(self, path):
        self.path = path

    def identity(self):
        stat = self.path.stat()
        return self.name, stat.st_dev, stat.st_ino

    def catalog_key(self):
        return self.name, str(self.path)

    @contextmanager
    def transaction(self, write, control=None, finalize=True):
        mode = "rw" if write else "ro"
        try:
            with closing(sqlite3.connect(f"{self.path.as_uri()}?mode={mode}", uri=True, timeout=5)) as db:
                hook = control.connection(db.interrupt) if control else nullcontext()
                with hook:
                    if control:
                        db.set_progress_handler(lambda: int(control.cancelled.is_set()), 1000)
                    try:
                        db.row_factory = sqlite3.Row
                        db.execute("PRAGMA foreign_keys = ON")
                        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                        for table, required in REQUIRED.items():
                            columns = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
                            if not required <= columns:
                                raise RequestError("unsupportedSchema")
                        yield SQLiteSession(db)
                        if control:
                            if finalize:
                                control.finish()
                            else:
                                control.check()
                        db.commit()
                    except BaseException:
                        db.set_progress_handler(None, 0)
                        db.rollback()
                        raise
        except (sqlite3.Error, OSError) as error:
            if control:
                control.check()
            raise DatabaseError(f"SQLite: {getattr(error, 'sqlite_errorname', 'database file')}") from None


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
        self.analysis_timeout = options.get("mariadb_analysis_timeout", 600)

    def identity(self):
        return self.name, self.host, self.port, self.database

    catalog_key = identity

    def connect(self, timeout=120):
        import pymysql

        return pymysql.connect(
            host=self.host, port=self.port, database=self.database, user=self.user,
            password=self.password, charset="utf8mb4", autocommit=False,
            connect_timeout=5, read_timeout=timeout, write_timeout=min(30, timeout),
            ssl_disabled=not self.tls, ssl_verify_cert=self.tls, ssl_verify_identity=self.tls,
        )

    def interrupt(self, thread_id):
        import pymysql

        try:
            with closing(self.connect(timeout=5)) as connection, connection.cursor() as cursor:
                # Terminate only this job's dedicated session, including its uncommitted transaction.
                cursor.execute("KILL CONNECTION %s", (thread_id,))
        except pymysql.MySQLError as error:
            if not error.args or error.args[0] != 1094:
                raise

    @contextmanager
    def transaction(self, write, control=None, finalize=True):
        import pymysql

        try:
            timeout = self.analysis_timeout if control else 120
            with self.connect(timeout=timeout) as connection:
                thread_id = connection.thread_id()
                hook = control.connection(lambda: self.interrupt(thread_id)) if control else nullcontext()
                with hook:
                    session = MariaSession(connection)
                    try:
                        session.execute("SET SESSION innodb_lock_wait_timeout = 5")
                        session.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                        session.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT" if write else
                                        "START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
                        session.validate(self.database)
                        yield session
                        if control:
                            if finalize:
                                control.finish()
                            else:
                                control.check()
                        if control and write and not finalize:
                            # A cancellation either interrupts the batch or waits for this commit.
                            with control.lock:
                                control.check()
                                connection.commit()
                        else:
                            connection.commit()
                    except BaseException:
                        if connection.open and not (control and control.cancelled.is_set()):
                            connection.rollback()
                        raise
        except pymysql.MySQLError as error:
            if control:
                control.check()
            code = error.args[0] if error.args and isinstance(error.args[0], int) else "connection"
            if write and code == 1020:
                raise RequestError("stalePreview") from None
            error_type = DatabaseConnectionLost if code in (2006, 2013, 2055) else DatabaseError
            raise error_type(f"MariaDB: {code}") from None


class MariaSession:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, params=()):
        from pymysql.cursors import DictCursor

        with self.connection.cursor(DictCursor) as cursor:
            cursor.execute(sql.replace("?", "%s"), tuple(params))
            return cursor.fetchall(), cursor.rowcount

    def optimize_table(self, table):
        from pymysql.cursors import DictCursor

        identifier = "`" + table.replace("`", "``") + "`"
        with self.connection.cursor(DictCursor) as cursor:
            cursor.execute(f"OPTIMIZE TABLE {identifier}")
            return cursor.fetchall()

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
                raise RequestError("requiresInnoDB")


def from_options(options, config_root):
    if options.get("backend", "sqlite") == "mariadb":
        return MariaDB(options)
    root = Path(config_root).resolve()
    path = (root / options["database"]).resolve()
    if not path.is_relative_to(root) or path == root:
        raise ValueError("The SQLite path must point to a file in the Home Assistant configuration directory.")
    return SQLite(path)
