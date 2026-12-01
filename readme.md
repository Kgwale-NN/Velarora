# Velarora

Velarora helps teachers supervise computer-based exams. A student signs in on the Windows workstation, the teacher sees the live screen, and a configured exam rule can pause that workstation and send an alert with the student number. The teacher can review the event later and download an exam report.

[Classroom scenario](#classroom-scenario) · [Screenshots](#screenshots) · [Windows setup](#run-on-one-windows-laptop) · [Exam walkthrough](#demonstrate-an-exam-from-start-to-finish) · [Troubleshooting](#troubleshooting)

## Classroom scenario

A teacher is running a computer-based maths exam. A student signs in to **Presentation Laptop** using the demo student number `222222222`. Screen capture starts after sign-in, and the teacher can see the workstation in the dashboard.

During the exam, the student opens Notepad, which the teacher has blocked for this exam. Velarora pauses that student’s workstation and alerts the teacher with the student number and what triggered the rule. The teacher can review the alert, resume the screen, and export that student’s activity as a PDF or CSV after the exam.

## Screenshots

| Teacher dashboard | Student sign-in | Exam paused |
| --- | --- | --- |
| ![Velarora dashboard with classroom controls and workstation previews](docs/screenshots/teacher-dashboard.png) | ![Full-screen student sign-in with student number and password fields](docs/screenshots/student-sign-in.png) | ![Full-screen Exam paused message after a configured Claude detection](docs/screenshots/exam-paused.png) |
| Select a classroom and view workstation screens. | Enter a nine-digit student number and password. | The affected workstation shows what triggered the pause. |

## Features

| Area | What Velarora does |
| --- | --- |
| Administrator | Manages staff accounts, classrooms, registered workstations, model imports and training, model alert rules, settings, and the audit log. |
| Teacher | Starts and stops exams, creates recurring schedules, views live screens, configures Windows app rules, and manages a private student roster. |
| Student sign-in | Opens a full-screen form when an exam starts on a connected Campus PC. Students use a unique **nine-digit student number** and password. The form shows a spinner and gives separate messages for an unknown number and an incorrect password. Screen capture starts after sign-in. |
| Roster | Teachers can add, edit, reset passwords for, and delete students on their own rosters. Student numbers are unique across rosters and can start with zero. Past exam records retain the name and number used at the time. |
| Detection | YOLO detects visible interfaces such as **ChatGPT, including Codex in the demonstration dataset, and Claude** when the corresponding model is active. **App rules** check the foreground Windows executable, such as `notepad.exe`. The Windows agent also detects newly attached USB storage in pause mode. |
| Exam response | With automatic pause enabled, Velarora displays **Exam paused** on the affected workstation. The teacher sees the student number and what triggered the alert. The teacher can resume that screen, and ending the exam clears the pause. Audible alarms are also available for workstations configured for sound. |
| Results | Teachers can review their own notifications, history, screenshots where available, and analytics. In **Reports**, they can filter by student number and download that student's PDF or CSV for an exam. |

## Run on one Windows laptop

The server, teacher dashboard, and Campus PC app can all run on one laptop. You’ll use two PowerShell windows. If you already finished setup, start the [server](#2-start-the-server-in-powershell-window-1) and [Campus PC](#4-start-campus-pc-in-powershell-window-2), then [run the exam walkthrough](#demonstrate-an-exam-from-start-to-finish).

### 1. Install once on a fresh copy

Install **Git**, 64-bit **Python 3.12**, and **Node.js 22.12 or newer** with npm. If you need a fresh copy, open PowerShell and run this from a folder where you can save the project.

```powershell
git clone --branch release/velarora-assessment https://github.com/Kgwale-NN/Velarora.git
Set-Location .\Velarora
```

If you already have the project, open PowerShell in that folder. Run the following from the project root. Keep using this same folder for the rest of the guide. The examples below use `C:\Velarora`.

```powershell
py -3.12 -m venv .venv-laptop
.\.venv-laptop\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv-laptop\Scripts\python.exe -m pip install -r .\workstation\requirements.txt
Set-Location .\frontend\react
npm ci
npm run build
Set-Location ..\..
```

On a **new database**, create `.env` from the example and open it in Notepad. Keep an existing `.env` if you already use Velarora.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv-laptop\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
notepad .env
```

In `.env`, set `STORAGE_SECRET` to the generated value. Set `INITIAL_ADMIN_EMAIL` to the email you will use to sign in and `INITIAL_ADMIN_PASSWORD` to a password you choose. Use at least 12 characters, start with a capital letter, and include a number and a symbol. Save and close Notepad. Keep `.env` private.

### 2. Start the server in PowerShell window 1

If Velarora is already running at the address below, use that instance. Otherwise run:

```powershell
Set-Location C:\Velarora
$env:BIND_HOST = '127.0.0.1'
$env:BIND_PORT = '8081'
$env:TLS_ENABLED = 'false'
$env:PUBLIC_HTTPS = 'false'
$env:OPEN_BROWSER = 'false'
.\.venv-laptop\Scripts\python.exe run.py
```

Keep this window open. Go to [Velarora login](http://127.0.0.1:8081/admin/login). Use your existing account if the database already has users.

### 3. Set up the classroom, workstation, and model once

Sign in as **admin**.

1. Open **Users** and create a teacher account if you need one.
2. Open **Classrooms** and create **Laptop Demo**. If your laptop is already registered in an agent-only classroom such as **Lab 5**, use that classroom for the remaining steps.
3. Open **Workstations**. Under **Add a campus PC**, enter `Presentation Laptop`, choose the classroom, and click **Add campus PC**. Reuse the existing entry if it is already registered.
4. Under **Download a PC configuration**, select that laptop and enter `http://127.0.0.1:8081` as the server address. Tick **Automatically pause this PC for a prohibited app or newly connected USB storage** and click **Download agent configuration**. Copy the downloaded file into `C:\Velarora` as `laptop-agent.json`. A new download replaces that workstation's previous key. Keep the file private and use a separate configuration for each PC.
5. Open **Models**. Confirm the ChatGPT/Claude demo model is active if it is already installed. On a fresh copy, use **Import model** with your trained `.onnx` or `.pt` file, then activate it. The project's private model files and datasets live under `data/` on the machine where they were created. A fresh source checkout needs a trained model file or a dataset to train one.
6. In **Model alert rules**, enable **ChatGPT** and **Claude** for the active model if you plan to demonstrate those detections.

### 4. Start Campus PC in PowerShell window 2

```powershell
Set-Location C:\Velarora
.\.venv-laptop\Scripts\python.exe .\workstation\portable.py --config .\laptop-agent.json
```

In **Velarora — Campus PC**, tick the permission box and click **Connect**. Leave the app open. As admin, check **Workstations → Agent connections** if you want to confirm the laptop has connected. On your next run, repeat steps 2 and 4 and use the existing accounts and configuration.

## Demonstrate an exam from start to finish

1. **Prepare as teacher.** Sign out of admin, then sign in with the teacher account you will use to run the exam. Open **Students** and add a fictional student with a unique nine-digit number such as `222222222` and a password. Open **App rules**, choose **Block these apps**, add `notepad.exe`, and save.
2. **Schedule the exam.** Close Notepad, ChatGPT/Codex, and Claude. Go to **Schedules → Add schedule**. Choose your demo classroom, **Use active model**, and today's day. Set the start two minutes ahead and the end three minutes after the start. Tick **Schedule enabled**, then click **Save schedule**. Times use the server's clock. On one laptop, the scheduled end lets you regain access to the dashboard after a pause.
3. **Show student sign-in.** The full-screen form opens when the exam starts. To show the error, try a nine-digit number that is absent from the roster and a test password. Then enter the demo student's correct number and password. Show the spinner on **Sign in to exam**. The form closes before screen capture begins.
4. **Trigger a pause.** Wait briefly on a normal screen, then open **Notepad** and bring it to the front. The workstation should display **Exam paused** and **Notepad detected**.
5. **Show the teacher's alert.** On one laptop, wait for the scheduled end so the pause clears. Open **Notifications** and show the student number and the app that triggered the alert. With a separate teacher screen, you can demonstrate **Resume screen** during the exam and then click **Stop exam**.
6. **Show the report.** Open **Reports**, enter the same student number, and click **Search reports → View**. Point out the student number and the incident. Use **Download PDF** or **Download CSV** to show the export. **History** also shows exam activity and screenshots where available.

Repeat with one trigger per exam if you want to demonstrate the other features.

| Trigger | What to do after signing in |
| --- | --- |
| ChatGPT / Codex | Bring the version you trained the model on to the foreground and keep it visible for several seconds. |
| Claude | Open the Claude interface used in your model's examples and leave it visible for several seconds. |
| USB storage | Start with the flash drive unplugged. Plug it in after signing in. |

For a manual exam, the teacher can use **Dashboard → Start exam**. At the end, let the schedule finish or click **Stop exam**. Then disconnect Campus PC and stop the server with **Ctrl+C** in window 1.

## Deploy with Tomcat and a separate database

For the assessment setup, use the [three-tier deployment guide](docs/THREE-TIER-DEPLOYMENT.md). It covers building `ROOT.war`, starting Tomcat and the Python API, and connecting to the database service over TLS. The guide also shows how to repeat the integration check using separate processes on one laptop.

## Models and detection rules

- **Visual model** checks screenshots. Use **Models → Train new model** with a labelled YOLO dataset ZIP or a dataset folder on the server. Include labelled ChatGPT/Codex and Claude screenshots, ordinary screens with empty labels, and separate validation examples. Vary application layouts, window sizes, and themes that you plan to support. Activate the trained model and test the target apps and normal screens before a demo.
- **Windows app rule** checks the foreground process. `notepad.exe` works independently of the ChatGPT/Claude model. Blocking `chrome.exe` applies to Chrome as an app, including allowed sites.
- **USB rule** detects newly attached USB storage. Use a USB flash drive for the test and enable automatic pause in the workstation configuration.
- Treat a model alert as an observation for the teacher to review. Recognition depends on what is visible, the model, and the examples it was trained on. The pause is a workstation overlay and school-managed Windows controls govern device lockdown.

## Two Windows PCs and existing Veyon rooms

**Teacher PC** runs Velarora and opens its dashboard. **Student PC** runs Campus PC. Use the same approved network and a server address that the student PC can reach. For a network deployment, use HTTPS with a certificate the student PC trusts and whose name matches the server address. Set `BIND_HOST` to the server's network interface or `0.0.0.0`, `BIND_PORT` to the chosen port, `TLS_ENABLED=true`, and `TLS_CERTFILE` and `TLS_KEYFILE` to your certificate and key in the server environment. Use the reachable HTTPS address in the student PC's downloaded configuration. `127.0.0.1` refers to the computer using it, so reserve it for the one-laptop test.

On the student PC, run the source Campus PC app or use the packaged Windows agent. To build the portable folder, run this on Windows from the project root:

```powershell
.\.venv-laptop\Scripts\python.exe -m pip install "pyinstaller>=6.0"
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Build-Workstation.ps1 -Python .\.venv-laptop\Scripts\python.exe
```

Copy the whole `data\portable\Velarora-Agent` folder to the student PC. Put its private configuration beside `Velarora-Agent.exe` as `agent.json`, then launch the executable and click **Connect** after ticking the permission box.

Existing **Veyon** classrooms use Veyon WebAPI for screen capture. Configure their Veyon host and authentication in **Settings**. The Campus PC sign-in and USB workflow uses the Windows agent in its own registered room. For Veyon-specific setup, see the [original project documentation](docs/UPSTREAM.md).

## Troubleshooting

| What you see | What to check |
| --- | --- |
| Browser cannot open Velarora | Keep window 1 running and check that the address is `http://127.0.0.1:8081/admin/login`. Read the error in PowerShell if the server exits. |
| React build missing | Run `npm ci` and `npm run build` inside `frontend\react`, then restart the server. |
| **Veyon authentication key is missing** | For the laptop demo, choose the classroom containing only your registered Campus PC. For a Veyon classroom, configure its authentication in **Settings**. |
| Student login never appears | Check **Agent connections**, the selected classroom, the schedule time and enabled checkbox, and the active model file. Make sure you are running `portable.py` or the packaged agent for the student form. |
| Student number not found | Check for exactly nine digits and open **Students** under the teacher account that started the exam. |
| Notepad or USB does not pause | Check the `notepad.exe` block rule or the automatic pause checkbox, then sign in as the student before triggering the rule. Use a newly inserted USB storage device for the USB test. |
| Report filter finds nothing | Use the same teacher account and the student number used during the exam, including any leading zero. |

## Project structure and tests

| Folder | Contents |
| --- | --- |
| `backend/` | NiceGUI/FastAPI server, SQLite queries and migrations, scheduling, YOLO inference, alerts, and reports. |
| `frontend/react/` | React and TypeScript staff dashboard. |
| `workstation/` | Windows agent, student sign-in, screen capture, pause overlay, and USB storage detection. |
| `deployment/war/` | Tomcat gateway source and deployment descriptor. |
| `tests/` | Unit and database/API tests. |
| `scripts/` | Startup and build scripts. |
| `data/` | Local database (`monitor.db`), models, datasets, and generated files. Keep exam data and connection files private. |

```powershell
.\.venv-laptop\Scripts\python.exe -m pytest tests -q
```

## Credits and licence

Velarora builds on [Veyon AI Monitor by Marius Vainauskis](https://github.com/vainmari/Veyon-detection). See [LICENSE](LICENSE) for the AGPL-3.0 licence.
