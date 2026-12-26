<div align="center">

# QueryPilot

Ask questions about your database in plain English.

QueryPilot turns natural-language questions into read-only SQL queries and
returns clear answers in an interactive terminal chat.

</div>

## See it in action

![QueryPilot answering a customer and order-history question](screenshots/3.png)

<details>
<summary>More examples</summary>

![Finding top customers by spending](screenshots/1.png)

![Finding popular products and their customers](screenshots/2.png)

</details>

## Features

- Natural-language questions with follow-up conversation context
- SQL schema inspection and generated query display
- SQLite, PostgreSQL, and MySQL support through SQLAlchemy
- Read-only database access with results limited to 20 rows
- Rich terminal interface

## Quick start

Requires Python and a Gemini API key.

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
# Optional; defaults to gemini-3.5-flash-lite
GEMINI_MODEL=gemini-3.5-flash-lite
```

With `DATABASE_URL` omitted, QueryPilot uses the local `store.db` file. To
populate it with demo data, run:

```powershell
python setup_db.py
```

> **Note:** `setup_db.py` drops and recreates the tables in the local SQLite
> database. Run it only if you want to reset or initialize the demo data.

Start the chat:

```powershell
python agent.py
```

Type `exit` or `quit` to leave.

## Connect another database

Set `DATABASE_URL` in `.env`. Use a database user with read-only permissions.
The database can be local or remote, provided it is reachable from your
machine.

```env
# SQLite (optional; this is the default when DATABASE_URL is omitted)
DATABASE_URL=sqlite:///store.db

# PostgreSQL
# DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/database

# MySQL
# DATABASE_URL=mysql+pymysql://user:password@localhost:3306/database
```

Uncomment and configure **one** URL at a time. PostgreSQL and MySQL databases
must already contain the tables and data you want to query. Keep `.env` private
and never commit database credentials or API keys.
