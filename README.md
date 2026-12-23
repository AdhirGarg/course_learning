# AI Course Learning & Recommendation App

An agentic AI web application that analyzes a user's profile or resume, identifies skill gaps, and recommends personalized learning paths and courses using the Model Context Protocol (MCP).

## Features

* **Profile Analysis & Streaming:** Parses uploaded resumes or profile text to extract current skills, experience, and learning goals with real-time streaming responses.
* **MCP Server Integrations:**
  * `profile-parser`: Extracts structured skill profiles from user documents.
  * `microsoft-learn`: Connects to the official Microsoft Learn MCP endpoint (`https://microsoft.com`) to fetch relevant modules and certifications without authentication.
  * `course-finder`: Searches the open web for courses grouped by recommended search topics.
* **FastAPI Backend:** Exposes REST and streaming endpoints (including `/recommend-courses`) with CORS support and performance logging.

## Snapshots
![Swagger Screenshot](data/snapshots/swagger.png)
![ Screenshot](data/snapshots/FirstScreen.png)

![ Screenshot](data/snapshots/SecondScreen.png)

![ Screenshot](data/snapshots/ThirdScreen.png)
![ Screenshot](data/snapshots/FourthScreen.png)

![ Screenshot](data/snapshots/FifthScreen.png)


## Project Structure

```text
course_learning/
├── backend/
│   ├── main.py                  # FastAPI server & API endpoints
│   ├── mcp_config.json          # MCP server connection configurations
│   ├── profile_parser_mcp.py    # Local MCP server for resume/profile parsing
│   ├── course_mcp.py            # Local MCP server for web course discovery
│   └── requirements.txt         # Python dependencies
├── frontend/
│   └── index.html               # Web UI for profile upload & course display
└── README.md
```

## Setup & Installation

### 1. Prerequisites
* Python 3.10 or higher
* An active LLM backend (e.g., Ollama running locally or an API key for your chosen provider)

### 2. Backend Setup
Navigate to the `backend` directory, create a virtual environment, and install the dependencies:

```powershell
cd backend
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Configuration
Verify that `mcp_config.json` in the `backend/` folder points to your local MCP scripts and the remote Microsoft Learn server:

```json
{
  "mcpServers": {
    "profile-parser": {
      "command": "python",
      "args": ["profile_parser_mcp.py"]
    },
    "course-finder": {
      "command": "python",
      "args": ["course_mcp.py"]
    },
    "microsoft-learn": {
      "url": "https://microsoft.com"
    }
  }
}
```

### 4. Running the Application
Start the FastAPI server from the `backend` folder:

```powershell
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Once running, open `frontend/index.html` in your browser (or serve it via a local static server) and access the interactive API docs at `http://localhost:8000/docs`.
