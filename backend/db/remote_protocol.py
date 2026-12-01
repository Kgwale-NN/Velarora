"""Encode bounded SQLite requests and responses for the TLS data service."""
import base64
import json
import sqlite3
import struct

MAX_MESSAGE_BYTES = 64 * 1024 * 1024


def _encode_bytes(value):
    if isinstance(value, bytes):
        return {"$bytes": base64.b64encode(value).decode("ascii")}
    raise TypeError(f"Unsupported database value type: {type(value).__name__}")


def _decode_bytes(value):
    if set(value) == {"$bytes"}:
        return base64.b64decode(value["$bytes"], validate=True)
    return value


def send_message(connection, message):
    payload = json.dumps(message, default=_encode_bytes, separators=(",", ":")).encode()
    if len(payload) > MAX_MESSAGE_BYTES:
        raise ValueError("Database message exceeds the size limit")
    connection.sendall(struct.pack("!I", len(payload)))
    connection.sendall(payload)


def read_message(stream):
    header = stream.read(4)
    if len(header) != 4:
        raise EOFError("Database connection closed")
    size = struct.unpack("!I", header)[0]
    if not 0 < size <= MAX_MESSAGE_BYTES:
        raise ValueError("Invalid database message size")
    payload = stream.read(size)
    if len(payload) != size:
        raise EOFError("Incomplete database message")
    return json.loads(payload, object_hook=_decode_bytes)


def result_or_raise(response):
    if "error" in response:
        details = response["error"]
        error_type = {
            "IntegrityError": sqlite3.IntegrityError,
            "ProgrammingError": sqlite3.ProgrammingError,
            "DataError": sqlite3.DataError,
            "NotSupportedError": sqlite3.NotSupportedError,
            "InterfaceError": sqlite3.InterfaceError,
            "DatabaseError": sqlite3.DatabaseError,
        }.get(details["type"], sqlite3.OperationalError)
        error = error_type(details["message"])
        if details.get("code") is not None:
            error.sqlite_errorcode = details["code"]
            error.sqlite_errorname = details["name"]
        raise error
    return response["result"]
