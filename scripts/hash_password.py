import bcrypt
import sys


if len(sys.argv) != 2:
    print("Usage: python scripts/hash_password.py <password>")
    raise SystemExit(1)

password = sys.argv[1]
print(bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode())
