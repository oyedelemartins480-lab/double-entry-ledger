-- The rules live in the database, so a bug in the code above can't break them.

CREATE TABLE IF NOT EXISTS accounts (
    name         TEXT PRIMARY KEY,
    may_overdraw INTEGER NOT NULL DEFAULT 0   -- 1 for the outside world: banks, fees, refunds
) STRICT;

CREATE TABLE IF NOT EXISTS transfers (
    id         INTEGER PRIMARY KEY,
    reference  TEXT NOT NULL UNIQUE,          -- sending the same one twice is refused
    memo       TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    reverses   INTEGER UNIQUE REFERENCES transfers(id),
    sealed     INTEGER NOT NULL DEFAULT 0
) STRICT;

CREATE TABLE IF NOT EXISTS entries (
    id          INTEGER PRIMARY KEY,
    transfer_id INTEGER NOT NULL REFERENCES transfers(id),
    account     TEXT NOT NULL REFERENCES accounts(name),
    amount      INTEGER NOT NULL CHECK (amount <> 0)   -- kobo: + came in, - went out
) STRICT;

CREATE INDEX IF NOT EXISTS entries_by_account ON entries (account, id);

-- Sealing a transfer is the moment it counts. Both rules are checked here.
CREATE TRIGGER IF NOT EXISTS must_balance BEFORE UPDATE OF sealed ON transfers
WHEN (SELECT COALESCE(SUM(amount), 1) FROM entries WHERE transfer_id = NEW.id) <> 0
BEGIN SELECT RAISE(ABORT, 'transfer does not balance'); END;

CREATE TRIGGER IF NOT EXISTS no_overdraft BEFORE UPDATE OF sealed ON transfers
WHEN EXISTS (
    SELECT 1 FROM accounts a
    WHERE a.may_overdraw = 0
      AND a.name IN (SELECT account FROM entries WHERE transfer_id = NEW.id AND amount < 0)
      AND (SELECT SUM(amount) FROM entries WHERE account = a.name) < 0)
BEGIN SELECT RAISE(ABORT, 'insufficient funds'); END;

-- History is never edited. Mistakes are fixed with a new, opposite transfer.
CREATE TRIGGER IF NOT EXISTS no_late_entries BEFORE INSERT ON entries
WHEN (SELECT sealed FROM transfers WHERE id = NEW.transfer_id) = 1
BEGIN SELECT RAISE(ABORT, 'transfer is sealed'); END;
CREATE TRIGGER IF NOT EXISTS entries_no_update BEFORE UPDATE ON entries
BEGIN SELECT RAISE(ABORT, 'the ledger is append-only'); END;
CREATE TRIGGER IF NOT EXISTS entries_no_delete BEFORE DELETE ON entries
BEGIN SELECT RAISE(ABORT, 'the ledger is append-only'); END;
CREATE TRIGGER IF NOT EXISTS transfers_no_delete BEFORE DELETE ON transfers
BEGIN SELECT RAISE(ABORT, 'the ledger is append-only'); END;
CREATE TRIGGER IF NOT EXISTS transfers_no_update BEFORE UPDATE ON transfers WHEN OLD.sealed = 1
BEGIN SELECT RAISE(ABORT, 'the ledger is append-only'); END;
