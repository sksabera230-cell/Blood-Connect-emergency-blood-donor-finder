import os, smtplib
from email.message import EmailMessage
from dotenv import load_dotenv

load_dotenv(override=True)
user, pw = os.getenv("MAIL_USER"), os.getenv("MAIL_PASS")
print("MAIL_USER:", user)
print("Password length:", len(pw or ""))

m = EmailMessage()
m["From"], m["To"], m["Subject"] = user, user, "BloodConnect test"
m.set_content("Email is working.")
with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as s:
    s.starttls()
    s.login(user, pw)
    s.send_message(m)
print("SENT")