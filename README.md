# BloodConnect

## Run it (Python 3.10+)
1. Unzip and open a terminal inside the `bloodconnect` folder.
2. `python -m venv venv`
3. Activate: Windows `venv\Scripts\activate`; Mac/Linux `source venv/bin/activate`
4. `pip install -r requirements.txt`
5. Copy the settings file: Windows `copy .env.example .env`; Mac/Linux `cp .env.example .env`

## Gmail setup (for registration and request emails)
1. Google Account > Security > turn on 2-Step Verification.
2. Open https://myaccount.google.com/apppasswords and create an app password.
3. In `.env`, set MAIL_USER to your Gmail, MAIL_PASS to the 16 letters (no spaces), and SECRET_KEY to any long random text.

## Create the single admin, then start
6. `flask --app app create-admin` (works only once)
7. `python app.py`, then open http://127.0.0.1:5000

## Test the flow
1. Register two users with different emails and the same city, with compatible blood groups.
2. Log in as admin (/admin/login) and verify both.
3. Log in as user 1 and send an emergency request.
4. Log in as user 2 and accept it from the dashboard.
5. As admin, record the donation and mark the request Completed.

## Notes
- The database `bloodconnect.db` is created automatically.
- Matching: compatible blood group, same city, verified, active, available, age 18-65, no donation in 90 days. Hospitals must confirm compatibility and eligibility.
- Never share `.env`. This is for local use; add HTTPS, login rate limiting and email verification before going public.
