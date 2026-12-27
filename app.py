import os, re, csv, io, sqlite3, smtplib, secrets, threading
from datetime import date
from functools import wraps
from email.message import EmailMessage
from flask import Flask, g, render_template, request, redirect, url_for, session, flash, abort, Response
from flask_wtf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv

load_dotenv()
app = Flask(__name__)
app.config.update(SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32), SESSION_COOKIE_SAMESITE="Lax")
CSRFProtect(app)
DB = os.path.join(app.root_path, "bloodconnect.db")
GROUPS = ["A+","A-","B+","B-","AB+","AB-","O+","O-"]
CAN_RECEIVE = {"O-":["O-"],"O+":["O+","O-"],"A-":["A-","O-"],"A+":["A+","A-","O+","O-"],
 "B-":["B-","O-"],"B+":["B+","B-","O+","O-"],"AB-":["AB-","A-","B-","O-"],"AB+":GROUPS}
STATUSES = ["Pending","In progress","Completed","Cancelled"]
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE, mobile TEXT NOT NULL UNIQUE,
 password TEXT NOT NULL, city TEXT NOT NULL, address TEXT NOT NULL, dob TEXT NOT NULL, gender TEXT);
CREATE TABLE IF NOT EXISTS donors(user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
 blood_group TEXT NOT NULL CHECK(blood_group IN('A+','A-','B+','B-','AB+','AB-','O+','O-')),
 available INTEGER DEFAULT 1, consent INTEGER DEFAULT 0, verified INTEGER DEFAULT 0, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS admin(id INTEGER PRIMARY KEY CHECK(id=1), email TEXT NOT NULL, password TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS hospitals(id INTEGER PRIMARY KEY, name TEXT NOT NULL, city TEXT NOT NULL, address TEXT, phone TEXT, UNIQUE(name,city));
CREATE TABLE IF NOT EXISTS blood_requests(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 patient TEXT, blood_group TEXT, units INTEGER CHECK(units BETWEEN 1 AND 20), hospital TEXT, city TEXT, location TEXT,
 contact TEXT, phone TEXT, needed TEXT, description TEXT, status TEXT DEFAULT 'Pending');
CREATE TABLE IF NOT EXISTS donor_responses(id INTEGER PRIMARY KEY, request_id INTEGER REFERENCES blood_requests(id) ON DELETE CASCADE,
 donor_id INTEGER REFERENCES donors(user_id) ON DELETE CASCADE, status TEXT DEFAULT 'Waiting', UNIQUE(request_id,donor_id));
CREATE TABLE IF NOT EXISTS donations(id INTEGER PRIMARY KEY, donor_id INTEGER REFERENCES donors(user_id) ON DELETE CASCADE,
 request_id INTEGER REFERENCES blood_requests(id) ON DELETE SET NULL, donated_on TEXT, UNIQUE(donor_id,request_id));
CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id) ON DELETE CASCADE, message TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS announcements(id INTEGER PRIMARY KEY, message TEXT, created TEXT DEFAULT CURRENT_DATE);
"""

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB); g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db

@app.teardown_appcontext
def close(_):
    if "db" in g: g.db.close()

with sqlite3.connect(DB) as c: c.executescript(SCHEMA)

def q(sql, *a): return db().execute(sql, a).fetchall()
def one(sql, *a): return db().execute(sql, a).fetchone()
def run(sql, *a):
    cur = db().execute(sql, a); db().commit(); return cur

def send_mail(to, subject, body):
    user, pw = os.getenv("MAIL_USER"), os.getenv("MAIL_PASS")
    if not user or not pw:
        app.logger.warning("Email not configured; not sent to %s", to); return
    def work():
        try:
            m = EmailMessage(); m["From"], m["To"], m["Subject"] = user, to, subject; m.set_content(body)
            with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as s:
                s.starttls(); s.login(user, pw); s.send_message(m)
        except Exception as e: app.logger.error("Mail to %s failed: %s", to, e)
    threading.Thread(target=work).start()

def notify(uid, subject, msg):
    run("INSERT INTO notifications(user_id,message) VALUES(?,?)", uid, msg)
    send_mail(one("SELECT email FROM users WHERE id=?", uid)["email"], "BloodConnect: "+subject, msg)

def guard(key, endpoint):
    def deco(f):
        @wraps(f)
        def inner(*a, **k):
            if key not in session: return redirect(url_for(endpoint))
            return f(*a, **k)
        return inner
    return deco
login_required = guard("uid", "login")
admin_required = guard("admin", "admin_login")

@app.context_processor
def common(): return dict(GROUPS=GROUPS, STATUSES=STATUSES, today=date.today().isoformat())

def age(dob):
    d, t = date.fromisoformat(dob), date.today()
    return t.year-d.year-((t.month,t.day)<(d.month,d.day))

@app.route("/")
def home():
    stats = q("SELECT blood_group, COUNT(*) n FROM donors WHERE verified=1 AND active=1 GROUP BY blood_group")
    return render_template("home.html", stats={r[0]:r[1] for r in stats}, news=q("SELECT * FROM announcements ORDER BY id DESC LIMIT 5"))

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        f = {k:v.strip() for k,v in request.form.items()}
        email = f.get("email","").lower()
        try:
            if not all(f.get(k) for k in ("name","city","address","dob","blood_group")): raise ValueError("Fill in all required fields.")
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email): raise ValueError("Enter a valid email.")
            if not re.fullmatch(r"[6-9]\d{9}", f.get("mobile","")): raise ValueError("Enter a 10-digit Indian mobile number.")
            pw = request.form.get("password","")
            if len(pw)<8 or not re.search(r"[A-Za-z]",pw) or not re.search(r"\d",pw): raise ValueError("Password needs 8+ characters with letters and numbers.")
            if not 18 <= age(f["dob"]) <= 65: raise ValueError("Donors must be 18 to 65 years old.")
            with db():
                uid = db().execute("INSERT INTO users(name,email,mobile,password,city,address,dob,gender) VALUES(?,?,?,?,?,?,?,?)",
                  (f["name"],email,f["mobile"],generate_password_hash(pw),f["city"],f["address"],f["dob"],f.get("gender"))).lastrowid
                db().execute("INSERT INTO donors(user_id,blood_group,consent) VALUES(?,?,?)",(uid,f["blood_group"],int("consent" in f)))
            notify(uid,"Registration successful",f"Hello {f['name']}, your BloodConnect registration is successful. An admin will verify your donor account.")
            flash("Registered. A confirmation email is on its way. Please log in.","success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError: flash("That email or mobile is already registered, or the data is invalid.","danger")
        except ValueError as e: flash(str(e),"danger")
    return render_template("form.html", page="register")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        u = one("SELECT * FROM users WHERE email=?", request.form["email"].strip().lower())
        if u and check_password_hash(u["password"], request.form["password"]):
            session.clear(); session["uid"]=u["id"]; return redirect(url_for("dashboard"))
        flash("Wrong email or password.","danger")
    return render_template("form.html", page="login")

@app.route("/admin/login", methods=["GET","POST"])
def admin_login():
    if request.method == "POST":
        a = one("SELECT * FROM admin WHERE id=1")
        if a and a["email"]==request.form["email"].strip().lower() and check_password_hash(a["password"],request.form["password"]):
            session.clear(); session["admin"]=1; return redirect(url_for("admin"))
        flash("Wrong admin email or password.","danger")
    return render_template("form.html", page="admin")

@app.post("/logout")
def logout():
    session.clear(); return redirect(url_for("home"))

@app.route("/dashboard")
@login_required
def dashboard():
    uid = session["uid"]
    me = one("SELECT * FROM users JOIN donors ON user_id=id WHERE id=?", uid)
    if not me: session.clear(); return redirect(url_for("login"))
    return render_template("dashboard.html", me=me,
      incoming=q("SELECT r.*, d.id rid, d.status answer FROM donor_responses d JOIN blood_requests r ON r.id=d.request_id WHERE d.donor_id=? ORDER BY d.id DESC",uid),
      mine=q("SELECT * FROM blood_requests WHERE user_id=? ORDER BY id DESC",uid),
      helpers=q("""SELECT d.request_id, u.name, CASE WHEN n.consent=1 THEN u.mobile ELSE 'not shared' END mobile FROM donor_responses d
        JOIN donors n ON n.user_id=d.donor_id JOIN users u ON u.id=n.user_id JOIN blood_requests r ON r.id=d.request_id
        WHERE r.user_id=? AND d.status='Accepted'""",uid),
      history=q("SELECT * FROM donations WHERE donor_id=? ORDER BY donated_on DESC",uid),
      notes=q("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 10",uid))

@app.post("/settings")
@login_required
def settings():
    run("UPDATE donors SET available=?, consent=? WHERE user_id=?", int("available" in request.form), int("consent" in request.form), session["uid"])
    flash("Settings saved.","success"); return redirect(url_for("dashboard"))

@app.post("/respond/<int:rid>/<answer>")
@login_required
def respond(rid, answer):
    if answer not in ("Accepted","Rejected"): abort(400)
    r = one("""SELECT r.* FROM donor_responses d JOIN blood_requests r ON r.id=d.request_id JOIN donors n ON n.user_id=d.donor_id
      WHERE d.id=? AND d.donor_id=? AND d.status='Waiting' AND n.active=1 AND r.status IN('Pending','In progress')""", rid, session["uid"])
    if not r: abort(404)
    run("UPDATE donor_responses SET status=? WHERE id=?", answer, rid)
    if answer=="Accepted": run("UPDATE blood_requests SET status='In progress' WHERE id=?", r["id"])
    notify(r["user_id"], f"Donor {answer.lower()}", f"A donor {answer.lower()} your blood request #{r['id']}. Check your dashboard.")
    return redirect(url_for("dashboard"))

@app.route("/donors")
@login_required
def donors():
    sql = "SELECT name,city,blood_group,available FROM users JOIN donors ON user_id=id WHERE verified=1 AND active=1"
    a = []
    if request.args.get("group"): sql += " AND blood_group=?"; a.append(request.args["group"])
    if request.args.get("city"): sql += " AND city LIKE ?"; a.append(f"%{request.args['city'].strip()}%")
    if request.args.get("area"): sql += " AND address LIKE ?"; a.append(f"%{request.args['area'].strip()}%")
    if request.args.get("available"): sql += " AND available=1"
    return render_template("donors.html", rows=q(sql,*a))

@app.route("/request", methods=["GET","POST"])
@login_required
def new_request():
    if request.method == "POST":
        keys = ["patient","blood_group","units","hospital","city","location","contact","phone","needed","description"]
        f = {k:request.form.get(k,"").strip() for k in keys}
        if (not all(f.values()) or f["blood_group"] not in GROUPS or not f["units"].isdigit() or not 1<=int(f["units"])<=20
            or not re.fullmatch(r"[6-9]\d{9}",f["phone"]) or f["needed"]<date.today().isoformat()):
            flash("Check all fields: units 1-20, 10-digit phone, date today or later.","danger")
        else:
            rid = run(f"INSERT INTO blood_requests(user_id,{','.join(keys)}) VALUES(?,{','.join('?'*len(keys))})", session["uid"], *f.values()).lastrowid
            groups = CAN_RECEIVE[f["blood_group"]]
            found = q(f"""SELECT u.id,u.dob FROM users u JOIN donors d ON d.user_id=u.id WHERE d.verified=1 AND d.active=1 AND d.available=1
              AND lower(u.city)=lower(?) AND u.id!=? AND d.blood_group IN({','.join('?'*len(groups))})
              AND NOT EXISTS(SELECT 1 FROM donations x WHERE x.donor_id=u.id AND x.donated_on>date('now','-90 days'))""",
              f["city"], session["uid"], *groups)
            found = [x for x in found if 18<=age(x["dob"])<=65]
            for x in found:
                run("INSERT INTO donor_responses(request_id,donor_id) VALUES(?,?)", rid, x["id"])
                notify(x["id"], "Emergency blood request", f"{f['blood_group']} blood needed at {f['hospital']}, {f['city']} by {f['needed']}. "
                  f"Log in to accept or decline request #{rid}. Contact: {f['contact']} {f['phone']}")
            flash(f"Request #{rid} saved. {len(found)} matching donor(s) notified.", "success" if found else "warning")
            return redirect(url_for("dashboard"))
    return render_template("form.html", page="request", hospitals=q("SELECT * FROM hospitals ORDER BY name"))

@app.route("/admin")
@admin_required
def admin():
    count = lambda s: one(s)[0]
    stats = {"Users":count("SELECT COUNT(*) FROM users"), "Verified donors":count("SELECT COUNT(*) FROM donors WHERE verified=1"),
      "Requests":count("SELECT COUNT(*) FROM blood_requests"), "Pending":count("SELECT COUNT(*) FROM blood_requests WHERE status='Pending'"),
      "Completed":count("SELECT COUNT(*) FROM blood_requests WHERE status='Completed'")}
    return render_template("admin.html", stats=stats,
      groups=q("SELECT blood_group,COUNT(*) n FROM donors GROUP BY blood_group"),
      users=q("SELECT * FROM users JOIN donors ON user_id=id"),
      reqs=q("SELECT * FROM blood_requests ORDER BY id DESC"),
      accepted=q("""SELECT d.id,d.request_id,u.name FROM donor_responses d JOIN users u ON u.id=d.donor_id WHERE d.status='Accepted'
        AND NOT EXISTS(SELECT 1 FROM donations x WHERE x.donor_id=d.donor_id AND x.request_id=d.request_id)"""),
      hospitals=q("SELECT * FROM hospitals"), news=q("SELECT * FROM announcements ORDER BY id DESC"))

@app.post("/admin/action/<name>/<int:i>")
@admin_required
def action(name, i):
    f = request.form
    if name in ("verify","toggle","delete"):
        if not one("SELECT 1 FROM users WHERE id=?", i): abort(404)
        if name=="verify":
            run("UPDATE donors SET verified=1 WHERE user_id=?", i); notify(i,"Account verified","Your donor account has been verified.")
        elif name=="toggle": run("UPDATE donors SET active=1-active WHERE user_id=?", i)
        else: run("DELETE FROM users WHERE id=?", i)
    elif name=="status" and f["status"] in STATUSES:
        r = one("SELECT * FROM blood_requests WHERE id=?", i) or abort(404)
        run("UPDATE blood_requests SET status=? WHERE id=?", f["status"], i)
        notify(r["user_id"],"Request status updated",f"Request #{i} is now {f['status']}.")
    elif name=="donated":
        r = one("SELECT * FROM donor_responses WHERE id=? AND status='Accepted'", i) or abort(404)
        run("INSERT OR IGNORE INTO donations(donor_id,request_id,donated_on) VALUES(?,?,date('now'))", r["donor_id"], r["request_id"])
    elif name=="hospital" and f["name"].strip() and f["city"].strip():
        run("INSERT OR IGNORE INTO hospitals(name,city,address,phone) VALUES(?,?,?,?)", f["name"].strip(), f["city"].strip(), f["address"], f["phone"])
    elif name=="delhospital": run("DELETE FROM hospitals WHERE id=?", i)
    elif name=="announce" and f["message"].strip(): run("INSERT INTO announcements(message) VALUES(?)", f["message"].strip())
    elif name=="delnews": run("DELETE FROM announcements WHERE id=?", i)
    return redirect(url_for("admin"))

@app.route("/admin/report.csv")
@admin_required
def report():
    out = io.StringIO(); w = csv.writer(out)
    w.writerow(["id","blood_group","units","hospital","city","needed","status"])
    for r in q("SELECT id,blood_group,units,hospital,city,needed,status FROM blood_requests"):
        w.writerow(["'"+v if str(v)[:1] in "=+-@" and i>2 else v for i,v in enumerate(r)])
    return Response(out.getvalue(), mimetype="text/csv", headers={"Content-Disposition":"attachment; filename=report.csv"})

@app.cli.command("create-admin")
def create_admin():
    import click
    if one("SELECT 1 FROM admin"): print("An admin already exists. Only one is allowed."); return
    email = click.prompt("Admin email").strip().lower()
    pw = click.prompt("Password (8+ characters)", hide_input=True, confirmation_prompt=True)
    if len(pw)<8: print("Password too short."); return
    run("INSERT INTO admin VALUES(1,?,?)", email, generate_password_hash(pw)); print("Admin created.")

if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG")=="1")
