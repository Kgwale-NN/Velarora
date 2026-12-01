"""Deploy ROOT.war to a temporary Tomcat instance and test the three-tier path."""
import argparse
from contextlib import ExitStack, closing
from io import BytesIO
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from uuid import uuid4
from xml.etree import ElementTree as ET

import requests
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.core.tls_certificate import generate_self_signed_cert  # noqa: E402
from backend.db.remote import RemoteConnection  # noqa: E402


def free_port():
    with closing(socket.socket()) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def launch(stack, folder, name, command, env):
    log = stack.enter_context((folder / f"{name}.log").open("w", encoding="utf-8"))
    process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)

    def stop():
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    stack.callback(stop)
    return process


def prepare_tomcat(home, folder, port, cert, key):
    base = folder / "tomcat"
    shutil.copytree(home / "conf", base / "conf")
    for directory in ("webapps", "temp", "logs", "work"):
        (base / directory).mkdir()
    shutil.copyfile(ROOT / "dist" / "war" / "ROOT.war", base / "webapps" / "ROOT.war")
    descriptor = base / "conf" / "server.xml"
    document = ET.parse(descriptor)
    server = document.getroot()
    server.set("port", "-1")
    service = server.find("Service")
    for existing in service.findall("Connector"):
        service.remove(existing)
    connector = ET.Element("Connector", {
        "port": str(port), "address": "127.0.0.1", "protocol": "HTTP/1.1",
        "SSLEnabled": "true", "scheme": "https", "secure": "true",
    })
    tls = ET.SubElement(connector, "SSLHostConfig")
    ET.SubElement(tls, "Certificate", certificateFile=str(cert), certificateKeyFile=str(key))
    service.insert(0, connector)
    document.write(descriptor, encoding="utf-8", xml_declaration=True)
    return base


def wait_for_session(client, base, processes):
    for _ in range(120):
        if any(process.poll() is not None for process in processes):
            raise RuntimeError("A tier exited during startup")
        try:
            response = client.get(base + "/api/session", timeout=3)
            if response.ok:
                return response
        except (requests.ConnectionError, requests.Timeout):
            pass
        time.sleep(0.5)
    raise RuntimeError("The deployed application did not respond")


def expect(response, status=200):
    if response.status_code != status:
        raise AssertionError(f"{response.request.method} {response.request.path_url}: "
                             f"expected {status}, got {response.status_code}")
    return response


def verify_database(database, key, cert, port):
    # Use the data adapter directly to exercise SQLite-specific behavior.
    os.environ.update(VELARORA_DATA_KEY=key, VELARORA_DATA_CA=str(cert))
    with closing(RemoteConnection.from_environment(f"127.0.0.1:{port}")) as connection:
        connection.execute("CREATE TEMP TABLE smoke (id INTEGER PRIMARY KEY, payload BLOB)")
        with connection:
            row = connection.execute(
                "INSERT INTO smoke VALUES (?, ?) RETURNING *", (1, b"\x00\x80\xff")
            ).fetchone()
            assert dict(row) == {"id": 1, "payload": b"\x00\x80\xff"}
        try:
            with connection:
                connection.execute("INSERT INTO smoke VALUES (2, X'00')")
                connection.execute("INSERT INTO smoke VALUES (1, X'00')")
        except sqlite3.IntegrityError as exc:
            assert exc.sqlite_errorcode & 255 == sqlite3.SQLITE_CONSTRAINT
        else:
            raise AssertionError("The duplicate ID should fail")
        assert connection.execute("SELECT count(*) FROM smoke").fetchone()[0] == 1
        try:
            connection.execute("ATTACH DATABASE ':memory:' AS other")
        except sqlite3.DatabaseError:
            pass
        else:
            raise AssertionError("The data service accepted a second database")

    os.environ["VELARORA_DATA_KEY"] = secrets.token_urlsafe(48)
    try:
        with closing(RemoteConnection.from_environment(f"127.0.0.1:{port}")):
            raise AssertionError("The data service accepted the wrong key")
    except sqlite3.OperationalError as exc:
        assert "authentication failed" in str(exc)
    os.environ["VELARORA_DATA_KEY"] = key
    os.environ.pop("VELARORA_DATA_CA")
    try:
        with closing(RemoteConnection.from_environment(f"127.0.0.1:{port}")):
            raise AssertionError("The data service was accepted without its trusted certificate")
    except sqlite3.OperationalError as exc:
        assert isinstance(exc.__cause__, OSError)

    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as saved:
        assert saved.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert saved.execute("SELECT student_number, display_name FROM student_roster").fetchone() == (
            "222222222", "Updated Demo Student"
        )


def verify_web(client, base, bootstrap, password, check_exam):
    login = expect(client.get(base + "/admin/login", timeout=15))
    assert "<title>Velarora</title>" in login.text
    for asset in re.findall(r'(?:src|href)="(/admin/assets/[^"]+)"', login.text):
        assert expect(client.get(base + asset, timeout=15)).content
    assert "/admin/assets/" in login.text
    assert expect(client.get(base + "/design-assets/computer-lab2.jpg", timeout=15)).content
    assert expect(client.get(base + "/", allow_redirects=False, timeout=15), 303).headers[
        "location"
    ] == "/admin/login"
    assert any(cookie.secure for cookie in client.cookies if cookie.name == "velarora_session")

    def sign_in(email, csrf):
        return expect(client.post(base + "/api/login", headers={"X-CSRF-Token": csrf},
                                  json={"email": email, "password": password}, timeout=15)).json()

    admin = sign_in("deployment-admin@example.test", bootstrap["csrf"])
    assert admin["user"]["role"] == "admin"
    headers = {"X-CSRF-Token": admin["csrf"]}
    classroom_id = expect(client.post(base + "/api/admin/classrooms", headers=headers,
                          json={"name": "Deployment Test Room"}, timeout=15), 201).json()["id"]
    agents = []
    if check_exam:
        for name in ("Target PC", "Other PC"):
            pc = expect(client.post(base + "/api/admin/workstations/computers", headers=headers,
                        json={"name": name, "classroom_id": classroom_id}, timeout=15), 201).json()
            configuration = expect(client.post(base + "/api/admin/workstations/provision",
                headers=headers, json={"computer_id": pc["id"], "server_url": base,
                                       "pause_screen": True}, timeout=15)).json()
            agents.append({"Authorization": "Bearer " + configuration["token"]})
    teacher_email = "deployment-teacher@example.test"
    expect(client.post(base + "/api/admin/users", headers=headers,
                       json={"username": "Deployment Teacher", "email": teacher_email,
                             "password": password}, timeout=15), 201)
    expect(client.post(base + "/api/logout", headers=headers, timeout=15))
    session = expect(client.get(base + "/api/session", timeout=15)).json()
    teacher = sign_in(teacher_email, session["csrf"])
    assert teacher["user"]["role"] == "teacher"
    headers = {"X-CSRF-Token": teacher["csrf"]}
    students = base + "/api/teacher/students"
    student = {"student_number": "222222222", "display_name": "Demo Student", "password": password}
    expect(client.post(students, json=student, headers=headers, timeout=15), 201)
    response = expect(client.get(students, timeout=15)).json()
    student_id = response[0]["id"]
    expect(client.put(f"{students}/{student_id}", json={"student_number": "222222222",
                      "display_name": "Updated Demo Student"}, headers=headers, timeout=15))
    assert expect(client.get(students, timeout=15)).json()[0]["display_name"] == "Updated Demo Student"
    if check_exam:
        verify_exam(client, base, headers, classroom_id, agents, password)


def verify_exam(client, base, teacher, classroom_id, agents, password):
    def post(path, headers, data):
        return expect(client.post(base + path, headers=headers, json=data, timeout=25)).json()

    def heartbeat(agent, **sample):
        return post("/api/workstation/heartbeat", agent,
                    {"capture_capable": True, "pause_screen": True, **sample})

    expect(client.put(base + "/api/teacher/policy", headers=teacher,
        json={"mode": "blocklist", "processes": ["notepad.exe"]}, timeout=15))
    room = {"classroom_id": classroom_id}
    target, other = agents
    post("/api/teacher/exam/start", teacher, room)
    try:
        for _ in range(50):
            before = heartbeat(target)
            if before["student_signin"]:
                break
            time.sleep(0.5)
        else:
            raise AssertionError("The student sign-in prompt did not become available")
        run = before["student_signin"]["run_id"]
        assert not before["capture_allowed"]
        post("/api/workstation/student-sign-in", target,
             {"run_id": run, "student_number": "222222222", "password": password})
        assert heartbeat(target)["capture_allowed"]
        frame = BytesIO()
        Image.new("RGB", (96, 64), "white").save(frame, "JPEG")
        uploaded = expect(client.post(base + "/api/workstation/frame",
            headers={**target, "X-Velarora-Run": str(run)}, data=frame.getvalue(), timeout=15))
        assert uploaded.json()["accepted"]
        live = base + f"/api/classrooms/{classroom_id}/live"
        for _ in range(40):
            if any(frame["raw"] for frame in expect(client.get(live, timeout=15)).json()["frames"]):
                break
            time.sleep(0.5)
        else:
            raise AssertionError("The workstation frame did not reach the teacher")

        flagged = heartbeat(target, process="notepad.exe")
        assert flagged["alarm"] and flagged["application"] == "notepad.exe"
        assert not heartbeat(other)["alarm"]
        post(f"/api/teacher/alarms/{flagged['alarm_id']}/stop", teacher, {})
        assert not heartbeat(target, process="notepad.exe")["alarm"]
        usb_session = str(uuid4())
        heartbeat(target, usb_storage={"session": usb_session, "devices": []})
        flagged = heartbeat(target, usb_storage={"session": usb_session, "devices": [str(uuid4())]})
        assert flagged["alarm"] and flagged["application"] == "USB storage inserted"
        assert not heartbeat(other)["alarm"]
    finally:
        post("/api/teacher/exam/stop", teacher, room)
    assert not heartbeat(target)["alarm"]
    report = base + f"/api/teacher/reports/{run}"
    query = {"student_number": "222222222"}
    csv = expect(client.get(report + "/csv", params=query, timeout=15)).text
    assert "222222222" in csv and "notepad" in csv.lower()
    assert expect(client.get(report + "/pdf", params=query, timeout=15)).content.startswith(b"%PDF")


def install_test_model(address, model):
    from backend.db import _core
    from backend.db.model_updates import create_ml_model, set_active_model

    os.environ["VELARORA_DATA_ADDRESS"] = address
    try:
        set_active_model(create_ml_model("Deployment test model", 2, ["ChatGPT", "Claude"],
                                        onnx_path=str(model.resolve())))
    finally:
        _core._conn().close()
        os.environ.pop("VELARORA_DATA_ADDRESS")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tomcat-home", required=True, type=Path)
    parser.add_argument("--java-home", required=True, type=Path)
    parser.add_argument("--model", type=Path, help="Use a local ONNX model for an exam API check")
    args = parser.parse_args()
    if args.model and not args.model.is_file():
        parser.error("--model must point to an existing ONNX file")
    (ROOT / "data").mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="three-tier-check-", dir=ROOT / "data"))
    print(f"Test output: {folder}", flush=True)
    api_port, data_port, web_port = (free_port() for _ in range(3))
    cert, tls_key = folder / "check-cert.pem", folder / "check-key.pem"
    generate_self_signed_cert(cert, tls_key)
    database = folder / "database" / "test.sqlite"
    password, data_key = "A1!" + secrets.token_urlsafe(30), secrets.token_urlsafe(48)
    env = dict(os.environ, VELARORA_DATA_KEY=data_key)
    base = prepare_tomcat(args.tomcat_home, folder, web_port, cert, tls_key)
    with ExitStack() as stack:
        data = launch(stack, folder, "database", [
            sys.executable, "-m", "backend.db.data_service", "--port", str(data_port),
            "--database", str(database), "--cert", str(cert), "--tls-key", str(tls_key),
        ], env)
        for _ in range(100):
            try:
                with closing(socket.create_connection(("127.0.0.1", data_port), timeout=0.5)):
                    break
            except OSError:
                if data.poll() is not None:
                    raise RuntimeError("The data service failed to start") from None
                time.sleep(0.1)
        else:
            raise RuntimeError("The data service port did not open")
        app = launch(stack, folder, "application", [sys.executable, "run.py"], dict(
            env, BIND_HOST="127.0.0.1", BIND_PORT=str(api_port), TLS_ENABLED="false",
            PUBLIC_HTTPS="true", OPEN_BROWSER="false", STORAGE_SECRET=secrets.token_urlsafe(48),
            INITIAL_ADMIN_USERNAME="Deployment Admin", INITIAL_ADMIN_PASSWORD=password,
            INITIAL_ADMIN_EMAIL="deployment-admin@example.test",
            NICEGUI_STORAGE_PATH=str(folder / "app-storage"), VELARORA_DATA_CA=str(cert),
            VELARORA_DATA_ADDRESS=f"127.0.0.1:{data_port}",
        ))
        tomcat = launch(stack, folder, "tomcat", [
            str(args.java_home / "bin" / "java.exe"), f"-Dcatalina.home={args.tomcat_home}",
            f"-Dcatalina.base={base}", "-classpath", os.pathsep.join(
                str(args.tomcat_home / "bin" / jar) for jar in ("bootstrap.jar", "tomcat-juli.jar")
            ), "org.apache.catalina.startup.Bootstrap", "start",
        ], dict(os.environ, VELARORA_API_PORT=str(api_port)))
        with requests.Session() as client:
            client.verify = str(cert)
            web = f"https://127.0.0.1:{web_port}"
            bootstrap = wait_for_session(client, web, (data, app, tomcat))
            if args.model:
                os.environ.update(VELARORA_DATA_KEY=data_key, VELARORA_DATA_CA=str(cert))
                install_test_model(f"127.0.0.1:{data_port}", args.model)
            verify_web(client, web, bootstrap.json(), password, bool(args.model))
        verify_database(database, data_key, cert, data_port)
        print("PASS: Tomcat WAR served the dashboard, assets and HTTPS API.", flush=True)
        print("PASS: Admin and teacher sign-in, classroom creation and roster changes.", flush=True)
        print("PASS: Data-tier persistence, transactions, BLOB data and certificate/key checks.", flush=True)
        if args.model:
            print("PASS: Student sign-in, JPEG delivery, targeted Notepad and simulated USB "
                  "triggers, and student PDF/CSV.", flush=True)
        print("Scope: three independent processes on one laptop.", flush=True)


if __name__ == "__main__":
    main()
