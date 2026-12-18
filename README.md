# One-to-One Real-Time Chat Application (FARM Stack)

A minimal, production-structured one-to-one real-time chat application built with:

- **Frontend:** React.js (Vite, React Router, Axios, Native WebSocket API)
- **Backend:** Python FastAPI + WebSockets + PyJWT + bcrypt
- **Database:** MongoDB (`chat_application` database via PyMongo `AsyncMongoClient`)

---

## Database Architecture (`chat_application`)

MongoDB uses a single database `chat_application` with **exactly three collections**:

1. **`users`**
   - Fields: `_id`, `name`, `email`, `password_hash`, `created_at`, `last_seen`, `is_online`
   - Index: unique index on `email`
2. **`conversations`**
   - Fields: `_id`, `participants` (2 ObjectIds), `participants_key` (canonical sorted pair string), `last_message`, `created_at`, `updated_at`
   - Indexes: unique index on `participants_key`; compound index on `(participants, updated_at DESC)`
3. **`messages`**
   - Fields: `_id`, `conversation_id`, `sender_id`, `receiver_id`, `message`, `timestamp`, `is_read`
   - Index: compound index on `(conversation_id, timestamp ASC)`

All timestamps are stored in UTC.

---

## Prerequisites

- **MongoDB** running locally (default: `mongodb://localhost:27017`)
- **Python 3.11+**
- **Node.js 18+** and **npm**

---

## Setup & Running Locally

### 1. Backend Setup

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment:

- **Windows (PowerShell):** `.\.venv\Scripts\Activate.ps1`
- **macOS / Linux:** `source .venv/bin/activate`

Install dependencies and configure `.env`:

```bash
pip install -r requirements.txt
cp .env.example .env
```

Edit `backend/.env` if needed (default connects to `mongodb://localhost:27017` and database `chat_application`).

Start the FastAPI server:

```bash
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

- Health check: `http://localhost:8000/api/health`
- Swagger API docs: `http://localhost:8000/docs`

### 2. Frontend Setup

In a separate terminal:

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

Open `http://localhost:5173` in two separate browser sessions (or normal + incognito window) to test real-time one-to-one messaging between two accounts.

---

## API & WebSocket Reference

### REST Endpoints
- `POST /api/auth/signup` — Register a new user
- `POST /api/auth/login` — Authenticate and receive JWT access token
- `GET /api/auth/me` — Get current authenticated user profile
- `GET /api/users/search?q={query}` — Search registered users by name or email (excludes self)
- `GET /api/users/{user_id}` — Get public profile of a user
- `POST /api/conversations` — Get existing or create a 1-to-1 conversation (`{ "other_user_id": "..." }`)
- `GET /api/conversations` — List user's conversations sorted by `updated_at` descending
- `GET /api/conversations/{conversation_id}` — Get conversation details (participants only)
- `GET /api/conversations/{conversation_id}/messages` — Get complete message history sorted chronologically
- `POST /api/conversations/{conversation_id}/read` — Mark unread incoming messages as read

### WebSocket (`WS /ws/{token}`)
- Client -> Server:
  - `{"type": "send_message", "conversation_id": "...", "message": "Hello!"}`
  - `{"type": "mark_read", "conversation_id": "..."}`
  - `{"type": "ping"}`
- Server -> Client:
  - `new_message` — Delivered in real time to the recipient after MongoDB persistence
  - `message_ack` — Acknowledgement to the sender's active connections
  - `online_status` — Broadcast when a user connects or disconnects
  - `messages_read` — Notifies the sender when the recipient reads messages
  - `error` — Structured validation/authorization error

---

## Running Automated Tests

Ensure MongoDB is running locally, then from `backend/`:

```bash
.\.venv\Scripts\python.exe -m pytest tests/test_e2e.py -v
```
