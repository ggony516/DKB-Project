from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.config import HOT_LIKE_THRESHOLD, PAGE_SIZE
from app.models import Comment, Post, PostLike, User
from app.translate import clear_translations


# ---------- 표시 이름 ----------
def post_author_name(post: Post) -> str:
    return "익명" if post.is_anonymous else post.author.nickname


def comment_author_name(comment: Comment, post: Post) -> str:
    if not comment.is_anonymous:
        return comment.author.nickname
    if comment.author_id == post.author_id:
        return "익명(글쓴이)"
    return f"익명{comment.anon_number}"


def author_badge(user: User, anonymous: bool) -> str | None:
    """작성자 구분 배지. 익명이면 표시하지 않는다."""
    if anonymous:
        return None
    if user.student_type == "foreign":
        return user.nationality or "유학생"
    return "한국인 학생"


# ---------- 게시글 ----------
def list_posts(db: Session, tab: str = "all", q: str = "", page: int = 1) -> tuple[list[Post], int]:
    stmt = select(Post)
    if tab == "question":
        stmt = stmt.where(Post.is_question.is_(True))
    elif tab == "tip":
        stmt = stmt.where(Post.is_tip.is_(True))
    elif tab == "hot":
        stmt = stmt.where(Post.like_count >= HOT_LIKE_THRESHOLD)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Post.title.like(like), Post.content.like(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    posts = db.scalars(
        stmt.order_by(Post.created_at.desc(), Post.id.desc()).offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)
    ).all()
    return list(posts), total


def create_post(db: Session, user: User, title: str, content: str, is_question: bool, is_tip: bool,
                is_anonymous: bool) -> Post:
    post = Post(author_id=user.id, title=title, content=content, is_question=is_question, is_tip=is_tip,
                is_anonymous=is_anonymous)
    db.add(post)
    db.commit()
    return post


def update_post(db: Session, post: Post, title: str, content: str, is_question: bool, is_tip: bool,
                is_anonymous: bool) -> Post:
    post.title, post.content = title, content
    post.is_question, post.is_tip, post.is_anonymous = is_question, is_tip, is_anonymous
    post.updated_at = datetime.now()
    clear_translations(db, "post", post.id)
    db.commit()
    return post


def delete_post(db: Session, post: Post) -> None:
    for c in post.comments:
        clear_translations(db, "comment", c.id)
    clear_translations(db, "post", post.id)
    for like in db.scalars(select(PostLike).where(PostLike.post_id == post.id)):
        db.delete(like)
    db.delete(post)
    db.commit()


def like_post(db: Session, user: User, post: Post) -> bool:
    """공감은 1인 1회, 본인 글 불가. 성공하면 True."""
    if post.author_id == user.id:
        return False
    if db.get(PostLike, (user.id, post.id)):
        return False
    db.add(PostLike(user_id=user.id, post_id=post.id))
    post.like_count += 1
    db.commit()
    return True


# ---------- 댓글 ----------
def next_anon_number(db: Session, post: Post, user: User) -> int | None:
    """같은 글 안에서는 같은 사람이 항상 같은 익명 번호를 받는다. 글쓴이는 번호 없음."""
    if user.id == post.author_id:
        return None
    existing = db.scalar(
        select(Comment.anon_number).where(
            Comment.post_id == post.id, Comment.author_id == user.id, Comment.anon_number.is_not(None)
        )
    )
    if existing:
        return existing
    max_num = db.scalar(select(func.max(Comment.anon_number)).where(Comment.post_id == post.id)) or 0
    return max_num + 1


def create_comment(db: Session, user: User, post: Post, content: str, is_anonymous: bool,
                   parent_id: int | None) -> Comment:
    if parent_id:
        parent = db.get(Comment, parent_id)
        # 대댓글은 1단계까지만 허용
        if not parent or parent.post_id != post.id or parent.parent_id is not None:
            parent_id = None
    comment = Comment(post_id=post.id, author_id=user.id, content=content, is_anonymous=is_anonymous,
                      parent_id=parent_id)
    if is_anonymous:
        comment.anon_number = next_anon_number(db, post, user)
    db.add(comment)
    post.comment_count += 1
    db.commit()
    return comment


def delete_comment(db: Session, comment: Comment) -> None:
    post = comment.post
    replies = db.scalars(select(Comment).where(Comment.parent_id == comment.id)).all()
    for c in [*replies, comment]:
        clear_translations(db, "comment", c.id)
        db.delete(c)
        post.comment_count -= 1
    db.commit()
