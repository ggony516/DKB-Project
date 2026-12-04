"""REST API (JSON): 게시글 CRUD. /docs 에서 직접 테스트할 수 있다.
쓰기 요청은 로그인 세션 쿠키가 필요하다 (같은 브라우저에서 웹으로 로그인한 뒤 /docs 사용)."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Post, User
from app.security import get_current_user, require_user
from app import services

router = APIRouter(prefix="/api/v1", tags=["posts"])


class PostIn(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    content: str = Field(min_length=1, max_length=5000)
    is_question: bool = False
    is_tip: bool = False
    is_anonymous: bool = False


class PostOut(BaseModel):
    id: int
    title: str
    content: str
    author: str  # 익명 글은 "익명" (작성자 정보 노출 안 함)
    is_question: bool
    is_tip: bool
    is_anonymous: bool
    like_count: int
    comment_count: int
    is_mine: bool
    created_at: datetime
    updated_at: datetime


class PostList(BaseModel):
    total: int
    page: int
    items: list[PostOut]


def to_out(post: Post, user: User | None) -> PostOut:
    return PostOut(
        id=post.id, title=post.title, content=post.content, author=services.post_author_name(post),
        is_question=post.is_question, is_tip=post.is_tip, is_anonymous=post.is_anonymous,
        like_count=post.like_count, comment_count=post.comment_count,
        is_mine=bool(user and user.id == post.author_id),
        created_at=post.created_at, updated_at=post.updated_at,
    )


def own_post(db: Session, post_id: int, user: User) -> Post:
    post = db.get(Post, post_id)
    if not post:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    if post.author_id != user.id:
        raise HTTPException(status_code=403, detail="본인 글만 수정·삭제할 수 있습니다.")
    return post


@router.get("/health", tags=["system"])
def health_check():
    return {"status": "ok"}


@router.get("/posts", response_model=PostList, summary="게시글 목록 (Read)")
def list_posts(tab: str = "all", q: str = "", page: int = 1, db: Session = Depends(get_db),
               user: User | None = Depends(get_current_user)):
    posts, total = services.list_posts(db, tab, q.strip(), max(page, 1))
    return PostList(total=total, page=page, items=[to_out(p, user) for p in posts])


@router.get("/posts/{post_id}", response_model=PostOut, summary="게시글 상세 (Read)")
def get_post(post_id: int, db: Session = Depends(get_db), user: User | None = Depends(get_current_user)):
    post = db.get(Post, post_id)
    if not post:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    return to_out(post, user)


@router.post("/posts", response_model=PostOut, status_code=201, summary="게시글 작성 (Create)")
def create_post(data: PostIn, db: Session = Depends(get_db), user: User = Depends(require_user)):
    post = services.create_post(db, user, data.title.strip(), data.content.strip(), data.is_question,
                                data.is_tip, data.is_anonymous)
    return to_out(post, user)


@router.put("/posts/{post_id}", response_model=PostOut, summary="게시글 수정 (Update)")
def update_post(post_id: int, data: PostIn, db: Session = Depends(get_db), user: User = Depends(require_user)):
    post = own_post(db, post_id, user)
    services.update_post(db, post, data.title.strip(), data.content.strip(), data.is_question, data.is_tip,
                         data.is_anonymous)
    return to_out(post, user)


@router.delete("/posts/{post_id}", status_code=204, summary="게시글 삭제 (Delete)")
def delete_post(post_id: int, db: Session = Depends(get_db), user: User = Depends(require_user)):
    services.delete_post(db, own_post(db, post_id, user))
    return Response(status_code=204)
