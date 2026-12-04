# DKB (Dankook Bridge)

단국대 유학생과 한국인 학생이 게시판으로 묻고 답하며 교류하는 커뮤니티 웹 서비스입니다.
게시글과 댓글은 Google Gemini API로 읽는 사람의 언어(한국어, 中文, 日本語, English)로 번역합니다.

## 주요 기능

- 회원가입 (한국인 / 외국인 학생 구분, 학년, 선호 언어 1~2개, 외국인은 국적과 체류 기간)
- 로그인 / 로그아웃 (게스트는 읽기만 가능)
- 게시글 CRUD (작성, 조회, 수정, 삭제), 질문·팁·익명 체크
- 전체 / 질문 / 팁 / HOT(공감 10개 이상) 탭, 검색, 페이지 나눔
- 댓글과 대댓글, 익명 번호(같은 글 안에서 같은 사람은 같은 번호, 글쓴이 표시)
- 공감 (1인 1회, 본인 글 불가)
- AI 번역 (번역 결과는 DB에 캐시, 실패하면 원문 표시)
- 내 정보 (내가 쓴 글, 댓글 단 글)
- REST API: `/api/v1/posts` CRUD, `/docs` 에서 확인

## 보안

- 비밀번호 PBKDF2-SHA256 해시 저장
- 서명된 세션 쿠키 (HttpOnly, SameSite=Lax)
- 모든 쓰기 요청 CSRF 토큰 검사
- 본인 글·댓글만 수정·삭제 (서버에서 권한 검사)
- 로그인 5회 실패 시 10분 잠금
- 템플릿 자동 이스케이프로 XSS 방지, ORM 사용으로 SQL 인젝션 방지
- 익명 글은 API 응답에서도 작성자 정보를 숨김
- 번역 프롬프트 인젝션 방지 (본문은 데이터로만 취급)

## 실행 방법 (Windows PowerShell)

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload
```

브라우저에서 http://127.0.0.1:8000 접속. API 문서는 http://127.0.0.1:8000/docs

AI 번역을 쓰려면 `.env` 의 `GEMINI_API_KEY` 에 Google AI Studio에서 발급한 키를 넣습니다.

## 테스트

```powershell
pytest
```

## 기술 스택

Python, FastAPI, SQLAlchemy, SQLite, Jinja2, Google Gemini API
