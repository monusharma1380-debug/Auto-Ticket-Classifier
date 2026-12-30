import io, os
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
import pytest
from app import app, db

app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)


@pytest.fixture(autouse=True)
def fresh():
    with app.app_context():
        db.drop_all(); db.create_all()


def user(email):
    c = app.test_client()
    c.post("/signup", data={"email": email, "password": "password123"})
    return c


def upload(c, content):
    return c.post("/upload", data={"file": (io.BytesIO(content), "t.csv")})


def test_flow_and_privacy():
    a, b = user("a@x.com"), user("b@x.com")
    assert upload(a, b"text\n=refund please\n").status_code == 302
    for path in ["/dashboard/1", "/results/1", "/export/1"] + [f"/chart/1/{k}.svg" for k in ["priority", "category", "heatmap", "team"]]:
        assert a.get(path).status_code == 200, path
        assert b.get(path).status_code == 404, path
    assert a.get("/history").status_code == 200
    assert "'=refund" in a.get("/export/1").get_data(as_text=True)
    assert b.post("/delete/1").status_code == 404
    assert a.post("/delete/1").status_code == 302


def test_bad_file_and_signed_out():
    assert b"No text column" in upload(user("a@x.com"), b"subject\nhi\n").data
    assert app.test_client().get("/dashboard").status_code == 302


def test_csrf_blocks_forged_post():
    app.config["WTF_CSRF_ENABLED"] = True
    assert app.test_client().post("/signin", data={}).status_code == 400
    app.config["WTF_CSRF_ENABLED"] = False
