# QueryPilot

Ask plain-English questions about SQLite, PostgreSQL, and MySQL databases from
your terminal. QueryPilot uses Gemini to inspect schema and formulate queries.

## Install

Requires Python 3.10 or newer.

```console
python -m pip install querypilot-ai
querypilot
```

The `qp` command is an alias:

```console
qp
```

No repository clone or `.env` file is required. On first run, QueryPilot asks
for a database and a Gemini API key, tests both, then starts the chat. Enter
`exit` or `quit` to leave. Later runs reuse the saved database settings and
secrets where a system keyring is available.

## Setup and commands

Use the arrow keys and Enter to choose SQLite, PostgreSQL, or MySQL. For
SQLite, enter a database file that already exists; the path prompt supports
Tab completion. For PostgreSQL or MySQL, choose Local or Remote, then enter
the host, port, database, username, and password. Remote setup displays a
short SSH tunnel tip. The same interactive database flow is available with
`querypilot connect`. Database passwords and Gemini keys are entered without
being echoed and saved only through the operating-system keyring. If a usable
keyring is unavailable, QueryPilot does not save secrets and asks for them
again when needed.

If a database connection test fails, QueryPilot displays a redacted error and
offers **Retry**, **Change details**, or **Cancel**. Press Ctrl+C to cancel
setup; unvalidated settings are not saved.

Both command names support the same commands:

```console
querypilot             # Set up if needed, then start chat
querypilot connect     # Change the database connection
querypilot key         # Change the Gemini API key
querypilot reset       # Delete saved settings and keyring secrets
querypilot --db URL    # Use a database URL for this run only
querypilot --help
querypilot --version
```

Replace `querypilot` with `qp` for any command. `--db URL` does not replace the
saved connection. Help and version work without an API key, database, or saved
configuration.

Environment variables can override saved settings:

```text
GEMINI_API_KEY
GEMINI_MODEL
DATABASE_URL
```

QueryPilot also loads a `.env` file from the directory where the command is
run. Existing process environment variables take precedence over values in
that file. Keep it private; it is optional and not needed for normal setup.

## Database examples

### Local SQLite

Choose SQLite and enter a file path such as `./analytics.db` or
`C:\data\analytics.db` when prompted. QueryPilot resolves the path and does not
use or create a database beside the installed application.

### Remote PostgreSQL or MySQL

For a remote database, use its reachable hostname and port in the prompts.
Interactive setup builds the SQLAlchemy connection URL safely, including
passwords with special characters. The bundled drivers are installed with the
package.

You can also use a one-time SQLAlchemy URL. URL credentials containing
characters such as `@`, `/`, or `:` must be URL-encoded:

```console
querypilot --db "postgresql+psycopg://reader:encoded-password@db.example.com:5432/analytics"
querypilot --db "mysql+pymysql://reader:encoded-password@db.example.com:3306/analytics"
```

### SSH tunnel

If the database is not exposed to your workstation, create a local tunnel and
connect to its local endpoint. For example:

```console
ssh -N -L 5433:127.0.0.1:5432 user@bastion.example.com
```

Then configure PostgreSQL with host `127.0.0.1` and port `5433`. For MySQL,
forward a different local port to the server's MySQL port and use that local
port in setup. Keep the tunnel running while using QueryPilot.

## Create a read-only database user

QueryPilot rejects non-SELECT statements, uses read-only database transactions,
and returns no more than 20 rows per query. Use a database account that also
has read-only permissions as defense in depth.

For PostgreSQL, run as an administrator and adjust the database/schema names:

```sql
CREATE ROLE querypilot_reader LOGIN PASSWORD 'choose-a-password';
GRANT CONNECT ON DATABASE analytics TO querypilot_reader;
GRANT USAGE ON SCHEMA public TO querypilot_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO querypilot_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT ON TABLES TO querypilot_reader;
```

For MySQL:

```sql
CREATE USER 'querypilot_reader'@'%' IDENTIFIED BY 'choose-a-password';
GRANT SELECT ON analytics.* TO 'querypilot_reader'@'%';
```

For SQLite, QueryPilot enables SQLite's `query_only` mode for its connections.
The SQLite file must still be accessible to the current operating-system user.

## Safety and privacy

- Only one read-only `SELECT` statement is accepted per tool call, including
  `SELECT` statements that use common table expressions. Data-changing
  statements and multi-statement input are rejected.
- Results are capped at 20 rows.
- Passwords and API keys are never written to QueryPilot's settings file or
  printed by the application. Database settings are stored under the user's
  platform-specific configuration directory.
- The database schema and query results are sent to Gemini when needed to
  answer questions. Do not connect databases or ask questions containing data
  that you are not comfortable sending to Gemini.

## Troubleshooting

- **Database connection failed:** Check the host, port, database name,
  username, password, network access, SSH tunnel, and database permissions.
- **Gemini API key validation failed:** Check the key and confirm it has access
  to the Gemini API. You can replace it with `querypilot key`.
- **Keyring unavailable:** QueryPilot never falls back to plaintext storage.
  Install/configure a supported operating-system keyring, or enter the secret
  again when prompted on a later run.
- **Wrong saved database:** A `DATABASE_URL` environment variable, including
  one loaded from `.env` in the command's working directory, overrides the
  saved connection. Unset or change it to use saved settings. Run
  `querypilot connect` to replace the saved connection, or `querypilot reset`
  to remove saved settings and secrets.
- **Need command usage:** Run `querypilot --help` or `qp --help`.
