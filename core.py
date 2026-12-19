import os

from fastapi.middleware.cors import CORSMiddleware

# Frontend origins allowed to call the API.
# FRONTEND_URL can hold one URL or several separated by commas.
origins = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]
origins += [o.strip().rstrip("/") for o in os.getenv("FRONTEND_URL", "").split(",") if o.strip()]


def create_cors_middleware(app):
    return CORSMiddleware(
        app,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
