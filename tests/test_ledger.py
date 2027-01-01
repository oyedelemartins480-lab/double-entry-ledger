import random
import sqlite3
from threading import Thread

import pytest

from ledger import Duplicate, InsufficientFunds, Ledger, LedgerError


@pytest.fixture
def books(tmp_path):
    b = Ledger(str(tmp_path / "l.db"))
    b.open_account("bank", may_overdraw=True)
    for name in ("ada", "tobi", "fees"):
        b.open_account(name)
    b.transfer("dep", "bank", "ada", 1000)
    return b


def test_transfer_with_fee(books):
    books.transfer("t", "ada", "tobi", 500, fee=10)
    assert [books.balance(a) for a in ("ada", "tobi", "fees", "bank")] == [490, 500, 10, -1000]
    books.audit()


def test_cannot_spend_more_than_you_have_and_nothing_is_left_behind(books):
    books.transfer("exact", "ada", "tobi", 1000)
    with pytest.raises(InsufficientFunds):
        books.transfer("more", "ada", "tobi", 1)
    assert books.balance("ada") == 0
    assert books.db.execute("SELECT COUNT(*) FROM transfers WHERE reference = 'more'").fetchone()[0] == 0


def test_same_reference_moves_money_once(books):
    books.transfer("t", "ada", "tobi", 100)
    with pytest.raises(Duplicate):
        books.transfer("t", "ada", "tobi", 100)
    assert books.balance("tobi") == 100


def test_unbalanced_and_empty_entries_are_refused(books):
    for entries in ({"ada": -100, "tobi": 99}, {}, {"ada": 100}):
        with pytest.raises(LedgerError, match="balance"):
            books.post("x", "", entries)
    with pytest.raises(TypeError):
        books.post("x", "", {"ada": -1.5, "tobi": 1.5})


def test_reversal(books):
    books.transfer("t", "ada", "tobi", 500, fee=10)
    books.reverse("t", "undo")
    assert [books.balance(a) for a in ("ada", "tobi", "fees")] == [1000, 0, 0]
    with pytest.raises(Duplicate):
        books.reverse("t", "undo-again")


def test_reversal_fails_if_the_money_is_already_spent(books):
    books.transfer("t", "ada", "tobi", 500)
    books.transfer("spend", "tobi", "bank", 400)
    with pytest.raises(InsufficientFunds):
        books.reverse("t", "undo")


def test_bad_requests(books):
    for args in (("ada", "tobi", 0), ("ada", "tobi", -5), ("ada", "ada", 5), ("ada", "nobody", 5)):
        with pytest.raises(LedgerError):
            books.transfer("x", *args)
    with pytest.raises(LedgerError):
        books.balance("nobody")


@pytest.mark.parametrize("sql", [
    "UPDATE entries SET amount = 999999 WHERE account = 'ada'",
    "DELETE FROM entries",
    "DELETE FROM transfers",
    "UPDATE transfers SET memo = 'nothing to see here'",
    "INSERT INTO entries (transfer_id, account, amount) VALUES (1, 'ada', 5000)",
])
def test_raw_sql_cannot_rewrite_history(books, sql):
    with pytest.raises(sqlite3.IntegrityError):
        books.db.execute(sql)
    assert books.balance("ada") == 1000


def test_statement_runs_to_the_balance(books):
    books.transfer("a", "ada", "tobi", 300)
    books.transfer("b", "tobi", "ada", 50)
    assert [r["balance"] for r in books.statement("ada")] == [1000, 700, 750]


def test_random_activity_always_balances(books):
    rng, people = random.Random(5), ["ada", "tobi", "fees"]
    for i in range(500):
        source, to = rng.sample(people, 2)
        try:
            books.transfer(f"r{i}", source, to, rng.randint(1, 400), fee=rng.choice([0, 0, 5]))
        except InsufficientFunds:
            pass
        assert all(books.balance(p) >= 0 for p in people)
    books.audit()
    assert sum(books.balance(p) for p in people) == 1000


def test_twenty_connections_cannot_spend_the_same_money(books, tmp_path):
    path, results = str(tmp_path / "l.db"), []

    def spend(i):
        mine = Ledger(path)
        try:
            mine.transfer(f"race-{i}", "ada", "tobi", 300)
            results.append("ok")
        except InsufficientFunds:
            results.append("no")

    threads = [Thread(target=spend, args=(i,)) for i in range(20)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert results.count("ok") == 3 and len(results) == 20
    assert books.balance("ada") == 100
    books.audit()


def test_statement_of_unknown_account_is_an_error(books):
    with pytest.raises(LedgerError, match="unknown account"):
        books.statement("nobody")
