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

# Giới hạn tối đa 2 luồng gọi Edge-TTS cùng lúc để tránh bị Microsoft chặn
edge_semaphore = asyncio.Semaphore(2)

class TTSRequest(BaseModel):
    text: str
    voice: Optional[str] = "vi-VN-NamMinhNeural"
    rate: Optional[str] = "+0%"
    speed: Optional[float] = None

def normalize_voice(voice: Optional[str]) -> str:
    if not voice:
        return "vi-VN-NamMinhNeural"
    v = voice.strip()
    if v.endswith("Neural"):
        return v
    lower_v = v.lower()
    if any(k in lower_v for k in ["hoaimy", "female", "nu", "nữ", "aoede", "kore", "leda"]):
        return "vi-VN-HoaiMyNeural"
    return "vi-VN-NamMinhNeural"

@app.get("/")
def health_check():
    return {"status": "ok", "message": "Vietsub TTS Server is running!"}

@app.post("/tts")
async def generate_tts(req: TTSRequest):
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Text is empty")

    rate_str = req.rate or "+0%"
    if req.speed is not None:
        percent = int(round((req.speed - 1.0) * 100))
        rate_str = f"+{percent}%" if percent >= 0 else f"{percent}%"

    voice = normalize_voice(req.voice)

    # Thử tạo giọng Edge-TTS tối đa 3 lần để đảm bảo 100% đồng nhất 1 giọng
    async with edge_semaphore:
        for attempt in range(3):
            try:
                communicate = edge_tts.Communicate(text, voice, rate=rate_str)
                audio_buffer = io.BytesIO()
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio":
                        audio_buffer.write(chunk["data"])
                if audio_buffer.getbuffer().nbytes > 0:
                    audio_buffer.seek(0)
                    return StreamingResponse(audio_buffer, media_type="audio/mpeg")
            except Exception as e:
                print(f"Edge-TTS attempt {attempt + 1} failed: {e}")
                if attempt < 2:
                    await asyncio.sleep(1.0 * (attempt + 1))

    # Chỉ dùng gTTS khi cả 3 lần gọi Edge-TTS đều thất bại hoàn toàn
    try:
        tts = gTTS(text=text, lang="vi", slow=False)
        fallback_buffer = io.BytesIO()
        tts.write_to_fp(fallback_buffer)
        fallback_buffer.seek(0)
        return StreamingResponse(fallback_buffer, media_type="audio/mpeg")
    except Exception as e2:
        raise HTTPException(status_code=500, detail=f"All TTS engines failed: {e2}")
