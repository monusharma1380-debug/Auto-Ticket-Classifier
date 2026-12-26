import pandas as pd
from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import RequestEntityTooLarge

from utils.classify import classify

MAX_UPLOAD_BYTES = 4 * 1024 * 1024
MAX_ROWS = 2000
TEXT_COLUMNS = {"query", "text", "ticket", "description", "message", "body"}
ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls", ".json"}

app = Flask(__name__)
# Multipart uploads add a small header around the file, so the request limit
# sits just above the 4 MB file limit. The file itself is checked separately.
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES + (256 * 1024)


def json_error(message, status):
    return jsonify({"error": message}), status


@app.errorhandler(RequestEntityTooLarge)
def file_too_large(_error):
    return json_error("File is larger than 4 MB.", 413)


@app.route("/")
def welcome():
    return render_template("welcome.html")


@app.route("/dashboard")
def home():
    return render_template("index.html")


def extension_of(filename):
    if "." not in filename:
        return ""
    return "." + filename.rsplit(".", 1)[1].lower()


def load_dataframe(uploaded_file, extension):
    if extension == ".csv":
        return pd.read_csv(uploaded_file, encoding="utf-8-sig", skip_blank_lines=False)
    if extension == ".xlsx":
        return pd.read_excel(uploaded_file, engine="openpyxl")
    if extension == ".xls":
        return pd.read_excel(uploaded_file)
    if extension == ".json":
        return pd.read_json(uploaded_file)
    raise ValueError(f"Unsupported file type: {extension}")


def find_column(df, names):
    for column in df.columns:
        if str(column).strip().lower() in names:
            return column
    return None


def is_blank(value):
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    try:
        if pd.isna(value):
            return True
    except (TypeError, ValueError):
        return False
    return False


def clean_id(value, fallback):
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped else fallback
    try:
        if pd.isna(value):
            return fallback
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        try:
            value = value.item()
        except (ValueError, AttributeError):
            pass
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def upload_size(uploaded_file):
    stream = uploaded_file.stream
    stream.seek(0, 2)
    size = stream.tell()
    stream.seek(0)
    return size


def fallback_row_id(index, seen):
    try:
        return int(index) + 1
    except (TypeError, ValueError):
        return seen + 1


@app.route("/analyze", methods=["POST"])
def analyze():
    uploaded_file = request.files.get("file")
    if uploaded_file is None or not uploaded_file.filename:
        return json_error("No file was uploaded.", 400)

    if upload_size(uploaded_file) > MAX_UPLOAD_BYTES:
        return json_error("File is larger than 4 MB.", 413)

    extension = extension_of(uploaded_file.filename)
    if extension not in ALLOWED_EXTENSIONS:
        return json_error(
            "Unsupported file type. Upload a CSV, Excel, or JSON file.",
            400,
        )

    try:
        df = load_dataframe(uploaded_file, extension)
    except Exception:
        return json_error(
            "The file could not be read. Check that it is a valid CSV, Excel, or JSON file.",
            400,
        )

    if not isinstance(df, pd.DataFrame):
        return json_error(
            "The file could not be read. Check that it is a valid CSV, Excel, or JSON file.",
            400,
        )

    if df.empty:
        return json_error("The file has no rows.", 400)

    if len(df) > MAX_ROWS:
        return json_error(
            f"The file has {len(df)} rows. The limit is {MAX_ROWS:,} rows.",
            400,
        )

    text_column = find_column(df, TEXT_COLUMNS)
    if text_column is None:
        return json_error(
            "No text column found. Use a column named query, text, ticket, description, message, or body.",
            400,
        )

    id_column = find_column(df, {"id"})
    tickets = []
    skipped = 0

    for index, row in df.iterrows():
        raw_text = row[text_column]
        if is_blank(raw_text):
            skipped += 1
            continue

        text = raw_text.strip() if isinstance(raw_text, str) else str(raw_text).strip()
        analysis = classify(text)
        fallback = fallback_row_id(index, len(tickets))
        ticket_id = clean_id(row[id_column], fallback) if id_column else fallback
        tickets.append(
            {
                "id": ticket_id,
                "text": text,
                "category": str(analysis["category"]),
                "priority": str(analysis["priority"]),
                "route_to": str(analysis["route_to"]),
            }
        )

    if not tickets:
        return json_error(
            f"The file has no ticket text. {skipped} empty row(s) were skipped.",
            400,
        )

    result_df = pd.DataFrame(tickets)
    priorities = result_df["priority"].str.lower()
    final_output = {
        "total_tickets": len(result_df),
        "skipped": skipped,
        "high_priority_count": int((priorities == "high").sum()),
        "category_summary": {
            str(name): int(count)
            for name, count in result_df["category"].value_counts().items()
        },
        "priority_summary": {
            str(name): int(count)
            for name, count in result_df["priority"].value_counts().items()
        },
        "tickets": result_df.to_dict(orient="records"),
    }
    return jsonify(final_output)


if __name__ == "__main__":
    app.run(debug=True)
