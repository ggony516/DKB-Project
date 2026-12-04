"""화면(HTML) 라우터: 회원가입·로그인, 게시글 CRUD, 댓글, 공감, 번역"""

import math
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import GRADES, LANGUAGES, PAGE_SIZE, STAY_PERIODS, TRANSLATE_LANGS
from app.database import get_db
from app.models import Comment, Post, PostLike, User
from app.security import (
    check_csrf, clear_fails, get_csrf_token, get_current_user, hash_password, is_locked,
    is_strong_password, record_fail, verify_password,
)
from app import services
from app.translate import get_translation

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))
templates.env.globals.update(LANGUAGES=LANGUAGES, TRANSLATE_LANGS=TRANSLATE_LANGS, STAY_PERIODS=STAY_PERIODS)


def render(request: Request, name: str, user: User | None, status_code: int = 200, **ctx):
    flash = request.session.pop("flash", None)
    return templates.TemplateResponse(
        request, name,
        {"user": user, "csrf_token": get_csrf_token(request), "flash": flash, **ctx},
        status_code=status_code,
    )


def redirect(url: str, flash: str | None = None, request: Request | None = None) -> RedirectResponse:
    if flash and request is not None:
        request.session["flash"] = flash
    return RedirectResponse(url, status_code=303)


def login_redirect(request: Request) -> RedirectResponse:
    return redirect(f"/login?next={request.url.path}", "로그인이 필요합니다.", request)


def get_post_or_404(db: Session, post_id: int) -> Post:
    post = db.get(Post, post_id)
    if not post:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    return post


# ================= 메인 / 목록 =================
@router.get("/")
def index(request: Request, tab: str = "all", q: str = "", page: int = 1,
          db: Session = Depends(get_db), user: User | None = Depends(get_current_user)):
    if tab not in ("all", "question", "tip", "hot"):
        tab = "all"
    page = max(page, 1)
    posts, total = services.list_posts(db, tab, q.strip(), page)
    pages = max(math.ceil(total / PAGE_SIZE), 1)
    hot_posts = db.scalars(
        select(Post).where(Post.like_count > 0).order_by(Post.like_count.desc(), Post.id.desc()).limit(5)
    ).all()
    return render(request, "index.html", user, posts=posts, tab=tab, q=q, page=page, pages=pages,
                  hot_posts=hot_posts, author_name=services.post_author_name)


# ================= 회원가입 / 로그인 =================
@router.get("/signup")
def signup_form(request: Request, user: User | None = Depends(get_current_user)):
    if user:
        return redirect("/")
    return render(request, "signup.html", user, grades=GRADES, form={}, error=None)


@router.post("/signup")
def signup(
    request: Request,
    csrf_token: str = Form(""),
    student_type: str = Form(""),
    username: str = Form(""),
    password: str = Form(""),
    password2: str = Form(""),
    nickname: str = Form(""),
    grade: str = Form(""),
    languages: list[str] = Form(default=[]),
    nationality: str = Form(""),
    stay_period: str = Form(""),
    db: Session = Depends(get_db),
):
    check_csrf(request, csrf_token)
    username, nickname, nationality = username.strip(), nickname.strip(), nationality.strip()
    form = {"student_type": student_type, "username": username, "nickname": nickname, "grade": grade,
            "languages": languages, "nationality": nationality, "stay_period": stay_period}

    error = None
    if student_type not in ("korean", "foreign"):
        error = "한국인 학생 / 외국인 학생 중 하나를 선택하세요."
    elif not (4 <= len(username) <= 20) or not username.isalnum():
        error = "아이디는 영문·숫자 4~20자로 입력하세요."
    elif not is_strong_password(password):
        error = "비밀번호는 8자 이상, 영문과 숫자를 모두 포함해야 합니다."
    elif password != password2:
        error = "비밀번호 확인이 일치하지 않습니다."
    elif not (2 <= len(nickname) <= 20):
        error = "닉네임은 2~20자로 입력하세요."
    elif grade not in GRADES:
        error = "학년을 선택하세요."
    elif not (1 <= len(languages) <= 2) or any(lang not in LANGUAGES for lang in languages):
        error = "선호 언어는 1개 이상, 최대 2개까지 선택하세요."
    elif student_type == "foreign" and (not nationality or stay_period not in STAY_PERIODS):
        error = "외국인 학생은 국적과 체류 기간을 입력해야 합니다."
    elif db.scalar(select(User).where(User.username == username)):
        error = "이미 사용 중인 아이디입니다."
    elif db.scalar(select(User).where(User.nickname == nickname)):
        error = "이미 사용 중인 닉네임입니다."

    if error:
        return render(request, "signup.html", None, status_code=422, grades=GRADES, form=form, error=error)

    is_foreign = student_type == "foreign"
    user = User(
        username=username, password_hash=hash_password(password), nickname=nickname, grade=grade,
        student_type=student_type, languages=",".join(languages),
        nationality=nationality if is_foreign else None,
        stay_period=stay_period if is_foreign else None,
    )
    db.add(user)
    db.commit()
    request.session.clear()
    request.session["user_id"] = user.id
    return redirect("/", f"{nickname}님, 가입을 환영합니다!", request)


@router.get("/login")
def login_form(request: Request, next: str = "/", user: User | None = Depends(get_current_user)):
    if user:
        return redirect("/")
    return render(request, "login.html", user, next=next, error=None, username="")


@router.post("/login")
def login(request: Request, csrf_token: str = Form(""), username: str = Form(""), password: str = Form(""),
          next: str = Form("/"), db: Session = Depends(get_db)):
    check_csrf(request, csrf_token)
    username = username.strip()
    if not next.startswith("/") or next.startswith("//"):  # 외부 사이트로 보내는 오픈 리다이렉트 방지
        next = "/"
    if is_locked(username):
        return render(request, "login.html", None, status_code=429, next=next, username=username,
                      error="로그인 실패가 5회 누적되어 10분간 잠겼습니다.")
    user = db.scalar(select(User).where(User.username == username))
    if not user or not verify_password(password, user.password_hash):
        record_fail(username)
        return render(request, "login.html", None, status_code=401, next=next, username=username,
                      error="아이디 또는 비밀번호가 올바르지 않습니다.")
    clear_fails(username)
    request.session.clear()  # 세션 고정 공격 방지
    request.session["user_id"] = user.id
    return redirect(next)


@router.post("/logout")
def logout(request: Request, csrf_token: str = Form("")):
    check_csrf(request, csrf_token)
    request.session.clear()
    return redirect("/")


# ================= 게시글 CRUD =================
@router.get("/posts/new")
def new_post_form(request: Request, user: User | None = Depends(get_current_user)):
    if not user:
        return login_redirect(request)
    return render(request, "post_form.html", user, post=None, error=None)


@router.post("/posts")
def create_post(request: Request, csrf_token: str = Form(""), title: str = Form(""), content: str = Form(""),
                is_question: bool = Form(False), is_tip: bool = Form(False), is_anonymous: bool = Form(False),
                db: Session = Depends(get_db), user: User | None = Depends(get_current_user)):
    if not user:
        return login_redirect(request)
    check_csrf(request, csrf_token)
    title, content = title.strip(), content.strip()
    if not title or not content or len(title) > 100 or len(content) > 5000:
        draft = Post(title=title, content=content, is_question=is_question, is_tip=is_tip, is_anonymous=is_anonymous)
        return render(request, "post_form.html", user, status_code=422, post=draft, new=True,
                      error="제목(100자 이내)과 본문(5000자 이내)을 입력하세요.")
    post = services.create_post(db, user, title, content, is_question, is_tip, is_anonymous)
    return redirect(f"/posts/{post.id}")


@router.get("/posts/{post_id}")
def post_detail(request: Request, post_id: int, lang: str = "", db: Session = Depends(get_db),
                user: User | None = Depends(get_current_user)):
    post = get_post_or_404(db, post_id)

    translated_post, translated_comments, translate_failed = None, {}, False
    if lang in TRANSLATE_LANGS:
        translated_post = get_translation(db, "post", post.id, f"{post.title}\n---\n{post.content}", lang)
        if translated_post is None:
            translate_failed = True
        else:
            for c in post.comments[:30]:
                t = get_translation(db, "comment", c.id, c.content, lang)
                if t:
                    translated_comments[c.id] = t
    t_title, t_content = None, None
    if translated_post:
        parts = translated_post.split("\n---\n", 1)
        t_title, t_content = (parts[0], parts[1]) if len(parts) == 2 else (None, translated_post)

    liked = bool(user and db.get(PostLike, (user.id, post.id)))
    top_comments = [c for c in post.comments if c.parent_id is None]
    replies: dict[int, list[Comment]] = {}
    for c in post.comments:
        if c.parent_id:
            replies.setdefault(c.parent_id, []).append(c)

    return render(
        request, "post_detail.html", user, post=post, liked=liked, top_comments=top_comments, replies=replies,
        lang=lang, default_lang=(user.main_language if user else "en"),
        t_title=t_title, t_content=t_content, translated_comments=translated_comments,
        translate_failed=translate_failed,
        post_author=services.post_author_name(post),
        badge=services.author_badge,
        comment_author=lambda c: services.comment_author_name(c, post),
    )


@router.get("/posts/{post_id}/edit")
def edit_post_form(request: Request, post_id: int, db: Session = Depends(get_db),
                   user: User | None = Depends(get_current_user)):
    if not user:
        return login_redirect(request)
    post = get_post_or_404(db, post_id)
    if post.author_id != user.id:
        raise HTTPException(status_code=403, detail="본인 글만 수정할 수 있습니다.")
    return render(request, "post_form.html", user, post=post, error=None)


@router.post("/posts/{post_id}/edit")
def edit_post(request: Request, post_id: int, csrf_token: str = Form(""), title: str = Form(""),
              content: str = Form(""), is_question: bool = Form(False), is_tip: bool = Form(False),
              is_anonymous: bool = Form(False), db: Session = Depends(get_db),
              user: User | None = Depends(get_current_user)):
    if not user:
        return login_redirect(request)
    check_csrf(request, csrf_token)
    post = get_post_or_404(db, post_id)
    if post.author_id != user.id:
        raise HTTPException(status_code=403, detail="본인 글만 수정할 수 있습니다.")
    title, content = title.strip(), content.strip()
    if not title or not content or len(title) > 100 or len(content) > 5000:
        return render(request, "post_form.html", user, status_code=422, post=post,
                      error="제목(100자 이내)과 본문(5000자 이내)을 입력하세요.")
    services.update_post(db, post, title, content, is_question, is_tip, is_anonymous)
    return redirect(f"/posts/{post.id}", "수정되었습니다.", request)


@router.post("/posts/{post_id}/delete")
def delete_post(request: Request, post_id: int, csrf_token: str = Form(""), db: Session = Depends(get_db),
                user: User | None = Depends(get_current_user)):
    if not user:
        return login_redirect(request)
    check_csrf(request, csrf_token)
    post = get_post_or_404(db, post_id)
    if post.author_id != user.id:
        raise HTTPException(status_code=403, detail="본인 글만 삭제할 수 있습니다.")
    services.delete_post(db, post)
    return redirect("/", "삭제되었습니다.", request)


@router.post("/posts/{post_id}/like")
def like_post(request: Request, post_id: int, csrf_token: str = Form(""), db: Session = Depends(get_db),
              user: User | None = Depends(get_current_user)):
    if not user:
        return login_redirect(request)
    check_csrf(request, csrf_token)
    post = get_post_or_404(db, post_id)
    is_fetch = request.headers.get("x-requested-with") == "fetch"
    message = None
    if post.author_id == user.id:
        message = "본인 글에는 공감할 수 없어요."
    elif not services.like_post(db, user, post):
        message = "이미 공감한 글이에요."
    if is_fetch:  # 화면 새로고침 없이 하트 애니메이션을 보여주기 위한 응답
        return JSONResponse({"ok": message is None, "count": post.like_count, "message": message})
    return redirect(f"/posts/{post_id}", message, request)


# ================= 댓글 =================
@router.post("/posts/{post_id}/comments")
def create_comment(request: Request, post_id: int, csrf_token: str = Form(""), content: str = Form(""),
                   is_anonymous: bool = Form(False), parent_id: int | None = Form(None),
                   db: Session = Depends(get_db), user: User | None = Depends(get_current_user)):
    if not user:
        return login_redirect(request)
    check_csrf(request, csrf_token)
    post = get_post_or_404(db, post_id)
    content = content.strip()
    if not content or len(content) > 1000:
        return redirect(f"/posts/{post_id}", "댓글은 1~1000자로 입력하세요.", request)
    services.create_comment(db, user, post, content, is_anonymous, parent_id)
    return redirect(f"/posts/{post_id}#comments")


@router.post("/comments/{comment_id}/delete")
def delete_comment(request: Request, comment_id: int, csrf_token: str = Form(""), db: Session = Depends(get_db),
                   user: User | None = Depends(get_current_user)):
    if not user:
        return login_redirect(request)
    check_csrf(request, csrf_token)
    comment = db.get(Comment, comment_id)
    if not comment:
        raise HTTPException(status_code=404, detail="댓글을 찾을 수 없습니다.")
    if comment.author_id != user.id:
        raise HTTPException(status_code=403, detail="본인 댓글만 삭제할 수 있습니다.")
    post_id = comment.post_id
    services.delete_comment(db, comment)
    return redirect(f"/posts/{post_id}#comments", "댓글이 삭제되었습니다.", request)


# ================= 내 정보 =================
@router.get("/me")
def my_page(request: Request, db: Session = Depends(get_db), user: User | None = Depends(get_current_user)):
    if not user:
        return login_redirect(request)
    my_posts = db.scalars(select(Post).where(Post.author_id == user.id).order_by(Post.id.desc())).all()
    commented_ids = db.scalars(select(Comment.post_id).where(Comment.author_id == user.id).distinct()).all()
    commented = db.scalars(select(Post).where(Post.id.in_(commented_ids)).order_by(Post.id.desc())).all() \
        if commented_ids else []
    return render(request, "me.html", user, my_posts=my_posts, commented=commented)
