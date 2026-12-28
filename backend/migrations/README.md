# migrations

**Owner:** P3 (P1 wrote the first one)

**What goes here:** Alembic migrations: the steps that create and change the tables.

Run these in the main folder. They use `DATABASE_URL` from `.env`.

Apply all migrations:

```powershell
.venv\Scripts\python -m alembic -c backend/alembic.ini upgrade head
```

Make a new one after changing `backend/app/database/tables.py`:

```powershell
.venv\Scripts\python -m alembic -c backend/alembic.ini revision --autogenerate -m "what changed"
```

**Notes:** Always read a generated file before applying it. Never edit a migration that a teammate
has already applied: add a new one. Triggers are not generated, so write those by hand.
