# Sentinel AI

An AI agent with audit logs. A user uploads a file and types a request. The system plans the work,
checks policy before every tool, and records each step.

**Status:** a task is answered from the person's own files. Without an AI model in `.env`, the answer
is a pretend one with the label **Mock** (see "Connect a real AI"). Planning, policy checks and
approvals are not connected yet. Tasks, file details and audit events are saved in
PostgreSQL. Without a database they are kept in memory and disappear when the API restarts.

## Start it with Docker (easiest)

### 1. Install two programs

- [Git](https://git-scm.com/downloads)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/). On Windows, accept the
  WSL 2 option if it asks, and restart your computer if it tells you to.

Open Docker Desktop and wait until it says it is running.

### 2. Get the code

Open a terminal (on Windows: press Start, type `PowerShell`, press Enter).

```bash
git clone https://github.com/kishankolathur7-svg/Sentinel-AI.git
```

```bash
cd Sentinel-AI
```

```bash
git switch feature/fullstack
```

### 3. Create your settings file

Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

macOS or Linux:

```bash
cp .env.example .env
```

To log in, `.env` also needs `AUTH_JWKS_URL`, `AUTH_ISSUER` and `AUTH_PUBLIC_KEY`. Ask P1 for the
team's values, or do "Set up login" below. Never commit `.env`.

### 4. Start

```bash
docker compose up --build
```

The first time takes a few minutes. Then open:

- the app: <http://localhost:5173>
- the API docs: <http://localhost:8000/docs>

### 5. Try it

1. Select **Log in**, then use Google, GitHub or your email.
2. Select **New task**, type a question, choose a CSV file and select **Start the task**.
3. After a few seconds you see the status **Finished**, an answer and the name of your file. The
   label **Mock** means that no real AI is connected.
4. Select **Files** to see, download or delete your files.
5. Copy the page address of a task, log out, log in with another account and open that address. You see
   "Task not found".

Press `Ctrl+C` in the terminal to stop.

## Start it without Docker (better for changing code)

You need [Python](https://www.python.org/downloads/) 3.12 or 3.13 and
[Node.js](https://nodejs.org/) 22 (22.22.2 or newer) or 24 (24.15 or newer). On Windows, tick **Add
python.exe to PATH** in the Python installer.

First do steps 2 and 3 above. Stop Docker if it is running, because both use the same ports.

### Terminal 1: the API

Run these in the `Sentinel-AI` folder. Windows PowerShell:

```powershell
py -3 -m venv .venv
```

```powershell
.venv\Scripts\python -m pip install -r backend/requirements-dev.txt
```

```powershell
.venv\Scripts\python -m uvicorn app.main:create_app --factory --app-dir backend --reload
```

macOS or Linux:

```bash
python3 -m venv .venv
```

```bash
.venv/bin/python -m pip install -r backend/requirements-dev.txt
```

```bash
.venv/bin/python -m uvicorn app.main:create_app --factory --app-dir backend --reload
```

### Terminal 2: the frontend

Open a second terminal in the `Sentinel-AI` folder.

```bash
cd frontend
```

```bash
npm ci
```

```bash
npm run dev
```

Open <http://localhost:5173>. Saving a backend file restarts the API.

## Connect the database

Docker brings its own database, so skip this if you use Docker. Without Docker, use Supabase:

1. Create a project in the [Supabase dashboard](https://supabase.com/dashboard). Choose a long
   database password made of letters and numbers only, because symbols break the address.
2. Select **Connect**, then the **Session pooler** address. It looks like
   `postgresql://postgres.abc:[YOUR-PASSWORD]@...pooler.supabase.com:5432/postgres`.
3. In `.env`, set `DATABASE_URL=` to that address. Replace `[YOUR-PASSWORD]` including the
   brackets, and add `?sslmode=require` at the end. Never share or commit this address.
4. Create the tables. Run this again whenever someone adds a migration:

```powershell
.venv\Scripts\python -m alembic -c backend/alembic.ini upgrade head
```

Restart the API. <http://localhost:8000/api/v1/health> now shows `"storage":"postgres"`.

## Set up login

You need the Supabase project from "Connect the database". Without this, nobody can log in to the
website. Email login is on from the start in Supabase; Google and GitHub are optional.

1. In Supabase, open **Authentication**, **URL Configuration** and add
   `http://localhost:5173/**` under **Redirect URLs**.
2. For GitHub, [create an OAuth app](https://github.com/settings/applications/new). For Google,
   [create a web client](https://console.cloud.google.com/auth/clients/create). Both ask for a
   callback address: `https://YOUR-PROJECT.supabase.co/auth/v1/callback`.
3. In Supabase, open **Authentication**, **Sign In / Providers**. Switch on GitHub or Google and
   paste its client ID and secret. The secret belongs only there, never in `.env` or in the code.
   To let people connect both to one account on their profile page, also switch on **Allow manual
   linking** there.
4. In `.env`, set `AUTH_JWKS_URL`, `AUTH_ISSUER` and `AUTH_PUBLIC_KEY`. The examples in that file
   show what they look like. Restart the API.
5. For email login, set up your own email sender under **Authentication**, **Emails**, **SMTP
   Settings**. Without it, Supabase sends only a few emails an hour, and only to members of your
   Supabase team, so nobody else can confirm an account or get a new password.

To see who has an account, open **Table Editor** in Supabase, choose the schema **app** and open
**users**. It shows each person's email, name, login methods, role and last login. It is a copy, so
changing it has no effect.

Everyone who logs in is a normal user. Two other tables decide who can do more:

| Table | Role | Can also |
|---|---|---|
| **admins** | admin | see all accounts, change roles and read the audit log of everyone |
| **auditors** | auditor | read the audit log of everyone, and see who had a problem |

The first admin must be added in Supabase. After that, admins can change roles on their dashboard on
the website.

To give someone a role in Supabase, open the table, choose **Insert row**, fill in only the email and save. To
take it away, delete the row. An email can be added before that person has an account. If it is in
both tables, admin wins.

The role changes when the person logs out and in again. Without that, an old login can keep the old
role for up to an hour. Only give roles to people you trust. A role that is set in another way, for
example in `auth.users`, is overwritten.

## Connect a real AI

Without this, everything works with a pretend AI. Choose one, fill in these lines in `.env`, then
restart the API. Files that were added before are read again by the new AI when they are needed.

- **Ollama** is free and runs on your own computer. Install [Ollama](https://ollama.com/download),
  download both models with `ollama pull`, then set `LLM_PROVIDER=ollama`, `LLM_MODEL=qwen3:4b` and
  `EMBEDDING_MODEL=nomic-embed-text`.
- **OpenAI** costs money, and the text of the files is sent to OpenAI. Set `LLM_PROVIDER=openai`,
  `LLM_API_KEY`, `LLM_MODEL=gpt-4.1-mini` and `EMBEDDING_MODEL=text-embedding-3-small`.

## Run the checks

Backend, in the main folder (on Windows use `.venv\Scripts\python` instead of `.venv/bin/python`):

```bash
.venv/bin/python -m pytest
```

```bash
.venv/bin/python -m ruff check .
```

```bash
.venv/bin/python -m ruff format --check .
```

The database tests are skipped unless `TEST_DATABASE_URL` is set. **They empty that database**, so
they only accept one on your own computer. It needs the pgvector extension, like the database in
`docker-compose.yml`. GitHub Actions always runs them.

Frontend, in the `frontend` folder:

```bash
npm run lint
```

```bash
npm run build
```

```bash
npm test
```

GitHub Actions runs the same checks on every pull request.

## If something goes wrong

| What you see | What to do |
|---|---|
| `Copy .env.example to .env first` or `.env not found` | Do step 3 |
| `Nobody could log in` when the API starts | `.env` is missing or not in the main folder. Do step 3. |
| `port is already allocated` or `address already in use` | Another program uses port 5173, 8000 or 5432. Close it, or stop the other way of running this project. |
| "The server did not answer" in the app | The API is not running. Look at its terminal for an error. |
| "The database cannot be reached" | Check `DATABASE_URL` in `.env`, and that the Supabase project is not paused. |
| The API log says `relation "app.tasks" does not exist` or `column ... does not exist` | The tables are missing or old. Run the command in "Connect the database". |
| "Your login has ended" | Log in again. |
| "Login is not set up on this server yet" | Do "Set up login", then restart the API. |
| "We cannot send email to this address yet" | Do step 5 of "Set up login". |
| PowerShell blocks `npm` with a "scripts is disabled" message | Type `npm.cmd` instead of `npm` |
| The database refuses a changed password | The old one is saved. `docker compose down --volumes` deletes the local database and uploads, then start again. |

## Where things are

| Folder | Owner | What it holds |
|---|---|---|
| `frontend/` | P1 | The website |
| `backend/app/api`, `auth`, `core`, `schemas` | P1 | API, login checks, settings, shared contracts |
| `backend/app/llm`, `prompts`, `rag` | P2 | Language model, prompts, document search |
| `backend/app/data`, `database`, `ml`, `nlp`, `audit`, `backend/migrations`, `datasets` | P3 | Data, models, audit storage |
| `backend/app/safety`, `evaluation` | P4 | Policy, approvals, output checks |
| `backend/app/agents`, `tools`, `workflows`, `worker/` | P5 | Agent, tools, worker |
| `tests/` | Everyone | Backend tests |

- [API contract](docs/api-contract.md): what the frontend and API agree on
- `backend/app/core/interfaces.py`: what P1 expects from each teammate's code

## Put it on the internet

`compose.production.yml` runs everything on one Linux server with your Supabase database. It has not
been tried on a real server yet, so test it with a copy of the project before real people use it.

You need:

- a server with [Docker](https://docs.docker.com/engine/install/) and at least 2 GB of memory. Open
  the ports 80 and 443.
- a web address, such as `sentinel.example.com`, that points to that server
- a finished "Connect the database" and "Set up login"

Then:

1. On the server, get the code and make `.env`, as in steps 2 and 3 at the top.
2. In `.env`, set these:

| Setting | Value |
|---|---|
| `SITE_ADDRESS` | Your web address, without `https://` |
| `DATABASE_URL` | The Supabase address from "Connect the database" |
| `AUTH_JWKS_URL`, `AUTH_ISSUER`, `AUTH_PUBLIC_KEY` | As in "Set up login" |
| `LLM_PROVIDER`, `LLM_MODEL`, `EMBEDDING_MODEL`, `LLM_API_KEY` | As in "Connect a real AI". Empty means a pretend AI. |

3. In Supabase, open **Authentication**, **URL Configuration**. Set **Site URL** to
   `https://sentinel.example.com` and add `https://sentinel.example.com/**` under **Redirect URLs**.
4. Make a backup of the database. The next step also updates its tables.
5. Start it. Run this again after every `git pull`:

```bash
docker compose -f compose.production.yml up --build -d
```

6. Open your address. `/api/v1/health` must show `"storage":"postgres"` and
   `"dev_login_enabled":false`.

If something is wrong, look at the messages:

```bash
docker compose -f compose.production.yml logs --tail 100
```

Good to know:

- The API refuses to start with development login, without a database or without login settings.
- Uploaded files are kept on the server, in the Docker volume `uploads`. Supabase does not have them,
  so back them up too. `docker compose -f compose.production.yml down --volumes` deletes them.
- Run only one copy of the API. Tasks run inside it, and files are on its own disk.
- The Supabase project must use asymmetric JWT signing keys (ES256 or RS256). The older shared-secret
  tokens are not accepted.

### The website and the API at different addresses

This is only needed when you host them separately, for example the website on Vercel or Netlify.

1. Give the API `WEBSITE_ORIGINS=https://sentinel.example.com`, the address of the website. Several
   addresses are separated by commas. In production they must start with `https://`.
2. Build the website with `VITE_API_URL=https://api.example.com`, the address of the API without
   `/api/v1`.
3. The host of the website must answer every address, such as `/tasks/123`, with `index.html`.
