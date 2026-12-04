import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from config import Config
from controllers.chat import router as chat_router
from controllers.employees import router as employee_router
from controllers.regularization import router as regularization_router
from controllers.system import router as system_router
from controllers.mail import router as mail_router

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("main")

app = FastAPI(
    title="AI HR Assistant",
    description="Unified Enterprise AI HR Assistant with Static Policy RAG, Live HRMS Portal MCP Integration, and Role-Based Attendance",
    version="2.1.0",
    swagger_ui_parameters={"persistAuthorization": True}
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", response_class=FileResponse)
@app.get("/demo", response_class=FileResponse)
@app.get("/ui", response_class=FileResponse)
def serve_ui():
    """Serve the interactive Demo UI for employees and management."""
    if Config.FRONTEND_INDEX.exists():
        return FileResponse(Config.FRONTEND_INDEX)
    return {
        "message": "Welcome to AI HR Assistant",
        "status": "Running",
        "docs_url": "/docs"
    }


# Include Routers
app.include_router(chat_router)
app.include_router(employee_router)
app.include_router(regularization_router)
app.include_router(system_router)
app.include_router(mail_router)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)

