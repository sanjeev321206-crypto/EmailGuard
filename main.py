
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from email import policy
from email.parser import BytesParser
from bs4 import BeautifulSoup
from pathlib import Path
import joblib
import re

# Load the trained model
MODEL_PATH = Path(__file__).resolve().parents[1] / "models" / "emailguard_model.joblib"
model = joblib.load(MODEL_PATH)

app = FastAPI(
    title="EmailGuard API",
    description="Email spam classification service",
    version="1.0.0"
)

# Development origins only.
# Replace with the real website domain before production.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:5500"
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"]
)

MAX_EMAIL_LENGTH = 200_000
MAX_UPLOAD_SIZE = 1_000_000


class EmailRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_EMAIL_LENGTH)


def classify_email(text: str):
    text = text.strip()

    if not text:
        raise ValueError("Email content is empty.")

    probabilities = model.predict_proba([text])[0]
    ham_probability = float(probabilities[0])
    spam_probability = float(probabilities[1])

    prediction = (
        "Spam" if spam_probability >= 0.50
        else "Not Spam"
    )

    return {
        "prediction": prediction,
        "spam_probability": round(spam_probability * 100, 2),
        "ham_probability": round(ham_probability * 100, 2),
        "threshold": 0.50,
        "notice": (
            "This is a machine-learning estimate, "
            "not a guarantee that an email is safe."
        )
    }


def extract_eml_text(raw_bytes: bytes):
    message = BytesParser(policy=policy.default).parsebytes(raw_bytes)

    subject = str(message.get("subject") or "")
    body_parts = []

    if message.is_multipart():
        parts = message.walk()
    else:
        parts = [message]

    for part in parts:
        if part.get_content_disposition() == "attachment":
            continue

        content_type = part.get_content_type()

        if content_type not in ("text/plain", "text/html"):
            continue

        try:
            content = part.get_content()
        except Exception:
            continue

        if not isinstance(content, str):
            continue

        if content_type == "text/html":
            content = BeautifulSoup(
                content, "html.parser"
            ).get_text(" ", strip=True)

        body_parts.append(content)

    combined = subject + "\n" + "\n".join(body_parts)
    combined = re.sub(r"\s+", " ", combined).strip()

    if not combined:
        raise ValueError("No readable email text was found.")

    return combined


@app.get("/api/health")
def health():
    return {
        "status": "healthy",
        "service": "EmailGuard API",
        "model_loaded": model is not None
    }


@app.post("/api/analyze")
def analyze_email(request: EmailRequest):
    try:
        return classify_email(request.text)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.post("/api/analyze-eml")
async def analyze_eml(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith(".eml"):
        raise HTTPException(
            status_code=400,
            detail="Please upload an .eml file."
        )

    raw_bytes = await file.read(MAX_UPLOAD_SIZE + 1)

    if len(raw_bytes) > MAX_UPLOAD_SIZE:
        raise HTTPException(
            status_code=413,
            detail="File is too large. Maximum size is 1 MB."
        )

    try:
        email_text = extract_eml_text(raw_bytes)
        return classify_email(email_text)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception:
        raise HTTPException(
            status_code=400,
            detail="Unable to parse this email file."
        )


# Serve the EmailGuard website
from fastapi.staticfiles import StaticFiles

FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"

app.mount(
    "/",
    StaticFiles(directory=str(FRONTEND_DIR), html=True),
    name="frontend"
)
