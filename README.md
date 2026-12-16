<p align="center"><img src="assets/banner.svg" alt="double-entry-ledger" width="100%"></p>

[![CI](https://github.com/oyedelemartins480-lab/double-entry-ledger/actions/workflows/ci.yml/badge.svg)](https://github.com/oyedelemartins480-lab/double-entry-ledger/actions/workflows/ci.yml) ![Python 3.10+](https://img.shields.io/badge/Python%203.10%2B-60a5fa?style=flat&labelColor=0e131b) ![SQLite](https://img.shields.io/badge/SQLite-60a5fa?style=flat&labelColor=0e131b) ![zero dependencies](https://img.shields.io/badge/zero%20dependencies-60a5fa?style=flat&labelColor=0e131b) [![MIT](https://img.shields.io/badge/licence-MIT-8b98a9?style=flat)](LICENSE)

The obvious way to build a wallet is a `balance` column you add to and subtract from. It works until the day a balance is wrong and nobody can say why. Banks solved this about five hundred years ago.

```console
$ python demo.py
Tobi sends ₦9,000: insufficient funds 

Ada's statement
  dep-1  Ada tops up                ₦10,000.00   ₦10,000.00
  pay-1  Lunch                      -₦4,025.00    ₦5,975.00
  rev-1  Reversal of: Lunch          ₦4,025.00   ₦10,000.00
  pay-2  Lunch, right price         -₦2,525.00    ₦7,475.00

Every account
  ada       ₦7,475.00
  tobi      ₦2,500.00
  fees         ₦25.00
  bank    -₦10,000.00
  total         ₦0.00
```

That last line is the point. **Every kobo in the system adds up to zero, always.** If it doesn't, something is broken, and you know today, not at the end of the year.

## The idea

Money is never created or destroyed. It only moves. So every movement is written down twice: where it left, and where it arrived.

| ₦4,000 from Ada to Tobi, with a ₦25 fee | |
| --- | --- |
| ada | −4,025.00 |
| tobi | +4,000.00 |
| fees | +25.00 |
| **sum** | **0.00** |

Three things follow:

- **There's no balance column.** A balance is the sum of everything that happened to an account, so it always comes with its own explanation.
- **Nothing is ever edited.** The ₦4,000 mistake in the demo is still there, followed by its reversal. Auditors, and you at 2am, need to see both.
- **The outside world is an account too.** When Ada tops up, `bank` goes down by the same amount. It's the only kind of account allowed below zero.

## Use it

```bash
pip install git+https://github.com/oyedelemartins480-lab/double-entry-ledger
```

```python
from ledger import Ledger, InsufficientFunds, Duplicate

books = Ledger("wallet.db")
books.open_account("bank", may_overdraw=True)
books.open_account("ada")

books.transfer("topup-981", "bank", "ada", 1_000_000)      # kobo
books.transfer("pay-77", "ada", "tobi", 400_000, fee=2_500) # fee goes to "fees"
books.reverse("pay-77", "refund-77")
books.post("split-5", "Dinner", {"ada": -900, "tobi": 450, "musa": 450})

books.balance("ada")
books.statement("ada")
books.audit()
```

The first argument is your reference. Send the same one twice and you get `Duplicate`, not a second payment, so retries are safe.

## The database enforces the rules

The checks are triggers in [`schema.sql`](ledger/schema.sql), not `if` statements in Python. Even someone with a SQL prompt can't post a transfer that doesn't balance or quietly change an old one:

```console
$ python -c "from ledger import Ledger; b=Ledger(); b.open_account('bank',True); b.open_account('ada'); b.transfer('t','bank','ada',500); b.db.execute('UPDATE entries SET amount=999999')" 2>&1 | tail -1
sqlite3.IntegrityError: the ledger is append-only
```

(They could still drop the trigger. In production, the app's database user shouldn't be allowed to.)

## The race everyone forgets

Ada has ₦1,000 and taps "send ₦1,000" on two phones. Both requests read the balance, both see enough, both send. Here each write takes the lock *before* looking, so the second sees what the first left. A test opens twenty connections that all try to spend the same money.

## Growing up

Summing every entry gets slow at millions of rows. The usual fix is to save a checkpoint balance per account every so often and add only what came after it. The entries stay the truth; the checkpoint is just a shortcut you can always rebuild. On Postgres, lock the account rows with `SELECT … FOR UPDATE` in a fixed order.

## Licence

MIT. See [LICENSE](LICENSE).

---

Built by [Martins Oyedele](https://wmars.live) in Lagos, Nigeria.
