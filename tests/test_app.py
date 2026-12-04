import os
import re

os.environ["DATABASE_URL"] = "sqlite:///./test_dkb.db"
os.environ["GEMINI_API_KEY"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


def csrf(client: TestClient, url: str = "/") -> str:
    html = client.get(url).text
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def signup(client: TestClient, username="alice1", nickname="앨리스", student_type="korean", languages=("ko",),
           **extra):
    data = {"csrf_token": csrf(client, "/signup"), "student_type": student_type, "username": username,
            "password": "pass1234", "password2": "pass1234", "nickname": nickname, "grade": "4학년",
            "languages": list(languages), **extra}
    return client.post("/signup", data=data, follow_redirects=False)


def write_post(client: TestClient, title="질문 있어요", content="기숙사 신청 언제?", **flags):
    data = {"csrf_token": csrf(client), "title": title, "content": content, **flags}
    res = client.post("/posts", data=data, follow_redirects=False)
    return int(res.headers["location"].split("/")[-1])


def test_health():
    assert TestClient(app).get("/api/v1/health").json() == {"status": "ok"}


def test_signup_language_rules():
    c = TestClient(app)
    assert signup(c, languages=()).status_code == 422
    assert signup(c, languages=("ko", "en", "ja")).status_code == 422
    assert signup(c, languages=("ko", "en")).status_code == 303


def test_foreign_requires_nationality():
    c = TestClient(app)
    assert signup(c, student_type="foreign").status_code == 422
    res = signup(c, student_type="foreign", nationality="Germany", stay_period="under6", languages=("en",))
    assert res.status_code == 303


def test_guest_cannot_write():
    c = TestClient(app)
    res = c.post("/posts", data={"csrf_token": csrf(c, "/login"), "title": "a", "content": "b"}, follow_redirects=False)
    assert res.headers["location"].startswith("/login")
    assert c.post("/api/v1/posts", json={"title": "a", "content": "b"}).status_code == 401


def test_crud_flow():
    c = TestClient(app)
    signup(c)
    pid = write_post(c, is_question="true")
    assert "기숙사 신청 언제?" in c.get(f"/posts/{pid}").text
    c.post(f"/posts/{pid}/edit", data={"csrf_token": csrf(c), "title": "수정된 제목", "content": "수정 본문", "is_question": "true"})
    assert "수정된 제목" in c.get(f"/posts/{pid}").text
    assert "수정된 제목" in c.get("/?tab=question").text
    assert "수정된 제목" not in c.get("/?tab=tip").text
    c.post(f"/posts/{pid}/delete", data={"csrf_token": csrf(c)})
    assert c.get(f"/posts/{pid}").status_code == 404


def test_api_crud_flow():
    c = TestClient(app)
    signup(c)
    created = c.post("/api/v1/posts", json={"title": "API 글", "content": "본문", "is_tip": True})
    assert created.status_code == 201
    pid = created.json()["id"]
    assert c.put(f"/api/v1/posts/{pid}", json={"title": "API 수정", "content": "본문2"}).json()["title"] == "API 수정"
    assert c.get("/api/v1/posts").json()["total"] == 1
    assert c.delete(f"/api/v1/posts/{pid}").status_code == 204
    assert c.get(f"/api/v1/posts/{pid}").status_code == 404


def test_other_user_cannot_edit_or_delete():
    a, b = TestClient(app), TestClient(app)
    signup(a)
    pid = write_post(a)
    signup(b, username="bob1234", nickname="밥밥")
    assert b.post(f"/posts/{pid}/delete", data={"csrf_token": csrf(b)}).status_code == 403
    assert b.put(f"/api/v1/posts/{pid}", json={"title": "x", "content": "y"}).status_code == 403


def test_anonymous_post_hides_author():
    c = TestClient(app)
    signup(c)
    pid = write_post(c, is_anonymous="true")
    data = c.get(f"/api/v1/posts/{pid}").json()
    assert data["author"] == "익명"
    assert "앨리스" not in TestClient(app).get(f"/posts/{pid}").text


def test_like_once_and_not_own_post():
    a, b = TestClient(app), TestClient(app)
    signup(a)
    pid = write_post(a)
    a.post(f"/posts/{pid}/like", data={"csrf_token": csrf(a)})
    signup(b, username="bob1234", nickname="밥밥")
    b.post(f"/posts/{pid}/like", data={"csrf_token": csrf(b)})
    b.post(f"/posts/{pid}/like", data={"csrf_token": csrf(b)})
    assert c_like(pid) == 1


def c_like(pid):
    return TestClient(app).get(f"/api/v1/posts/{pid}").json()["like_count"]


def test_anonymous_comment_numbers():
    a, b = TestClient(app), TestClient(app)
    signup(a)
    pid = write_post(a)
    signup(b, username="bob1234", nickname="밥밥")
    for _ in range(2):
        b.post(f"/posts/{pid}/comments", data={"csrf_token": csrf(b), "content": "답변", "is_anonymous": "true"})
    a.post(f"/posts/{pid}/comments", data={"csrf_token": csrf(a), "content": "감사", "is_anonymous": "true"})
    html = TestClient(app).get(f"/posts/{pid}").text
    assert html.count("익명1") == 2
    assert "익명(글쓴이)" in html
    assert "익명2" not in html


def test_csrf_required():
    c = TestClient(app)
    signup(c)
    res = c.post("/posts", data={"csrf_token": "wrong", "title": "a", "content": "b"})
    assert res.status_code == 403


def test_xss_escaped():
    c = TestClient(app)
    signup(c)
    pid = write_post(c, content="<script>alert(1)</script>")
    html = c.get(f"/posts/{pid}").text
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_login_lock_after_5_failures():
    c = TestClient(app)
    signup(c, username="lockme1")
    c.post("/logout", data={"csrf_token": csrf(c)})
    for _ in range(5):
        c.post("/login", data={"csrf_token": csrf(c, "/login"), "username": "lockme1", "password": "wrong999"})
    res = c.post("/login", data={"csrf_token": csrf(c, "/login"), "username": "lockme1", "password": "pass1234"})
    assert res.status_code == 429


def test_translation_failure_shows_original():
    c = TestClient(app)
    signup(c)
    pid = write_post(c)
    html = c.get(f"/posts/{pid}?lang=en").text
    assert "번역을 일시적으로 사용할 수 없어" in html
    assert "기숙사 신청 언제?" in html
