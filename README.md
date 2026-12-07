# MediSupply AI

**AI-Powered Healthcare Medicine Inventory Intelligence Platform**

MediSupply AI is an intelligent healthcare inventory management platform designed to help healthcare facilities manage medicine availability, predict potential stockouts, monitor medicine expiry, and redistribute surplus inventory efficiently.

The platform uses data-driven intelligence to support better inventory decisions and reduce medicine wastage.

## Key Features

### 1. Healthcare Inventory Management
- Manage multiple healthcare facilities.
- Monitor medicine stock levels and availability.
- Track inventory batches and consumption records.

### 2. AI-Based Stockout Prediction
- Analyze historical medicine consumption.
- Estimate future medicine demand.
- Identify medicines at risk of stockouts.
- Classify inventory risk into CRITICAL, HIGH, MEDIUM, and SAFE levels.

### 3. Medicine Expiry Intelligence
- Monitor medicine batch expiry dates.
- Identify expired and near-expiry medicines.
- Apply First Expiry, First Out (FEFO) principles.
- Estimate potential medicine wastage.

### 4. Smart Medicine Redistribution
- Identify facilities with surplus medicine inventory.
- Recommend transfers to facilities facing shortages.
- Protect donor facility reserve stock.
- Validate receiver requirements before transfer completion.
- Track transfer proposals and transaction history.

### 5. Transfer Management
- Generate redistribution proposals.
- Approve or reject pending proposals.
- Complete approved transfers.
- Update inventory and batch quantities safely.
- Prevent duplicate transfer completion.

## Tech Stack

| Component | Technologies |
|---|---|
| Frontend | React, Vite, JavaScript |
| Styling | Tailwind CSS |
| Charts | Recharts |
| Backend | Python, FastAPI, Uvicorn |
| Database | SQLite, SQLAlchemy |
| Data Processing | Pandas, NumPy |
| Testing | Pytest |

## System Architecture

```text
                 MediSupply AI
                       |
          +------------+------------+
          |                         |
     React Frontend             FastAPI Backend
          |                         |
     Dashboard UI             Business Logic
          |                         |
     API Integration       Prediction & Analytics
          |                         |
          +------------+------------+
                       |
                  SQLite Database
                       |
          +------------+------------+
          |            |            |
       Inventory    Expiry     Redistribution
       Management  Intelligence   Management
```

## Project Structure

```text
MediSupply AI/
|
|-- backend/
|   |-- app/
|   |   |-- api/
|   |   |   |-- routes/
|   |   |-- core/
|   |   |-- db/
|   |   |-- schemas/
|   |   |-- services/
|   |   |-- main.py
|   |
|   |-- tests/
|   |-- requirements.txt
|   |-- .env.example
|
|-- frontend/
|   |-- src/
|   |-- public/
|   |-- package.json
|   |-- .env.example
|
|-- .gitignore
|-- README.md
```

*Note: This is a simplified project structure; additional modules and files may exist.*

## Getting Started

### Prerequisites

- Python 3.11 or later
- Node.js and npm
- Git

### 1. Clone the Repository

```bash
git clone https://github.com/DivyanshSharma-7/MediSupply-AI.git
cd MediSupply-AI
```

### 2. Start the Backend

Open a terminal:

```powershell
cd backend
```

Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install dependencies:

```powershell
pip install -r requirements.txt
```

Initialize the simulated database:

```powershell
python -m app.db.seed
```

Start the FastAPI server:

```powershell
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Backend API:

- API documentation: http://localhost:8000/docs
- Health check: http://localhost:8000/api/v1/health

### 3. Start the Frontend

Open a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

For Windows PowerShell, use `npm.cmd install` and `npm.cmd run dev` if the npm execution policy causes problems.

Frontend:

http://localhost:5173

Keep both backend and frontend servers running while using the application.

## Testing and Verification

The project has been tested with:

- **22/22 backend tests passing** across stockout prediction, expiry intelligence, and redistribution.
- Successful Vite production build.
- API endpoint and health-check verification.
- Redistribution workflow verification, including approval, rejection, completion, and duplicate-completion protection.

## Current Development Status

| Phase | Feature | Status |
|---|---|---|
| Phase 1 | Project Foundation | Completed |
| Phase 2 | Database & Inventory Management | Completed |
| Phase 3 | Stockout Prediction | Completed |
| Phase 4 | Expiry Intelligence | Completed |
| Phase 5 | Smart Medicine Redistribution | Completed |
| Phase 6 | Procurement Suggestions | Planned |
| Phase 7 | AI Decision Intelligence | Planned |

## Important Notes

- The application currently uses simulated healthcare inventory data.
- Logistics and medicine transfers are simulated.
- Procurement suggestions and advanced AI decision intelligence are planned future enhancements.
- This prototype is intended for demonstration and development, not direct clinical or production use.
- No real patient data is required.

## Future Scope

- Intelligent procurement recommendations.
- Advanced AI-driven decision support.
- Role-based access control.
- Real-time inventory synchronization.
- Integration with healthcare supply-chain systems.
- Production deployment and scalability improvements.

## Project Goal

**To reduce medicine shortages and wastage through predictive intelligence, better inventory visibility, and smarter resource allocation across healthcare facilities.**