# Stage 1: break it

Branch: `stage-1/break-it`

This branch breaks the database on purpose, to see each problem happen before solving it.

| Exercise | Status |
|---|---|
| [Deadlock](#deadlock) | Done |
| [Lost update](#lost-update) | Done |
| [8 useless indexes](#8-useless-indexes) | Done |
| [Bloated table](#bloated-table) | Done |

## Setup

A small table for the experiments, so a wrong `COMMIT` never touches `trips`:

```sql
CREATE TABLE lab_trips (id INT PRIMARY KEY, tips DECIMAL(10, 2) NOT NULL);
INSERT INTO lab_trips VALUES (1, 0), (2, 0);
```

Two terminals, A and B, each with its own `psql`:

```bash
docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

The prompt shows the state of the transaction:

| Prompt | Meaning |
|---|---|
| `taxi=#` | No open transaction |
| `taxi=*#` | Open transaction |
| `taxi=!#` | Failed transaction: only `ROLLBACK` gets out of it |

## Waiting for a lock

Before the deadlock, a normal wait:

| Step | Terminal A | Terminal B |
|---|---|---|
| 1 | `BEGIN;` | `BEGIN;` |
| 2 | `UPDATE lab_trips SET tips = tips + 1 WHERE id = 1;` | |
| 3 | | the same `UPDATE`: it waits |
| 4 | `COMMIT;` or `ROLLBACK;` | it continues |

**Why B waits.** A has changed the row, but has not decided yet whether to keep the change. B must calculate `tips + 1`, and does not know from which value: 1 if A commits, 0 if A rolls back. If B started from 0 without waiting, one of the two increments would be lost.

**The lock lasts until the end of the transaction**, not of the `UPDATE`. Without `BEGIN` each command is its own transaction, so the lock is released immediately and nobody notices it.

| Command in B, while A is open | Waits? | Why |
|---|---|---|
| `UPDATE` on row 1 | Yes | Same row |
| `UPDATE` on row 2 | No | The lock is on the row, not on the table |
| `SELECT` on row 1 | No | It reads the last committed version |

### Who is blocking whom

```sql
SELECT pid, pg_blocking_pids(pid) AS blocked_by, wait_event_type, query
FROM pg_stat_activity
WHERE cardinality(pg_blocking_pids(pid)) > 0;
```

```text
 pid | blocked_by | wait_event_type |                       query
-----+------------+-----------------+----------------------------------------------------
 368 | {312}      | Lock            | UPDATE lab_trips SET tips = tips + 1 WHERE id = 1;
```

By default this wait has no time limit: if A never ends, B stays there.

### Row versions: MVCC

MVCC (*Multi-Version Concurrency Control*) does not cause the wait. It explains the opposite: why the `SELECT` does **not** wait. An `UPDATE` does not overwrite the row. It writes a new version and marks the old one as replaced.

While A was still open, a third terminal read row 1:

```sql
SELECT ctid, xmin, xmax, tips FROM lab_trips WHERE id = 1;
```

```text
 ctid  | xmin  | xmax  | tips
-------+-------+-------+------
 (0,1) | 79117 | 79120 | 0.00
```

| Column | Meaning |
|---|---|
| `ctid` | Physical position of this version: page 0, position 1 |
| `xmin` | Transaction that created it, here the `INSERT` |
| `xmax` | Transaction that is replacing it, here A |

`xmax` is set, but transaction 79120 is still open, so the replacement does not count yet and the old version is the valid one.

- **Readers choose a version**, so they do not wait for writers.
- **Writers need the last version**, so they wait for each other on the same row.
- **The old versions stay in the table** as dead rows until `VACUUM`. This is the subject of the last exercise.

## Deadlock

In a normal wait, A is free to finish. In a deadlock each transaction waits for the other, so neither can.

### Causing it

| Step | Terminal A | Terminal B | Result |
|---|---|---|---|
| 1 | `BEGIN;` | `BEGIN;` | |
| 2 | `UPDATE lab_trips SET tips = tips + 1 WHERE id = 1;` | | A locks row 1 |
| 3 | | `UPDATE lab_trips SET tips = tips + 10 WHERE id = 2;` | B locks row 2 |
| 4 | `UPDATE lab_trips SET tips = tips + 1 WHERE id = 2;` | | A waits for B |
| 5 | | `UPDATE lab_trips SET tips = tips + 10 WHERE id = 1;` | B waits for A: deadlock |

```text
ERROR:  deadlock detected
DETAIL:  Process 368 waits for ShareLock on transaction 79123; blocked by process 312.
Process 312 waits for ShareLock on transaction 79124; blocked by process 368.
HINT:  See server log for query details.
CONTEXT:  while updating tuple (0,7) in relation "lab_trips"
```

The two lines of `DETAIL` are the circle: 368 (B) waits for 312 (A), and 312 waits for 368. The server log also shows the two queries:

```bash
docker compose logs postgres | grep -A 8 "deadlock detected"
```

### What happens

- **PostgreSQL cancels one transaction and the other continues.** The locks of the cancelled one are released at the error, before its `ROLLBACK`.
- **The check starts after 1 second of waiting** (`deadlock_timeout`). When A checked, the circle did not exist yet. When B checked, it did, so B cancelled itself. If the two block almost together, it can happen to either.
- **The whole transaction is lost, not only the last command.** After the `COMMIT` of A both rows were 1: the +10 of B on row 2 had succeeded, but it disappeared with the rest. This is atomicity.

### Removing it

Both transactions update the rows **in the same order**: first row 1, then row 2.

| Step | Terminal A | Terminal B | Result |
|---|---|---|---|
| 1 | `BEGIN;` | `BEGIN;` | |
| 2 | +1 on row 1 | | A locks row 1 |
| 3 | | +10 on row 1 | B waits, without any lock that A needs |
| 4 | +1 on row 2 | | It works immediately |
| 5 | `COMMIT;` | | B continues |
| 6 | | +10 on row 2, `COMMIT;` | |

Both rows went from 1 to 12, so no work was lost. There is still a wait, but not a circle.

In a real application:

- **Sort the ids** before updating more than one row.
- **Keep transactions short**: the less time a lock is held, the fewer the chances to cross another one.
- **Retry the whole transaction** on error `40P01`. The order does not cover everything, for example the locks taken by foreign keys or by other parts of the code.

### Mistakes along the way

- The first test was left open: A had neither committed nor rolled back, so B was still waiting. The `*` in the prompt shows it.

## Lost update

Two people record a tip on the same trip: A adds 5, B adds 3. The application reads the value, calculates, and writes the result. From 10, the right total is 18.

### Causing it

| Step | Terminal A | Terminal B |
|---|---|---|
| 1 | `BEGIN;` | `BEGIN;` |
| 2 | `SELECT tips FROM lab_trips WHERE id = 1;` reads 10 | |
| 3 | | the same `SELECT` reads 10 |
| 4 | `UPDATE lab_trips SET tips = 15 WHERE id = 1;` | |
| 5 | `COMMIT;` | |
| 6 | | `UPDATE lab_trips SET tips = 13 WHERE id = 1;` |
| 7 | | `COMMIT;` |

**The result is 13, without any error.** The 5 of A are lost.

The lock of A worked, but it protects only the writes. A normal `SELECT` takes no lock on the row, so B read 10 and kept it. At step 6 the row was free again, and PostgreSQL cannot know that 13 came from an old 10.

### The simplest solution: one `UPDATE`

```sql
UPDATE lab_trips SET tips = tips + 3 WHERE id = 1;
```

The database calculates from the last committed value, so there is no old value to write. A simple condition can stay in the same command, for example on a balance:

```sql
UPDATE accounts SET balance = balance - 30 WHERE id = 1 AND balance >= 30;
```

`UPDATE 0` means that the balance was not enough. The next two solutions are for when the calculation must pass through the application.

### Solution 1: `SELECT ... FOR UPDATE`

The lock is taken when reading, not when writing:

| Step | Terminal A | Terminal B |
|---|---|---|
| 1 | `BEGIN;` | `BEGIN;` |
| 2 | `SELECT tips FROM lab_trips WHERE id = 1 FOR UPDATE;` reads 10 | |
| 3 | | the same `SELECT ... FOR UPDATE`: it waits |
| 4 | `UPDATE lab_trips SET tips = 15 WHERE id = 1;` | |
| 5 | `COMMIT;` | it continues and reads **15** |
| 6 | | `UPDATE lab_trips SET tips = 18 WHERE id = 1;` |
| 7 | | `COMMIT;` |

| Command in B, while A holds the row | Waits? |
|---|---|
| `UPDATE` or `DELETE` on that row | Yes |
| `SELECT ... FOR UPDATE` on that row | Yes |
| Normal `SELECT` | No |
| Anything on another row | No |

It works only if everyone who reads in order to write uses `FOR UPDATE`. A normal `SELECT` followed by an `UPDATE` can still lose data.

### Solution 2: version check

No lock while reading. Each row has a version number, and the `UPDATE` works only if the version is still the one that was read.

```sql
ALTER TABLE lab_trips ADD COLUMN version INT NOT NULL DEFAULT 1;
```

| Step | Terminal | Command | Result |
|---|---|---|---|
| 1 | A | `SELECT tips, version FROM lab_trips WHERE id = 1;` | 10, version 1 |
| 2 | B | the same `SELECT` | 10, version 1 |
| 3 | A | `UPDATE lab_trips SET tips = 15, version = version + 1 WHERE id = 1 AND version = 1;` | `UPDATE 1` |
| 4 | B | `UPDATE lab_trips SET tips = 13, version = version + 1 WHERE id = 1 AND version = 1;` | `UPDATE 0` |

There is no `BEGIN`: reading and writing can be in different transactions. After step 4 the row has 15 and version 2, so the 5 of A are safe.

**`UPDATE 0` is not an error.** The application must check the number of rows. If it does not, the 3 of B are lost in silence. When it is 0, B starts again: it reads 15 and version 2, calculates 18, and writes with `AND version = 2`.

### Which one to use

| Situation | Choice |
|---|---|
| The database can calculate the new value in one command | Direct `UPDATE` |
| Read, decide in the code, write immediately after | `FOR UPDATE` |
| A long time between reading and writing, such as an open form | Version check |

| | `FOR UPDATE` | Version check |
|---|---|---|
| Idea | Prevents the conflict | Discovers the conflict |
| Name | Pessimistic locking | Optimistic locking |
| The second one | Waits | Tries again |
| Better when | Conflicts are frequent, transactions are short | Conflicts are rare |

### Mistakes along the way

- **`FOR UPDATE` without `BEGIN`.** In A the `SELECT` was a transaction by itself, so its lock was released immediately, without any warning. B took the lock, and it was A that waited at its `UPDATE`.
- **The right read, the wrong write.** B read 15 but still wrote 13, and on row 2. `FOR UPDATE` guarantees a fresh value, but the application has to use it.

## 8 useless indexes

An index makes some reads faster, but every `INSERT` must update all the indexes of the table. The test loads June 2025, 646,275 trips, into a copy:

```sql
CREATE TABLE lab_index (LIKE trips);
ALTER TABLE lab_index ADD PRIMARY KEY (id);

TRUNCATE lab_index;
INSERT INTO lab_index SELECT * FROM trips
WHERE trip_start_timestamp >= '2025-06-01' AND trip_start_timestamp < '2025-07-01';
```

The 8 indexes, one column each: `trip_id`, `tips`, `fare`, `trip_total`, `trip_seconds`, `trip_miles`, `pickup_area_id`, `payment_type_id`.

### Measurements

| | Primary key only | With 8 more indexes | |
|---|---|---|---|
| `INSERT` | 2,505 ms | 26,016 ms | 10.4 times slower |
| Per row | about 4 µs | about 40 µs | |
| Table | 100 MB | 100 MB | |
| Indexes | 14 MB | 149 MB | larger than the table |

Median of 3 runs. Without the indexes, a first run of 3,368 ms was not counted. With the indexes there were only 3 runs, all counted: 25,919, 26,016 and 27,213 ms.

| Index | Size |
|---|---|
| `trip_id` | 55 MB |
| `trip_total` | 17 MB |
| `trip_miles` | 17 MB |
| `fare` | 16 MB |
| `tips` | 15 MB |
| Primary key | 14 MB |
| `trip_seconds` | 5,720 kB |
| `pickup_area_id` | 4,296 kB |
| `payment_type_id` | 4,112 kB |

### What they show

- **The data is the same, the extra 23.5 seconds are only for the indexes**: almost 3 seconds each on average. A new row goes to the end of the table, but in each index it must go to its place in the order. That is over 5 million more insertions.
- **The primary key costs little**, because the ids arrive almost in order and are added at the end.
- **`trip_id` is more than a third of the total**: a long text, random and always different.
- **Repeated values are stored once in `INT` columns**, with the list of their rows (deduplication). This is why `payment_type_id` takes 4 MB. It does not work on `DECIMAL` and `FLOAT`, so `tips` takes 15 MB even with many repeated values.

### Indexes after the data

The same 9 indexes on the same rows, but the 8 extra ones are created after the `INSERT`:

| | Indexes before the data | Indexes after the data |
|---|---|---|
| `INSERT` | 26,016 ms | 2,458 ms |
| 8 `CREATE INDEX` | almost nothing, the table is empty | 5,661 ms |
| **Total** | **26,016 ms** | **8,119 ms** |
| Size of the indexes | 149 MB | 124 MB |

One run for the second column. It is about 3 times faster, because `CREATE INDEX` sorts all the values once and writes the index in order, instead of looking for the place of each row. The pages are also fuller, so the indexes are 17% smaller.

This is good for the first load of a table. For a table already in use it is not free: until the indexes are back, the queries are slow and a `UNIQUE` index does not stop duplicates. They must also be created again on all the rows, not only on the new ones.

## Bloated table

An `UPDATE` writes a new version of the row and leaves the old one. Here all the rows of a copy of June 2025 are updated:

```sql
CREATE TABLE lab_bloat (LIKE trips) WITH (autovacuum_enabled = false);
ALTER TABLE lab_bloat ADD PRIMARY KEY (id);
INSERT INTO lab_bloat SELECT * FROM trips
WHERE trip_start_timestamp >= '2025-06-01' AND trip_start_timestamp < '2025-07-01';

UPDATE lab_bloat SET tips = tips + 1;
```

**`autovacuum_enabled = false`** is only for the experiment. Autovacuum is a background process that checks the tables about every minute, and runs a normal `VACUUM` on those with too many dead rows, by default over about 20%. It could have cleaned the table between two measurements. In production it stays on.

### Measurements

```sql
SELECT pg_size_pretty(pg_relation_size('lab_bloat')) AS table_size,
       pg_size_pretty(pg_indexes_size('lab_bloat')) AS indexes,
       pg_size_pretty(pg_total_relation_size('lab_bloat')) AS total,
       n_live_tup AS live, n_dead_tup AS dead
FROM pg_stat_user_tables WHERE relname = 'lab_bloat';
```

| After | Time | Table | Index | Total | Dead rows |
|---|---|---|---|---|---|
| `INSERT` | 2,335 ms | 100 MB | 14 MB | 114 MB | 0 |
| First `UPDATE` | 5,400 ms | 202 MB | 28 MB | 230 MB | 646,275 |
| `VACUUM` | 1,558 ms | 202 MB | 28 MB | 230 MB | 0 |
| Second `UPDATE` | 5,854 ms | 203 MB | 28 MB | 231 MB | 646,275 |
| `VACUUM FULL` | 2,145 ms | 102 MB | 14 MB | 116 MB | 0, see below |

One run for each step.

### What they show

- **The `UPDATE` doubled the table and the index** without adding a trip.
- **`VACUUM` removed the dead rows, but the file did not shrink.** The space is free for new rows of the same table, not for the operating system.
- **The second `UPDATE` used that space**, so the table stayed at 203 MB instead of growing to about 300 MB. Autovacuum does not make a table smaller, it stops it from growing.
- **`VACUUM FULL` gave the space back**, because it writes the table and its indexes again from zero.
- **After `VACUUM FULL` the counter still said 646,275 dead rows.** It is an old number: `VACUUM FULL` does not update it. The size shows that the dead rows are gone.

### `VACUUM` and `VACUUM FULL`

| | `VACUUM` | `VACUUM FULL` |
|---|---|---|
| What it does | Marks the space as reusable | Writes the table and the indexes again |
| Space given back to the system | Usually no | Yes |
| Other reads and writes | They continue | Blocked, `SELECT` too |
| Extra disk space | Almost none | As much as the new copy |
| When | Always, autovacuum does it | Rarely, on a very bloated table |

### The locks

Three terminals:

| Step | Terminal | Command | Result |
|---|---|---|---|
| 1 | B | `BEGIN; SELECT count(*) FROM lab_bloat;` | It finishes, the transaction stays open |
| 2 | A | `VACUUM lab_bloat;` | It works |
| 3 | A | `VACUUM FULL lab_bloat;` | It waits for B |
| 4 | C | `SELECT count(*) FROM lab_bloat;` | It waits for A |

The locks on the table, from `pg_locks`:

| Terminal | Lock | Granted | Waits for |
|---|---|---|---|
| B | `AccessShareLock` | Yes | - |
| A | `AccessExclusiveLock` | No | B |
| C | `AccessShareLock` | No | A |

- **A `SELECT` takes a light lock on the table**, kept until the end of the transaction. It does not stop reads, writes or a normal `VACUUM`, but it stops `VACUUM FULL`, which wants the table only for itself.
- **C is compatible with B, but it queues behind A.** Without the queue, `VACUUM FULL` would never start on a table that is always read.
- **One forgotten transaction and a `VACUUM FULL` that has not even started** are enough to stop all the reads.

The solution is a limit to the wait:

```sql
SET lock_timeout = '2s';
VACUUM FULL lab_bloat;
```

```text
ERROR:  canceling statement due to lock timeout
Time: 2001.060 ms
```

The command gives up, the queue is free again, and it can be tried later. The same is true for all the commands that take an `AccessExclusiveLock`, such as `DROP TABLE` and many `ALTER TABLE`.

## Clean up

```sql
RESET lock_timeout;
DROP TABLE lab_bloat, lab_trips;
```

## Questions

Try to answer out loud, without looking at the notes. The answers are hidden below.

1. Why does an `UPDATE` wait for another transaction on the same row?
2. When is a row lock released?
3. Why does a `SELECT` not wait for an `UPDATE` in progress?
4. What is the difference between a wait and a deadlock?
5. Which transaction does PostgreSQL cancel in a deadlock?
6. Why does the same order of updates prevent the deadlock?
7. After a deadlock error, why is it not enough to repeat the last command?
8. What is a lost update, and why is there no error?
9. Why does the lock of the first `UPDATE` not prevent it?
10. When is `SET tips = tips + 3` enough?
11. What does `FOR UPDATE` block, and what does it not block?
12. What happens with `FOR UPDATE` outside a transaction?
13. In the version check, what does `UPDATE 0` mean, and what must the application do?
14. When is the version check better than `FOR UPDATE`?
15. Why does an index slow down the writes?
16. Why does the primary key on `id` cost less than the index on `trip_id`?
17. Why is the index on `tips` larger than the one on `payment_type_id`?
18. Why is it faster to create the indexes after loading the data?
19. When is it not a good idea to drop the indexes before a load?
20. Why does an `UPDATE` of all the rows double the table?
21. After a `VACUUM` the table is as large as before. What was it for?
22. What is the difference between `VACUUM` and `VACUUM FULL`?
23. Why can a `VACUUM FULL` that is still waiting stop the reads?
24. What is `lock_timeout` for?

<details>
<summary>Answers</summary>

**1. Why does an `UPDATE` wait for another transaction on the same row?**

The new value must start from the last version of the row. Until the other transaction ends, nobody knows whether that version will be kept or cancelled.

**2. When is a row lock released?**

At the end of the transaction, with `COMMIT` or `ROLLBACK`, not at the end of the `UPDATE`. If the transaction fails, at the error.

**3. Why does a `SELECT` not wait for an `UPDATE` in progress?**

The `UPDATE` creates a new version of the row, and the old one stays readable. The `SELECT` reads the last committed version.

**4. What is the difference between a wait and a deadlock?**

In a wait, the transaction that holds the lock can finish. In a deadlock each one waits for the other, so none of them can finish by itself.

**5. Which transaction does PostgreSQL cancel in a deadlock?**

The one that discovers the circle, after waiting for `deadlock_timeout`. Often it is the last to arrive, but an application must not count on it.

**6. Why does the same order of updates prevent the deadlock?**

The second transaction stops at the first row, before taking any lock that the first one needs. The first can always finish.

**7. After a deadlock error, why is it not enough to repeat the last command?**

The whole transaction was cancelled, including the commands that had succeeded. All of them must be repeated, in a new transaction.

**8. What is a lost update, and why is there no error?**

Two transactions read the same value, and the second one to write overwrites the result of the first. For PostgreSQL they are two valid updates, one after the other.

**9. Why does the lock of the first `UPDATE` not prevent it?**

The second transaction had already read the old value, and a normal `SELECT` does not wait. When it writes, the lock has been released.

**10. When is `SET tips = tips + 3` enough?**

When the database can calculate the new value in one command, even with a condition in the `WHERE`. It is the first choice.

**11. What does `FOR UPDATE` block, and what does it not block?**

It blocks `UPDATE`, `DELETE` and other `FOR UPDATE` on the same row, until the end of the transaction. It does not block normal `SELECT`s or the other rows.

**12. What happens with `FOR UPDATE` outside a transaction?**

The `SELECT` is a transaction by itself, so the lock is released immediately. There is no error, but no protection either.

**13. In the version check, what does `UPDATE 0` mean, and what must the application do?**

Someone changed the row after it was read. The application must read it again, calculate again and retry. PostgreSQL does not report an error, so the number of rows must be checked.

**14. When is the version check better than `FOR UPDATE`?**

When conflicts are rare, or when a long time passes between reading and writing. A lock held while a person fills in a form would stop everyone else.

**15. Why does an index slow down the writes?**

Every new row must also be added to each index, in its place in the order. Here 8 more indexes made the `INSERT` 10 times slower.

**16. Why does the primary key on `id` cost less than the index on `trip_id`?**

The ids are short and arrive almost in order, so they are added at the end. `trip_id` is a long random text: each value takes more space and goes to a different point of the index.

**17. Why is the index on `tips` larger than the one on `payment_type_id`?**

Deduplication stores a repeated `INT` once, with the list of its rows. It does not work on `DECIMAL`, so `tips` has one entry for each row.

**18. Why is it faster to create the indexes after loading the data?**

`CREATE INDEX` sorts all the values once and writes the index in order. With the index already there, PostgreSQL looks for the right place at every row.

**19. When is it not a good idea to drop the indexes before a load?**

When the table is in use, or when the new rows are few compared to the existing ones. The queries lose their indexes, a `UNIQUE` no longer stops duplicates, and the indexes must be created again on the whole table.

**20. Why does an `UPDATE` of all the rows double the table?**

Each `UPDATE` writes a new version of the row. The old versions stay in the table as dead rows until `VACUUM`.

**21. After a `VACUUM` the table is as large as before. What was it for?**

The space of the dead rows can be used again. The next `UPDATE` fills it, instead of making the table grow.

**22. What is the difference between `VACUUM` and `VACUUM FULL`?**

`VACUUM` marks the space as reusable while the others keep working. `VACUUM FULL` writes the table again and gives the space back to the system, but blocks everyone, reads too, until it ends.

**23. Why can a `VACUUM FULL` that is still waiting stop the reads?**

It asks for a lock that is not compatible with any other. The commands that arrive later queue behind it, even if they only read.

**24. What is `lock_timeout` for?**

It limits the wait for a lock. The command fails with an error instead of keeping everyone else in the queue, and can be tried again later.

</details>
