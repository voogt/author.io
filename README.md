# React + Flask + Auther.io App

This workspace contains:

- `frontend/`: React (Vite) chat UI
- `backend/`: Flask API that forwards chat requests to Ollama

## Make Commands

From the repository root:

```bash
make install-frontend
```

- `make frontend` starts only the frontend dev server
- `make backend` starts only the backend server
- `make dev` starts frontend + backend at the same time

## Prerequisites

- Node.js 20+
- Python 3.10+
- Ollama installed and running

## 1) Start Ollama

```bash
ollama serve
```

In another terminal, pull and test a model (example):

```bash
ollama pull llama3.2
```

## 2) Start backend

```bash
cd backend
python3 -m pip install -r requirements.txt
python3 app.py
```

Optional environment variables:

- `PORT` (default: `8080`)
- `OLLAMA_URL` (default: `http://10.42.0.212:11434`)
- `OLLAMA_CHAT_TIMEOUT` (default: `5m`, supports `ms`, `s`, `m`, `h` suffixes such as `30s`, `2m`, `1h`)

The frontend model dropdown is loaded from backend `GET /api/models`, which forwards to Ollama `GET /api/tags`.

Health check:

```bash
curl http://localhost:8080/api/health
```

Terminal client (optional):

```bash
cd backend
python3 cli.py
```

One-shot prompt mode:
```bash
cd backend && python3 cli.py --prompt "Write a short poem about clouds"
```

## 3) Start frontend

```bash
cd frontend
npm install
npm run dev
```

Optional environment variable for frontend:

- `VITE_API_BASE_URL` (default: `http://localhost:8080`)

Open the app from the Vite URL (usually `http://localhost:5173`).

## API

`POST /api/chat`

Request body:

```json
{
  "model": "llama3.2",
  "messages": [
    { "role": "user", "content": "Hello" }
  ]
}
```

Response body:

```json
{
  "reply": "Hi!"
}
```
