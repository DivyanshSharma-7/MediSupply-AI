# MediSupply AI

AI-powered healthcare medicine inventory intelligence platform that predicts medicine stockouts, detects near-expiry inventory, recommends redistribution between healthcare facilities, and generates procurement suggestions.

## Tech Stack

- **Frontend:** React, Vite, JavaScript, Tailwind CSS, Recharts
- **Backend:** Python, FastAPI, Uvicorn, SQLAlchemy
- **Database:** SQLite (WAL mode enabled)
- **Data Processing:** Pandas, NumPy

## Project Structure

```text
MediSupply AI/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   └── routes/
│   │   │       └── health.py       # API & SQLite readiness endpoint
│   │   ├── core/
│   │   │   └── config.py           # Environment-backed Settings
│   │   ├── db/
│   │   │   ├── database.py         # SQLite engine & session lifecycle
│   │   │   └── models.py           # SQLAlchemy ORM models
│   │   ├── schemas/                # Pydantic request/response schemas
│   │   ├── services/               # Forecasting & analytics modules
│   │   └── main.py                 # FastAPI entrypoint & CORS setup
│   ├── .env.example
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── services/
│   │   │   └── api.js              # Fetch client configured via VITE_API_BASE_URL
│   │   ├── App.jsx                 # Foundation shell & health check UI
│   │   ├── index.css               # Tailwind CSS directives
│   │   └── main.jsx
│   ├── .env.example
│   ├── index.html
│   ├── package.json
│   ├── postcss.config.js
│   ├── tailwind.config.js
│   └── vite.config.js
├── .gitignore
└── README.md
```

## Prerequisites

- **Python** 3.11+ (tested on Python 3.14)
- **Node.js** 18+ and **npm**

## Environment Variables

### Backend (`backend/.env`)

Copy `backend/.env.example` to `backend/.env` if not already present:

```env
APP_NAME="MediSupply AI API"
APP_VERSION="0.1.0"
ENVIRONMENT="development"
DEBUG=true
HOST="0.0.0.0"
PORT=8000
DATABASE_URL="sqlite:///./medisupply.db"
CORS_ORIGINS="http://localhost:5173,http://127.0.0.1:5173"
```

### Frontend (`frontend/.env`)

Copy `frontend/.env.example` to `frontend/.env` if not already present:

```env
VITE_APP_NAME="MediSupply AI"
VITE_API_BASE_URL="http://localhost:8000"
```

## Running Backend & Frontend Independently

Both services are decoupled and run in separate terminals.

### 1. Run the FastAPI Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m app.db.seed
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

> **macOS / Linux:** replace `.\.venv\Scripts\Activate.ps1` with `source .venv/bin/activate`.

Once running:
- API Docs (Swagger UI): `http://localhost:8000/docs`
- Health Check (includes SQLite check): `http://localhost:8000/api/v1/health`

### 2. Run the React Frontend

```powershell
cd frontend
npm install
npm run dev
```

> **Windows PowerShell note:** If PowerShell blocks `npm.ps1` due to execution policy, use `npm.cmd install` and `npm.cmd run dev`.

Once running:
- Frontend App: `http://localhost:5173`

## Verification

1. Start the backend and visit `http://localhost:8000/api/v1/health` — verify `"status": "ok"` and `"connected": true`.
2. Start the frontend and open `http://localhost:5173` — the header badge should display **Backend Connected**, along with SQLite and Pandas/NumPy runtime details.
