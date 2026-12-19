import hashlib
import hmac
import io
import json
import os
import secrets

import face_recognition
import numpy as np
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from passlib.context import CryptContext
from PIL import Image, ImageOps
from sqlalchemy import func
from sqlalchemy.orm import Session

import core
import models
from database import SessionLocal, engine
from models import Voter

load_dotenv()
models.Base.metadata.create_all(bind=engine)

app = FastAPI()
templates = Jinja2Templates(directory="templates")
app.add_middleware(core.create_cors_middleware)

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Faces closer than this distance count as the same person (face_recognition's usual default).
FACE_MATCH_THRESHOLD = float(os.getenv("FACE_MATCH_THRESHOLD", "0.6"))
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_SIDE = 800

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")
SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)
ADMIN_COOKIE = "admin_session"


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ---------------------------------------------------------------- face helpers

async def encoding_from_upload(image: UploadFile) -> np.ndarray:
    """Read a photo taken in the voter's browser and return its face encoding."""
    data = await image.read()
    if not data:
        raise HTTPException(status_code=400, detail="No photo received. Please take a photo with your camera.")
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=400, detail="Photo is too large (max 5 MB).")
    try:
        pil = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    except Exception:
        raise HTTPException(status_code=400, detail="Could not read the photo. Please try again.")
    pil.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
    pixels = np.array(pil)

    locations = face_recognition.face_locations(pixels)
    if not locations:
        raise HTTPException(status_code=400, detail="No face found in the photo. Face the camera in good light and try again.")
    # Use the largest face in the frame
    largest = max(locations, key=lambda box: (box[2] - box[0]) * (box[1] - box[3]))
    encodings = face_recognition.face_encodings(pixels, [largest])
    if not encodings:
        raise HTTPException(status_code=400, detail="Could not read the face in the photo. Please try again.")
    return encodings[0]


def face_matches(voter: Voter, candidate: np.ndarray) -> bool:
    if not voter.face_encoding:
        return False
    reference = np.array(json.loads(voter.face_encoding))
    distance = float(np.linalg.norm(reference - candidate))
    print(f"Face distance for {voter.voter_id}: {distance:.3f}")
    return distance < FACE_MATCH_THRESHOLD


# ---------------------------------------------------------------- admin auth

def _admin_token(username: str) -> str:
    return hmac.new(SECRET_KEY.encode(), username.encode(), hashlib.sha256).hexdigest()


def is_admin(request: Request) -> bool:
    token = request.cookies.get(ADMIN_COOKIE)
    return bool(ADMIN_USERNAME and token and hmac.compare_digest(token, _admin_token(ADMIN_USERNAME)))


def require_admin(request: Request):
    if not is_admin(request):
        raise HTTPException(status_code=401, detail="Admin login required.")


# ---------------------------------------------------------------- voters

def is_valid_voter_Id(voter_Id: int) -> bool:
    return len(str(voter_Id)) == 10


def voter_summary(voter: Voter) -> dict:
    return {
        "voter_Id": voter.voter_id,
        "name": voter.name,
        "status": "Voted" if voter.status else "Not Voted",
    }


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/register", dependencies=[Depends(require_admin)])
async def get_data(db: Session = Depends(get_db)):
    voters = db.query(Voter).all()
    return {"data": [voter_summary(v) for v in voters]}


@app.post("/register")
async def register(
    voter_Id: int = Form(...),
    username: str = Form(...),
    password: str = Form(...),
    image: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    if not is_valid_voter_Id(voter_Id):
        raise HTTPException(status_code=400, detail="Invalid voter_Id length. It should be of length 10.")
    if db.query(Voter).filter(Voter.voter_id == voter_Id).first():
        raise HTTPException(status_code=400, detail="voter_Id already taken")
    if db.query(Voter).filter(Voter.name == username).first():
        raise HTTPException(status_code=400, detail="Username already taken")

    encoding = await encoding_from_upload(image)

    new_voter = Voter(
        voter_id=voter_Id,
        name=username,
        password=pwd_context.hash(password),
        face_encoding=json.dumps(encoding.tolist()),
    )
    db.add(new_voter)
    db.commit()
    return {"message": "Success"}


@app.post("/login")
async def login(
    voter_Id: int = Form(...),
    password: str = Form(...),
    image: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    voter = db.query(Voter).filter(Voter.voter_id == voter_Id).first()
    if not voter:
        raise HTTPException(status_code=404, detail="User not found.")
    if not pwd_context.verify(password, voter.password):
        raise HTTPException(status_code=401, detail="Incorrect password. Please check.")
    if not face_matches(voter, await encoding_from_upload(image)):
        raise HTTPException(status_code=401, detail="Face recognition failed.")
    return voter_summary(voter)


@app.get("/dashboard/{voter_Id}")
async def dashboard(voter_Id: int, db: Session = Depends(get_db)):
    voter = db.query(Voter).filter(Voter.voter_id == voter_Id).first()
    if not voter:
        raise HTTPException(status_code=404, detail="User not found.")
    return JSONResponse(voter_summary(voter))


@app.post("/vote/{voter_Id}/{party}")
async def vote(voter_Id: int, party: str, db: Session = Depends(get_db)):
    voter = db.query(Voter).filter(Voter.voter_id == voter_Id).first()
    if voter is None:
        raise HTTPException(status_code=404, detail="Voter not found")
    if voter.status:
        raise HTTPException(status_code=400, detail="Voter has already voted")
    voter.status = True
    voter.voted_party = party
    db.commit()
    return {"message": f"Vote for {party} recorded successfully", **voter_summary(voter)}


@app.post("/forgot-password")
async def forgot_password(
    voter_id: int = Form(...),
    new_password: str = Form(...),
    confirm_password: str = Form(...),
    image: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    voter = db.query(Voter).filter(Voter.voter_id == voter_id).first()
    if not voter:
        raise HTTPException(status_code=404, detail="User not found")
    if new_password != confirm_password:
        raise HTTPException(status_code=400, detail="Passwords do not match")
    if not face_matches(voter, await encoding_from_upload(image)):
        raise HTTPException(status_code=401, detail="Face recognition failed.")
    voter.password = pwd_context.hash(new_password)
    db.commit()
    return {"message": "Password updated successfully"}


# ---------------------------------------------------------------- admin API

ALLOWED_UPDATE_FIELDS = {"name"}


@app.put("/users/{voter_id}", dependencies=[Depends(require_admin)])
async def update_user(voter_id: int, new_data: dict, db: Session = Depends(get_db)):
    voter = db.query(Voter).filter(Voter.voter_id == voter_id).first()
    if not voter:
        raise HTTPException(status_code=404, detail="User not found")
    user_info = {"voter_id": voter.voter_id, "name": voter.name}
    for key, value in new_data.items():
        if key in ALLOWED_UPDATE_FIELDS:
            setattr(voter, key, value)
    db.commit()
    return {"message": "User information updated successfully", "user_info": user_info}


@app.delete("/users/{voter_id}", dependencies=[Depends(require_admin)])
async def delete_user(voter_id: int, db: Session = Depends(get_db)):
    voter = db.query(Voter).filter(Voter.voter_id == voter_id).first()
    if not voter:
        raise HTTPException(status_code=404, detail="User not found")
    db.delete(voter)
    db.commit()
    return {"message": "User deleted successfully"}


def tally(db: Session) -> dict:
    rows = (
        db.query(Voter.voted_party, func.count(Voter.voter_id))
        .filter(Voter.voted_party.isnot(None))
        .group_by(Voter.voted_party)
        .all()
    )
    return {party: count for party, count in rows}


@app.get("/count-votes", dependencies=[Depends(require_admin)])
async def count_votes(db: Session = Depends(get_db)):
    return tally(db)


@app.get("/search-voter/{voter_Id}", dependencies=[Depends(require_admin)])
@app.post("/search-voter/{voter_Id}", dependencies=[Depends(require_admin)])
async def search_voter(voter_Id: int, db: Session = Depends(get_db)):
    voter = db.query(Voter).filter(Voter.voter_id == voter_Id).first()
    if not voter:
        raise HTTPException(status_code=404, detail="Voter not found")
    return voter_summary(voter)


# ---------------------------------------------------------------- admin pages

def admin_page(request: Request, template: str, **context):
    if not is_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)
    return templates.TemplateResponse(template, {"request": request, **context})


@app.get("/", response_class=HTMLResponse)
async def landing(request: Request):
    return templates.TemplateResponse("adminlogin.html", {"request": request})


@app.get("/admin/login", response_class=HTMLResponse)
async def admin_login_page(request: Request):
    return templates.TemplateResponse("adminlogin.html", {"request": request})


@app.post("/admin-login")
async def admin_login(request: Request, username: str = Form(...), password: str = Form(...)):
    if not (ADMIN_USERNAME and ADMIN_PASSWORD):
        raise HTTPException(status_code=503, detail="Admin login is not configured on the server.")
    if not (hmac.compare_digest(username, ADMIN_USERNAME) and hmac.compare_digest(password, ADMIN_PASSWORD)):
        raise HTTPException(status_code=401, detail="Invalid credentials. Access denied.")
    response = RedirectResponse(url="/admin/dashboard", status_code=303)
    response.set_cookie(
        ADMIN_COOKIE,
        _admin_token(ADMIN_USERNAME),
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https",
        max_age=8 * 3600,
    )
    return response


@app.get("/admin/dashboard", response_class=HTMLResponse)
async def admin_dashboard(request: Request):
    return admin_page(request, "admindashboard.html")


@app.get("/admin/search", response_class=HTMLResponse)
async def admin_search(request: Request):
    return admin_page(request, "search-voter.html")


@app.get("/admin/update", response_class=HTMLResponse)
async def admin_update(request: Request):
    return admin_page(request, "update-voter.html")


@app.get("/admin/delete", response_class=HTMLResponse)
async def admin_delete(request: Request):
    return admin_page(request, "delete-voter.html")


@app.get("/admin/count-votes", response_class=HTMLResponse)
async def admin_count_votes(request: Request, db: Session = Depends(get_db)):
    total_votes = [{"voted_party": p, "total_votes": c} for p, c in tally(db).items()]
    return admin_page(request, "countvote.html", total_votes=total_votes)


@app.get("/admin/logout")
async def logout():
    response = RedirectResponse(url="/admin/login", status_code=303)
    response.delete_cookie(ADMIN_COOKIE)
    return response
