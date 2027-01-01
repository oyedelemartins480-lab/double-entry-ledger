"""The Python side: opens transactions and turns database refusals into clear errors."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from importlib.resources import files


class LedgerError(Exception):
    pass


class InsufficientFunds(LedgerError):
    pass


class Duplicate(LedgerError):
    """This reference was already posted. Safe to treat as success on a retry."""


class Ledger:
    def __init__(self, path: str = ":memory:"):
        self.db = sqlite3.connect(path, timeout=15, isolation_level=None, check_same_thread=False)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(files("ledger").joinpath("schema.sql").read_text(encoding="utf-8"))

    @contextmanager
    def _writing(self):
        # IMMEDIATE takes the write lock up front. Two people spending the same
        # balance queue up, and the second sees what the first left behind.
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException as err:
            self.db.execute("ROLLBACK")
            if isinstance(err, sqlite3.IntegrityError):
                raise self._explain(str(err)) from err
            raise

    @staticmethod
    def _explain(message: str) -> LedgerError:
        if "insufficient funds" in message:
            return InsufficientFunds("insufficient funds")
        if "transfers.reference" in message:
            return Duplicate("this reference was already used")
        if "transfers.reverses" in message:
            return Duplicate("this transfer was already reversed")
        if "FOREIGN KEY" in message:
            return LedgerError("unknown account")
        return LedgerError(message)

    def open_account(self, name: str, may_overdraw: bool = False) -> None:
        with self._writing():
            if self.db.execute("SELECT 1 FROM accounts WHERE name = ?", (name,)).fetchone():
                raise LedgerError(f"{name} already exists")
            self.db.execute("INSERT INTO accounts VALUES (?, ?)", (name, int(may_overdraw)))

    def post(self, reference: str, memo: str, entries: dict[str, int], _reverses: int | None = None) -> int:
        """Record one movement across any number of accounts. The amounts must add up to zero."""
        if any(type(v) is not int for v in entries.values()):
            raise TypeError("amounts are whole numbers of kobo")
        with self._writing():
            tid = self.db.execute("INSERT INTO transfers (reference, memo, reverses) VALUES (?, ?, ?)",
                                  (reference, memo, _reverses)).lastrowid
            self.db.executemany("INSERT INTO entries (transfer_id, account, amount) VALUES (?, ?, ?)",
                                [(tid, account, amount) for account, amount in entries.items()])
            self.db.execute("UPDATE transfers SET sealed = 1 WHERE id = ?", (tid,))
        return tid

    def transfer(self, reference: str, source: str, to: str, amount: int, fee: int = 0, memo: str = "") -> int:
        """Move money, with an optional fee paid by the sender into the 'fees' account."""
        if amount <= 0 or fee < 0:
            raise LedgerError("amount must be positive")
        if source == to:
            raise LedgerError("source and destination are the same")
        entries = {source: -(amount + fee), to: amount}
        if fee:
            entries["fees"] = entries.get("fees", 0) + fee
        return self.post(reference, memo or f"{source} to {to}", entries)

    def reverse(self, reference: str, new_reference: str) -> int:
        """Undo a transfer by posting its mirror image."""
        row = self.db.execute("SELECT id, memo FROM transfers WHERE reference = ?", (reference,)).fetchone()
        if not row:
            raise LedgerError(f"no transfer called {reference}")
        mirror = {a: -v for a, v in self.db.execute("SELECT account, amount FROM entries WHERE transfer_id = ?", (row[0],))}
        return self.post(new_reference, f"Reversal of: {row[1]}", mirror, _reverses=row[0])

    def balance(self, account: str) -> int:
        """Nothing stores a balance. It is always the sum of what happened."""
        if not self.db.execute("SELECT 1 FROM accounts WHERE name = ?", (account,)).fetchone():
            raise LedgerError("unknown account")
        return self.db.execute("SELECT COALESCE(SUM(amount), 0) FROM entries WHERE account = ?", (account,)).fetchone()[0]

    def statement(self, account: str) -> list[dict]:
        """Every movement on an account with the balance after each one."""
        self.balance(account)  # a mistyped name must not look like an empty account
        rows = self.db.execute("""
            SELECT t.created_at, t.reference, t.memo, e.amount, SUM(e.amount) OVER (ORDER BY e.id)
            FROM entries e JOIN transfers t ON t.id = e.transfer_id WHERE e.account = ? ORDER BY e.id""", (account,))
        return [dict(zip(("when", "reference", "memo", "amount", "balance"), r)) for r in rows]

    def audit(self) -> None:
        """Every kobo that exists came from somewhere, so all accounts together add up to zero."""
        total = self.db.execute("SELECT COALESCE(SUM(amount), 0) FROM entries").fetchone()[0]
        if total:
            raise LedgerError(f"the books are off by {total}")
        unfinished = self.db.execute("SELECT COUNT(*) FROM transfers WHERE sealed = 0").fetchone()[0]
        if unfinished:
            raise LedgerError(f"{unfinished} unsealed transfer(s)")
