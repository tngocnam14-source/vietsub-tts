import io
import asyncio
import edge_tts
from gtts import gTTS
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

edge_semaphore = asyncio.Semaphore(2)

class TTSRequest(BaseModel):
    text: str
    voice: Optional[str] = "vi-VN-NamMinhNeural"
    rate: Optional[str] = "+0%"
    pitch: Optional[str] = None
    speed: Optional[float] = None

def resolve_voice_config(voice: Optional[str], rate: Optional[str], pitch: Optional[str], speed: Optional[float]):
    v = (voice or "vi-VN-NamMinhNeural").strip()
    base_pitch = "+0Hz"
    speed_multiplier = 1.0

    if v == "vi-VN-NamTreReview":
        actual_voice = "vi-VN-NamMinhNeural"
        base_pitch = "+10Hz"
        speed_multiplier = 1.12
    elif v == "vi-VN-NuTreReview":
        actual_voice = "vi-VN-HoaiMyNeural"
        base_pitch = "+6Hz"
        speed_multiplier = 1.08
    elif v.endswith("Neural"):
        actual_voice = v
    else:
        lower_v = v.lower()
        if any(k in lower_v for k in ["hoaimy", "female", "nu", "nữ", "aoede", "kore", "leda"]):
            actual_voice = "vi-VN-HoaiMyNeural"
        else:
            actual_voice = "vi-VN-NamMinhNeural"

    # Tự động chuẩn hóa pitch (tránh lỗi "0Hz" thiếu dấu +)
    raw_pitch = pitch.strip() if pitch and pitch.strip() else base_pitch
    if not raw_pitch.startswith(("+", "-")):
        raw_pitch = f"+{raw_pitch}"
    if not raw_pitch.endswith("Hz"):
        raw_pitch = f"{raw_pitch}Hz"
    final_pitch = raw_pitch

    # Tự động chuẩn hóa rate (tránh lỗi "0%" thiếu dấu +)
    if speed is not None:
        effective_speed = speed * speed_multiplier
        percent = int(round((effective_speed - 1.0) * 100))
        final_rate = f"+{percent}%" if percent >= 0 else f"{percent}%"
    elif rate and rate.strip():
        r = rate.strip()
        if not r.startswith(("+", "-")):
            r = f"+{r}"
        if not r.endswith("%"):
            r = f"{r}%"
        final_rate = r
    else:
        percent = int(round((speed_multiplier - 1.0) * 100))
        final_rate = f"+{percent}%" if percent >= 0 else f"{percent}%"

    return actual_voice, final_rate, final_pitch

@app.get("/")
def health_check():
    return {"status": "ok", "message": "Vietsub TTS Server is running!"}

@app.post("/tts")
async def generate_tts(req: TTSRequest):
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Text is empty")

    voice, rate_str, pitch_str = resolve_voice_config(req.voice, req.rate, req.pitch, req.speed)

    async with edge_semaphore:
        for attempt in range(3):
            try:
                communicate = edge_tts.Communicate(text, voice, rate=rate_str, pitch=pitch_str)
                audio_buffer = io.BytesIO()
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio":
                        audio_buffer.write(chunk["data"])
                if audio_buffer.getbuffer().nbytes > 0:
                    audio_buffer.seek(0)
                    return StreamingResponse(audio_buffer, media_type="audio/mpeg")
            except Exception as e:
                print(f"Edge-TTS attempt {attempt + 1} failed ({voice}, {rate_str}, {pitch_str}): {e}")
                if attempt < 2:
                    await asyncio.sleep(1.0 * (attempt + 1))

    try:
        tts = gTTS(text=text, lang="vi", slow=False)
        fallback_buffer = io.BytesIO()
        tts.write_to_fp(fallback_buffer)
        fallback_buffer.seek(0)
        return StreamingResponse(fallback_buffer, media_type="audio/mpeg")
    except Exception as e2:
        raise HTTPException(status_code=500, detail=f"All TTS engines failed: {e2}")
