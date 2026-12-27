import secrets

email = input("Your Gmail address: ").strip()
pw = input("Your 16-letter app password: ").replace(" ", "")

if "@" not in email or email.startswith("yourname") or len(pw) != 16:
    print("Not saved. Use your real Gmail and the 16-letter app password.")
else:
    with open(".env", "w") as f:
        f.write(f"SECRET_KEY={secrets.token_hex(32)}\nMAIL_USER={email}\nMAIL_PASS={pw}\n")
    print("Saved.")