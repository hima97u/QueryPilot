# QueryPilot

Ask plain-English questions about SQLite, PostgreSQL, and MySQL databases from
your terminal. QueryPilot uses Gemini to inspect schema and formulate queries.

![QueryPilot demo](https://raw.githubusercontent.com/hima97u/QueryPilot/main/screenshots/3.png)

## Install and start

Requires Python 3.10 or newer.

```console
python -m pip install querypilot-ai
querypilot
```

`qp` is an alias for `querypilot`. On first run, choose a database, enter its
connection details, and provide a Gemini API key. QueryPilot tests the
connection and key before starting the chat. Passwords and keys are hidden
while typing; saved secrets use the operating-system keyring. If no usable
keyring is available, secrets are requested again instead of saved in
plaintext. Type `exit` or `quit` to leave chat.

## Commands

```console
qp                      # Set up if needed, then start chat
qp connect              # Change the database connection
qp key                  # Change the Gemini API key
qp reset                # Delete saved settings and keyring secrets
qp --db URL             # Use a database URL for this run only
qp --help
qp --version
```

Use `querypilot` instead of `qp` for the same commands. `--db URL` does not
replace the saved connection. `--help` and `--version` work without a database
or API key.

Environment variables can override saved values: `DATABASE_URL` overrides the
saved database connection, and `GEMINI_API_KEY` and `GEMINI_MODEL` configure
Gemini. QueryPilot also loads `.env` from the directory where you run the
command; existing process environment variables take precedence.

## Use a read-only database user

Never connect QueryPilot with administrator or database-owner credentials.
Create a separate account with only the read access it needs. Run provisioning
commands with an administrator account, but do not use that account in
QueryPilot.

For PostgreSQL, replace `analytics`, `public`, and `app_owner` with your
database, schema, and the role that creates tables. Use a unique placeholder
password of your own:

```sql
CREATE ROLE querypilot_reader LOGIN
  PASSWORD 'replace-with-a-unique-password';
GRANT CONNECT ON DATABASE analytics TO querypilot_reader;
GRANT USAGE ON SCHEMA public TO querypilot_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO querypilot_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE app_owner IN SCHEMA public
  GRANT SELECT ON TABLES TO querypilot_reader;
```

To allow access only to specific tables, grant `SELECT` on those tables
instead, for example:

```sql
GRANT SELECT ON TABLE public.customers, public.orders
  TO querypilot_reader;
```

The `GRANT SELECT ON ALL TABLES` command covers existing tables only. New
tables need their own `GRANT SELECT`, or default privileges configured for
each role that creates them.

For MySQL, this example grants `SELECT` only on the `analytics` database.
Replace `localhost` with the application host or IP as appropriate:

```sql
CREATE USER 'querypilot_reader'@'localhost'
  IDENTIFIED BY 'replace-with-a-unique-password';
GRANT SELECT ON analytics.* TO 'querypilot_reader'@'localhost';
```

QueryPilot accepts one `SELECT` statement per call and caps results at 20 rows.
PostgreSQL and MySQL queries use read-only transactions; SQLite connections
enable `query_only`. These app-level checks are a second layer: database
permissions are the real protection against writes. The database schema and
query results are sent to Gemini to answer your questions. Do not connect a
database or ask questions containing information you are not comfortable
sending to Gemini.

## Connection examples

### SQLite

Choose SQLite during setup and enter an existing database file, such as
`./analytics.db` or `C:\data\analytics.db`. The path prompt supports Tab
completion. QueryPilot will not create a missing database file. The file must
also be accessible to your operating-system user.

### Local or remote PostgreSQL and MySQL

Choose PostgreSQL or MySQL, then select Local or Remote and enter the host,
port, database, username, and password. Local defaults are `localhost` with
port `5432` for PostgreSQL or `3306` for MySQL. For a remote server, enter its
reachable host and port. QueryPilot includes the PostgreSQL and MySQL drivers
and safely builds connection URLs for passwords with special characters.

You can also provide a SQLAlchemy URL for a one-time connection. URL
credentials containing characters such as `@`, `/`, or `:` must be
percent-encoded:

```console
qp --db "postgresql+psycopg://querypilot_reader:encoded-password@localhost:5432/analytics"
qp --db "mysql+pymysql://querypilot_reader:encoded-password@localhost:3306/analytics"
```

### SSH tunnel

If the database is not directly reachable, create a local tunnel:

```console
ssh -N -L 5433:127.0.0.1:5432 user@bastion.example.com
```

Keep it running, then connect to host `127.0.0.1` and port `5433`. For MySQL,
forward a different local port to the server's MySQL port and use that port.

## Troubleshooting

- **Database connection failed:** Check the host, port, database, username,
  password, network access, tunnel, and read permissions. On failure, choose
  Retry, Change details, or Cancel. Ctrl+C cancels setup without saving
  unvalidated settings.
- **Wrong saved connection:** `DATABASE_URL`, including one loaded from the
  working directory's `.env`, overrides the saved connection. Unset or update
  it to use saved settings, or run `qp connect`.
- **Gemini key or network error:** Check that the key is valid and can access
  Gemini, and that your network can reach the API. Run `qp key` to replace the
  saved key.
- **Keyring unavailable:** QueryPilot never stores secrets in plaintext.
  Configure a supported operating-system keyring or enter secrets again when
  prompted on a later run.
- **Command usage:** Run `qp --help` or `querypilot --help`.

## Contact

For work or collaboration: [himan7u@gmail.com](mailto:himan7u@gmail.com)
