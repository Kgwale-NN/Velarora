"""Run Velarora's SQLite data tier on a dedicated, private network host."""
import argparse
import os
from pathlib import Path
import socketserver
import ssl
from threading import BoundedSemaphore

from backend.db.data_session import DataHandler


class DataServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 128

    def __init__(self, address, database, tls, key):
        self.database = database
        self.tls = tls
        self.key = key.encode()
        self._slots = BoundedSemaphore(128)
        super().__init__(address, DataHandler)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9443)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--cert", type=Path, required=True)
    parser.add_argument("--tls-key", type=Path, required=True)
    args = parser.parse_args()
    key = os.getenv("VELARORA_DATA_KEY", "")
    if len(key) < 32:
        parser.error("set VELARORA_DATA_KEY to a generated secret of at least 32 characters")
    database = args.database.resolve()
    database.parent.mkdir(parents=True, exist_ok=True)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(args.cert, args.tls_key)
    with DataServer((args.bind, args.port), database, tls, key) as server:
        print(f"Velarora database service listening on {args.bind}:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
