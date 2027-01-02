# Stage 2: API skeleton

Branch: `stage-2/api-skeleton`

This branch starts the backend: a FastAPI program that reads its settings, opens a pool of connections to PostgreSQL and answers to `GET /health`. It has no trips yet.

| File | Purpose |
|---|---|
| `app/config.py` | Reads the `POSTGRES_*` variables and stops if one is missing |
| `app/db.py` | Opens and closes the connection pool |
| `app/main.py` | The API, with `GET /health` |
| `pyproject.toml` | Dependencies, and the commands `db`, `dev` and `test` |
| `tests/test_health.py` | `/health` with and without the database |
| `.agents/`, `.claude/` | FastAPI instructions for AI assistants, installed by [`library-skills`](https://library-skills.io). The links work after `uv sync` |

## Run it

```bash
uv run poe dev     # starts PostgreSQL, then the API: http://localhost:8000/docs
uv run poe test
uv run poe         # lists the commands
```

uv has no scripts like those of `package.json` ([open request](https://github.com/astral-sh/uv/issues/5903)), so the commands are [Poe the Poet](https://poethepoet.natn.io/index.html) tasks in `pyproject.toml`. `envfile` loads `.env`, and `deps` starts PostgreSQL first. A `Makefile` was the alternative: no dependency to install, but one more file, and `make` is usually missing on Windows.

`fastapi dev` restarts at every change of the code. `fastapi run` is the production command. Both find the API from `entrypoint` in `pyproject.toml`.

## Settings

- **No default values.** The API stops at startup and lists all the missing variables together. With `os.environ["..."]` it would stop at the first one.
- **Types are checked.** `POSTGRES_PORT=abc` is an error at startup, not at the first connection.
- **The password is a `SecretStr`.** It is printed as `**********`. The real value needs an explicit `get_secret_value()`.
- **`hide_input_in_errors`.** Without it, a validation error also prints the values it received, and the password is one of them.

## Connection pool

Opening a connection takes time: network, login, and a new process inside PostgreSQL. The pool keeps some open and lends them to the requests.

| Setting | Value | Why |
|---|---|---|
| `min_size` | 2 | Always open, ready for the first requests |
| `max_size` | 10 | The API cannot use more than 10 of the connections of PostgreSQL (100 by default) |
| `timeout` | 3 s | How long a request waits for a connection. The default, 30 s, leaves the client waiting too long |
| `connect_timeout` | 3 s | How long a single connection attempt may take |
| `check` | `check_connection` | Tries a connection before lending it: after a restart of PostgreSQL the old ones are dead |

- **One pool for the whole API.** `scope="lifespan"` tells FastAPI to call `get_pool` once at startup, and to close the pool at shutdown. What is before `yield` opens, what is after closes.
- **The API starts even if PostgreSQL is down.** The pool connects in the background, and `/health` answers `503` in the meantime.
- **`with pool.connection()`** takes a connection and always gives it back, with a commit, or a rollback if there is an error.
- **Cost of `check`:** one more round trip to the database for each loan. Here it is worth it: no request fails because of a dead connection.

## Health check

`GET /health` runs `SELECT 1`, which reads no table: it only proves that the database answers.

- **`503 Service Unavailable`, not `500`.** `500` means a bug in the API. `503` means that the API works but cannot serve now, so the client can try again.
- **`psycopg.OperationalError`** is the error of a lost connection. `PoolTimeout`, when no connection is free in time, is one of its subclasses.
- **The details stay in the log.** The client reads only `Database unavailable`, without hosts and ports.
- **`def`, not `async def`.** The pool is synchronous, so it blocks the thread that uses it. FastAPI runs a `def` function in a separate thread. Inside `async def` the same code would stop all the other requests.

## PostgreSQL stops and comes back

Measured on a separate container, with the API always running:

| PostgreSQL | `/health` | Time |
|---|---|---|
| Running | `200` | 12-17 ms |
| Stopped | `503` | 3.0 s |
| Started again after about 30 s | `200` | 2.5 s |
| Restarted quickly, old connections dead | `200` | 26 ms |

The API was never restarted. The third row is slow because the pool spaces out its attempts while the database is down, so after a longer stop it may take longer to notice.

## Tests

- **`with TestClient(app)`** starts and stops the API. Without `with`, the startup does not run and the pool does not exist.
- **The database is the local one.** `/health` only reads, so there is no risk. Tests that write will use a separate database.
- **The `503` test** uses port 1, where nothing answers. It takes 3 seconds, which is the `timeout` of the pool.

## Review questions

1. Why is it better to stop at startup if a variable is missing?
2. What does a connection pool save?
3. What happens to the eleventh request, if 10 are using all the connections?
4. Why `503` and not `500`?
5. Why is `health` a `def` and not an `async def`?

<details>
<summary>Answers</summary>

**1. Why is it better to stop at startup if a variable is missing?**

The error appears to those who are starting the API, with the name of the variable. Otherwise the API looks fine and the first user finds the problem.

**2. What does a connection pool save?**

The time to open a connection at every request. It also limits how many connections the API can open.

**3. What happens to the eleventh request, if 10 are using all the connections?**

It waits up to 3 seconds. If a connection comes back, the request goes on, otherwise it receives `PoolTimeout`, which `/health` turns into a `503`.

**4. Why `503` and not `500`?**

The API has no bug: something it needs is missing for now. Clients and load balancers know that they can try again later.

**5. Why is `health` a `def` and not an `async def`?**

The pool is synchronous. In an `async def` it would block the event loop, and with it all the other requests.

</details>
