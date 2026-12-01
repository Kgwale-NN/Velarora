"""SQLite DB-API subset used by Velarora over a verified TLS connection."""
import os
import socket
import sqlite3
import ssl
from urllib.parse import urlsplit

from backend.db.remote_protocol import read_message, result_or_raise, send_message
from backend.db.remote_rows import RemoteCursor


class RemoteConnection:
    @classmethod
    def from_environment(cls, address):
        target = urlsplit(f"//{address}")
        if (not target.hostname or not target.port or target.username or target.password
                or target.path or target.query or target.fragment):
            raise ValueError("VELARORA_DATA_ADDRESS must contain a host and port")
        key = os.getenv("VELARORA_DATA_KEY", "")
        if len(key) < 32:
            raise ValueError("VELARORA_DATA_KEY must contain at least 32 characters")
        context = ssl.create_default_context(cafile=os.getenv("VELARORA_DATA_CA") or None)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        try:
            with socket.create_connection((target.hostname, target.port), timeout=10) as raw:
                # TLS takes ownership of the underlying socket.
                connection = context.wrap_socket(raw, server_hostname=target.hostname)
        except OSError as exc:
            raise sqlite3.OperationalError("Cannot connect to the Velarora data service") from exc
        connection.settimeout(60)
        client = cls(connection)
        try:
            client._request("authenticate", version=1, key=key)
        except BaseException:
            client.close()
            raise
        return client

    def __init__(self, connection):
        self._connection = connection
        self._stream = connection.makefile("rb")
        self.closed = False

    def _request(self, operation, **data):
        if self.closed:
            raise sqlite3.ProgrammingError("Cannot use a closed database connection")
        try:
            send_message(self._connection, {"operation": operation, **data})
            response = read_message(self._stream)
        except (EOFError, ValueError, OSError) as exc:
            self.close()
            raise sqlite3.OperationalError("Lost connection to the Velarora data service") from exc
        return result_or_raise(response)

    def execute(self, sql, parameters=()):
        return RemoteCursor(self._request("execute", sql=sql, parameters=parameters))

    def executemany(self, sql, parameters):
        return RemoteCursor(self._request("executemany", sql=sql, parameters=list(parameters)))

    def executescript(self, sql):
        return RemoteCursor(self._request("executescript", sql=sql))

    def checkpoint_if_idle(self):
        return self._request("checkpoint")

    def commit(self):
        self._request("commit")

    def rollback(self):
        self._request("rollback")

    def close(self):
        self.closed = True
        self._stream.close()
        self._connection.close()

    def __enter__(self):
        return self

    def __exit__(self, error_type, error, traceback):
        if self.closed:
            return
        if error_type is None:
            try:
                self.commit()
            except sqlite3.Error:
                if not self.closed:
                    self.rollback()
                raise
        else:
            self.rollback()
