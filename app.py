import csv, io, os
from datetime import datetime, timezone

import matplotlib
os.environ.setdefault("MPLCONFIGDIR", "/tmp")
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns
from flask import Flask, Response, abort, flash, redirect, render_template, request, url_for
from flask_login import LoginManager, UserMixin, current_user, login_required, login_user, logout_user
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import CSRFProtect
from werkzeug.security import check_password_hash, generate_password_hash

from utils.classify import classify

PROD = bool(os.getenv("VERCEL"))
url = os.getenv("DATABASE_URL", "sqlite:///local.db")
url = url.replace("postgres://", "postgresql://", 1).replace("postgresql://", "postgresql+psycopg://", 1)
if PROD and (not os.getenv("SECRET_KEY") or url.startswith("sqlite")):
    raise RuntimeError("Set SECRET_KEY and DATABASE_URL")

app = Flask(__name__, static_folder="public/static", static_url_path="/static")
app.config.update(SECRET_KEY=os.getenv("SECRET_KEY", "local-dev-only"), SQLALCHEMY_DATABASE_URI=url,
                  SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True}, MAX_CONTENT_LENGTH=4 * 1024 * 1024,
                  SESSION_COOKIE_SECURE=PROD, SESSION_COOKIE_SAMESITE="Lax")
db = SQLAlchemy(app)
CSRFProtect(app)
login = LoginManager(app)
login.login_view = "signin"
MAX_ROWS = 2000
APP_NAME = "Auto-Ticket-Classifier"  # change the name here
app.jinja_env.globals["app_name"] = APP_NAME
TEXT_COLUMNS = ["query", "text", "ticket", "description", "message", "body"]


class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(200), unique=True, nullable=False)
    password_hash = db.Column(db.String(300), nullable=False)


class Analysis(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), index=True, nullable=False)
    filename = db.Column(db.String(200))
    skipped = db.Column(db.Integer, default=0)
    created = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    tickets = db.relationship("Ticket", cascade="all, delete-orphan", order_by="Ticket.id")


class Ticket(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    analysis_id = db.Column(db.Integer, db.ForeignKey("analysis.id"), index=True, nullable=False)
    external_id = db.Column(db.Text)
    text = db.Column(db.Text)
    category = db.Column(db.String(100))
    priority = db.Column(db.String(20))
    route_to = db.Column(db.String(50))


with app.app_context():
    db.create_all()


@login.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


@app.route("/")
def welcome():
    return render_template("welcome.html")


@app.route("/signup", methods=["GET", "POST"], endpoint="signup")
@app.route("/signin", methods=["GET", "POST"], endpoint="signin")
def auth():
    new = request.endpoint == "signup"
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()[:200]
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()
        if new and ("@" not in email or len(password) < 8):
            flash("Enter a valid email and at least 8 characters for the password.")
        elif new and user:
            flash("That email already has an account.")
        elif new:
            user = User(email=email, password_hash=generate_password_hash(password))
            db.session.add(user)
            db.session.commit()
            login_user(user)
            return redirect(url_for("dashboard"))
        elif user and check_password_hash(user.password_hash, password):
            login_user(user)
            return redirect(url_for("dashboard"))
        else:
            flash("Wrong email or password.")
    return render_template("auth.html", new=new)


@app.post("/signout")
def signout():
    logout_user()
    return redirect(url_for("welcome"))


def read_tickets(upload):
    name = upload.filename.lower()
    readers = {".csv": pd.read_csv, ".xlsx": pd.read_excel, ".json": pd.read_json}
    reader = readers.get(os.path.splitext(name)[1])
    if reader is None:
        raise ValueError("Please upload a CSV, XLSX or JSON file.")
    try:
        df = reader(upload)
    except Exception:
        raise ValueError("Couldn't read this file. It may be empty or damaged.")
    column = next((c for c in df.columns if str(c).strip().lower() in TEXT_COLUMNS), None)
    if column is None:
        raise ValueError("No text column found. Name it one of: " + ", ".join(TEXT_COLUMNS))
    if len(df) > MAX_ROWS:
        raise ValueError(f"Too many rows. The limit is {MAX_ROWS}.")
    tickets, skipped = [], 0
    for number, row in enumerate(df.to_dict("records"), start=1):
        text = str(row[column]).replace("\x00", "")
        if pd.isna(row[column]) or not text.strip():
            skipped += 1
            continue
        ticket_id = row.get("id", number)
        tickets.append(Ticket(external_id=str(number if pd.isna(ticket_id) else ticket_id), text=text, **classify(text)))
    if not tickets:
        raise ValueError("The file has no ticket text to analyze.")
    return tickets, skipped


@app.route("/upload", methods=["GET", "POST"])
@login_required
def upload():
    if request.method == "POST":
        file = request.files.get("file")
        try:
            if not file or not file.filename:
                raise ValueError("Please choose a file.")
            tickets, skipped = read_tickets(file)
        except ValueError as e:
            flash(str(e))
        else:
            analysis = Analysis(user_id=current_user.id, filename=file.filename[:200], skipped=skipped, tickets=tickets)
            db.session.add(analysis)
            db.session.commit()
            return redirect(url_for("dashboard", analysis_id=analysis.id))
    return render_template("upload.html")


def mine(analysis_id):
    return Analysis.query.filter_by(id=analysis_id, user_id=current_user.id).first_or_404()


def svg(draw):
    with plt.style.context("dark_background"):
        fig, ax = plt.subplots(figsize=(6, 4))
        draw(ax)
        out = io.StringIO()
        fig.savefig(out, format="svg", bbox_inches="tight", transparent=True)
        plt.close(fig)
    return out.getvalue()[out.getvalue().index("<svg"):].encode()


@app.route("/chart/<int:analysis_id>/<kind>.svg")
@login_required
def chart(analysis_id, kind):
    df = pd.DataFrame([(t.category, t.priority, t.route_to) for t in mine(analysis_id).tickets],
                      columns=["category", "priority", "team"])

    def draw(ax):
        if kind == "priority":
            counts = df.priority.value_counts()
            colors = {"high": "#fb9a96", "medium": "#fcd34d", "low": "#34d399"}
            ax.pie(counts, labels=counts.index, autopct="%1.0f%%", pctdistance=0.8,
                   colors=[colors.get(p, "#6d64f0") for p in counts.index], wedgeprops={"width": 0.4})
        elif kind == "category":
            sns.countplot(df, y="category", order=df.category.value_counts().index, color="#6d64f0", ax=ax)
            ax.set(xlabel="tickets", ylabel="")
        elif kind == "heatmap":
            sns.heatmap(pd.crosstab(df.category, df.priority), annot=True, fmt="d", cmap=sns.dark_palette("#6d64f0", as_cmap=True), ax=ax)
            ax.set(xlabel="", ylabel="")
        elif kind == "team":
            pd.crosstab(df.team, df.priority).plot.barh(stacked=True, ax=ax,
                color={"high": "#fb9a96", "medium": "#fcd34d", "low": "#34d399"})
            ax.set(xlabel="tickets", ylabel="")
        else:
            abort(404)

    return Response(svg(draw), mimetype="image/svg+xml")


@app.route("/dashboard")
@app.route("/dashboard/<int:analysis_id>")
@login_required
def dashboard(analysis_id=None):
    history = Analysis.query.filter_by(user_id=current_user.id).order_by(Analysis.id.desc()).all()
    if analysis_id is None:
        if not history:
            return redirect(url_for("upload"))
        analysis_id = history[0].id
    a = mine(analysis_id)
    df = pd.DataFrame([(t.category, t.priority, t.route_to) for t in a.tickets], columns=["c", "p", "r"])
    stats = {"Total tickets": len(df), "High priority": f"{(df.p == 'high').mean():.0%}",
             "Top category": df.c.mode()[0], "Busiest team": df.r.mode()[0]}
    return render_template("dashboard.html", a=a, stats=stats, history=history)


@app.route("/results")
@app.route("/results/<int:analysis_id>")
@login_required
def results(analysis_id=None):
    if analysis_id is None:
        latest = Analysis.query.filter_by(user_id=current_user.id).order_by(Analysis.id.desc()).first()
        if latest is None:
            return redirect(url_for("upload"))
        analysis_id = latest.id
    return render_template("results.html", a=mine(analysis_id))


@app.route("/history")
@login_required
def history():
    items = Analysis.query.filter_by(user_id=current_user.id).order_by(Analysis.id.desc()).all()
    return render_template("history.html", items=items)


@app.post("/delete/<int:analysis_id>")
@login_required
def delete(analysis_id):
    db.session.delete(mine(analysis_id))
    db.session.commit()
    return redirect(url_for("history"))


@app.route("/export/<int:analysis_id>")
@login_required
def export(analysis_id):
    def safe(v):  # stop spreadsheet formula injection
        return "'" + v if v.startswith(("=", "+", "-", "@", "\t", "\r")) else v

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["id", "text", "category", "priority", "route_to"])
    for t in mine(analysis_id).tickets:
        writer.writerow(map(safe, [t.external_id, t.text, t.category, t.priority, t.route_to]))
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=results.csv"})


@app.errorhandler(413)
def too_large(_):
    return "File is larger than 4 MB. Go back and choose a smaller one.", 413


if __name__ == "__main__":
    app.run(debug=not PROD)
