"""Operate one authenticated SQLite connection per data-service TLS session."""
from contextlib import closing
import hmac
import socketserver
import sqlite3

from backend.db._core import open_sqlite
from backend.db.maintenance import checkpoint_database_if_idle
from backend.db.remote_protocol import read_message, send_message


def _authorize_sql(action, first, second, database, source):
    # The application may manage its own schema. It cannot open another file.
    if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH):
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def _cursor_result(cursor):
    return {
        "columns": [column[0] for column in (cursor.description or ())],
        "rows": [tuple(row) for row in cursor] if cursor.description else [],
        "lastrowid": cursor.lastrowid,
        "rowcount": cursor.rowcount,
    }


def _dispatch(connection, database, request):
    op = request["operation"]
    if op == "execute":
        return _cursor_result(connection.execute(request["sql"], request["parameters"]))
    if op == "executemany":
        return _cursor_result(connection.executemany(request["sql"], request["parameters"]))
    if op == "executescript":
        return _cursor_result(connection.executescript(request["sql"]))
    if op == "commit":
        return connection.commit()
    if op == "rollback":
        return connection.rollback()
    if op == "checkpoint":
        return checkpoint_database_if_idle(database)
    raise sqlite3.ProgrammingError("Unknown database operation")


def _error(exc):
    return {"error": {
        "type": type(exc).__name__,
        "message": str(exc),
        "code": getattr(exc, "sqlite_errorcode", None),
        "name": getattr(exc, "sqlite_errorname", None),
    }}


class DataHandler(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(10)
        server = self.server
        try:
            with server.tls.wrap_socket(self.request, server_side=True) as connection:
                with connection.makefile("rb") as stream:
                    request = read_message(stream)
                    key = request.get("key")
                    if (request.get("operation") != "authenticate" or request.get("version") != 1
                            or not isinstance(key, str)
                            or not hmac.compare_digest(key.encode(), server.key)):
                        send_message(connection, _error(sqlite3.OperationalError(
                            "Data service authentication failed"
                        )))
                        return
                    with closing(open_sqlite(server.database)) as database:
                        database.set_authorizer(_authorize_sql)
                        send_message(connection, {"result": None})
                        while True:
                            # Abandoned transactions release their write locks.
                            connection.settimeout(90 if database.in_transaction else None)
                            request = read_message(stream)
                            try:
                                reply = {"result": _dispatch(database, server.database, request)}
                            except sqlite3.Error as exc:
                                reply = _error(exc)
                            send_message(connection, reply)
        except (EOFError, KeyError, AttributeError, TypeError, ValueError, OSError):
            return
