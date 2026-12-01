# Deploy Velarora on separate hosts

Use three devices for the assessment. The client device opens the dashboard in a browser. The application host runs Tomcat and Velarora's Python API. The database host runs the Velarora data service and stores the SQLite file on its own disk. To demonstrate pausing a student without covering the teacher dashboard, use a separate student workstation as well.

| Device | What runs there | Network access |
| --- | --- | --- |
| Client | Browser and, where appropriate, the Campus PC agent | HTTPS to the application host |
| Application host | Tomcat with `ROOT.war`, the Python API on loopback, and the installed detection model | HTTPS from the clients, TLS to the database host |
| Database host | Python data service and SQLite database | TCP 9443 from the application host only |

## 1. Start the database host

Copy the source folder to the database host and install Python 3.12. The service uses the Python standard library. Ask the network administrator for a private address, a TLS certificate whose SAN covers the database address, and a firewall rule that allows TCP 9443 only from the application host. Run the service as an account with access to the database directory and certificate files.

Open PowerShell 7 in the source folder. Set the example private IP and certificate paths to your values. Generate a shared secret with `py -3.12 -c "import secrets; print(secrets.token_urlsafe(48))"`. Save it privately and enter it when prompted. Use the same secret in step 2.

```powershell
$env:VELARORA_DATA_KEY = Read-Host 'Database service key' -MaskInput
py -3.12 -m backend.db.data_service --bind 192.168.1.30 --port 9443 --database .\data\monitor.db --cert C:\VelaroraTLS\database-cert.pem --tls-key C:\VelaroraTLS\database-key.pem
```

For an existing installation, end the exam and stop the old server. Create a consistent SQLite backup before switching. If the SQLite command-line tool is installed, run this from the old installation and then transfer the resulting backup to the database host as `data\monitor.db` before starting the service.

```powershell
sqlite3 .\data\monitor.db ".backup data/velarora-transfer.sqlite"
sqlite3 .\data\velarora-transfer.sqlite "PRAGMA integrity_check;"
```

Keep model files on the application host. If a saved model path no longer resolves on that host, import the local copy and activate it. On a fresh database, the Python API creates the schema and initial administrator at startup.

## 2. Start Python on the application host

Follow the [README installation steps](../readme.md#1-install-once-on-a-fresh-copy) for the virtual environment and private `.env`. Copy the public CA certificate for the data service to the application host. Replace the database address shown here with the address covered by its certificate.

```powershell
Set-Location C:\Velarora
$env:VELARORA_DATA_ADDRESS = '192.168.1.30:9443'
$env:VELARORA_DATA_CA = 'C:\VelaroraTLS\database-ca.pem'
$env:VELARORA_DATA_KEY = Read-Host 'Database service key' -MaskInput
$env:BIND_HOST = '127.0.0.1'
$env:BIND_PORT = '8081'
$env:TLS_ENABLED = 'false'
$env:PUBLIC_HTTPS = 'true'
$env:OPEN_BROWSER = 'false'
.\.venv-laptop\Scripts\python.exe run.py
```

Keep this window open. Python receives the Tomcat requests on the same host over loopback. The public endpoint uses HTTPS through Tomcat. The data service holds the SQLite file and enforces the application key and TLS on the private connection.

## 3. Deploy the WAR on the application host

Use a dedicated Tomcat 10.1 instance with Java 17 or newer. The archive needs the root context because the existing React dashboard uses paths such as `/admin` and `/api`. Configure the instance with no other root application and an HTTPS connector using a certificate trusted by both the teacher browser and the Campus PC. An example connector for `conf\server.xml` follows. Replace paths and use the institution's certificate chain where applicable. Place it inside the existing `Service` and disable any public plaintext connector.

```xml
<Connector port="8443" protocol="HTTP/1.1" SSLEnabled="true"
           scheme="https" secure="true">
    <SSLHostConfig>
        <Certificate certificateFile="C:/VelaroraTLS/web-cert.pem"
                     certificateKeyFile="C:/VelaroraTLS/web-key.pem" />
    </SSLHostConfig>
</Connector>
```

With this Tomcat instance stopped, copy the supplied WAR to `webapps\ROOT.war`. Open a second PowerShell window and change the example paths to your installations.

```powershell
$env:JAVA_HOME = 'C:\Program Files\Java\jdk-21'
$env:CATALINA_HOME = 'C:\apache-tomcat-10.1'
$env:VELARORA_API_PORT = '8081'
& "$env:CATALINA_HOME\bin\catalina.bat" run
```

To build the archive yourself, install Node.js and npm as in the README, set the Java and Tomcat path variables, and run this from the project root.

```powershell
.\scripts\Build-War.ps1 -TomcatHome $env:CATALINA_HOME -JavaHome $env:JAVA_HOME
```

The archive is created at `dist\war\ROOT.war`. It contains the compiled React interface, Java servlet, deployment descriptor and servlet source. The Python API, data service and workstation remain in the companion project source archive.

## 4. Open the system from the client

1. Open `https://<application-host>:8443/admin/login` in the browser and sign in.
2. Create a fictional student and confirm the roster saves. Open it again from a fresh browser session.
3. Download a Campus PC configuration using the same public HTTPS address. Keep the file private. Use **Workstations** to confirm the agent checks in. Reuse the [exam demonstration](../readme.md#demonstrate-an-exam-from-start-to-finish) to test sign-in, pausing, alerts, and reporting.
4. For assessment evidence, record the three devices and their roles, the URL used on the client, the archive deployment log, and the saved record on the data host. Keep credentials out of screenshots.

## Repeat the one-laptop integration check

The check starts an isolated Tomcat instance, Python API and TLS data service on localhost. It creates its own accounts and database in `data\three-tier-check-*` and stops all three test processes afterward. The optional model path enables the exam API sequence using synthetic workstation messages and a generated JPEG.

```powershell
.\.venv-laptop\Scripts\python.exe .\scripts\Check-Three-Tier.py --tomcat-home $env:CATALINA_HOME --java-home $env:JAVA_HOME
.\.venv-laptop\Scripts\python.exe .\scripts\Check-Three-Tier.py --tomcat-home $env:CATALINA_HOME --java-home $env:JAVA_HOME --model .\data\models\chatgpt-claude-refined\weights\chatgpt-claude-refined.onnx
```
