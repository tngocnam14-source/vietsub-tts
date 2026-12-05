import io
import edge_tts
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class TTSRequest(BaseModel):
    text: str
    voice: Optional[str] = "vi-VN-NamMinhNeural"
    rate: Optional[str] = "+0%"
    speed: Optional[float] = None

@app.get("/")
def health_check():
    return {"status": "ok", "message": "Vietsub TTS Server is running!"}

@app.post("/tts")
async def generate_tts(req: TTSRequest):
    if not req.text or not req.text.strip():
        raise HTTPException(status_code=400, detail="Text is empty")

    rate_str = req.rate or "+0%"
    if req.speed is not None:
        percent = int(round((req.speed - 1.0) * 100))
        rate_str = f"+{percent}%" if percent >= 0 else f"{percent}%"

    voice = req.voice or "vi-VN-NamMinhNeural"

    try:
        communicate = edge_tts.Communicate(req.text.strip(), voice, rate=rate_str)
        audio_buffer = io.BytesIO()
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_buffer.write(chunk["data"])
        audio_buffer.seek(0)
        return StreamingResponse(audio_buffer, media_type="audio/mpeg")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
