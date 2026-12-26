<div align="center">

# QueryPilot

### Ask your database questions in plain English.

QueryPilot turns natural-language questions into read-only SQL queries, then
returns clear answers in a colorful terminal chat.

<p>
  <img src="https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/Gemini-8E75B2?style=for-the-badge&logo=googlegemini&logoColor=white" alt="Google Gemini" />
  <img src="https://img.shields.io/badge/SQLAlchemy-D71F00?style=for-the-badge" alt="SQLAlchemy" />
</p>

<p>
  <img src="https://img.shields.io/badge/SQLite-003B57?style=flat-square&logo=sqlite&logoColor=white" alt="SQLite" />
  <img src="https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL" />
  <img src="https://img.shields.io/badge/MySQL-4479A1?style=flat-square&logo=mysql&logoColor=white" alt="MySQL" />
</p>

</div>

---

## Contents

- [Highlights](#highlights)
- [Screenshots](#screenshots)
- [Quick start](#quick-start)
- [Database configuration](#database-configuration)
- [Safety](#safety)

## Highlights

- Ask questions about your data in everyday language.
- Ask follow-up questions while keeping the conversation context.
- Inspect the SQL QueryPilot runs in the terminal.
- Connect to SQLite, PostgreSQL, or MySQL using SQLAlchemy.
- View readable answers in a Rich-powered terminal UI.
- Keep queries read-only, with results capped at 20 rows.

## Screenshots

<p align="center">
  <img src="screenshots/3.png" alt="QueryPilot showing customer details and order history" width="100%" />
</p>

<details>
<summary>More QueryPilot examples</summary>

<p align="center">
  <img src="screenshots/1.png" alt="QueryPilot finding top customers by spending" width="100%" />
</p>

<p align="center">
  <img src="screenshots/2.png" alt="QueryPilot finding popular products and their customers" width="100%" />
</p>

</details>

## Quick start

You’ll need Python and a Gemini API key.

```powershell
git clone https://github.com/hima97u/QueryPilot.git
cd QueryPilot
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Create a `.env` file in the project folder:

```env
GEMINI_API_KEY=your-gemini-api-key
# Optional; this is the default model
GEMINI_MODEL=gemini-3.5-flash-lite
```

With `DATABASE_URL` omitted, QueryPilot uses the local `store.db` file. To
initialize it with the sample store data, run:

```powershell
python setup_db.py
```

> **Heads up:** `setup_db.py` drops and recreates the tables in the local
> SQLite database. Run it only when you intend to initialize or reset the demo
> data.

Start chatting:

```powershell
python agent.py
```

Type `exit` or `quit` to leave.

## Database configuration

Set `DATABASE_URL` in `.env` to connect to another database. Use a read-only
database account, and make sure the database is reachable from your machine.

```env
# SQLite (optional; used by default when DATABASE_URL is omitted)
DATABASE_URL=sqlite:///store.db

# PostgreSQL
# DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/database

# MySQL
# DATABASE_URL=mysql+pymysql://user:password@localhost:3306/database
```

Uncomment and configure **one** URL at a time. PostgreSQL and MySQL databases
must already contain the tables and data you want to query. `setup_db.py` only
creates sample data in SQLite.

## Safety

- Database access is read-only; for PostgreSQL and MySQL, use a database
  account with read-only permissions as well.
- Query results are limited to 20 rows.
- Keep `.env` private. Never commit API keys or database credentials.

---

<div align="center">

Made for curious questions and better answers.

</div>
