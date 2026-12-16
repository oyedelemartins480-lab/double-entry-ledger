from ledger import InsufficientFunds, Ledger


def naira(kobo):
    return f"{'-' if kobo < 0 else ''}₦{abs(kobo) / 100:,.2f}"


books = Ledger()
books.open_account("bank", may_overdraw=True)  # the outside world
for name in ("ada", "tobi", "fees"):
    books.open_account(name)

books.transfer("dep-1", "bank", "ada", 10_000_00, memo="Ada tops up")
books.transfer("pay-1", "ada", "tobi", 4_000_00, fee=25_00, memo="Lunch")
books.reverse("pay-1", "rev-1")
books.transfer("pay-2", "ada", "tobi", 2_500_00, fee=25_00, memo="Lunch, right price")

try:
    books.transfer("pay-3", "tobi", "ada", 9_000_00)
except InsufficientFunds as err:
    print("Tobi sends ₦9,000:", err, "\n")

print("Ada's statement")
for row in books.statement("ada"):
    print(f"  {row['reference']:<7}{row['memo']:<24}{naira(row['amount']):>13}{naira(row['balance']):>13}")

print("\nEvery account")
total = 0
for name in ("ada", "tobi", "fees", "bank"):
    total += books.balance(name)
    print(f"  {name:<6}{naira(books.balance(name)):>13}")
print(f"  {'total':<6}{naira(total):>13}")
books.audit()
