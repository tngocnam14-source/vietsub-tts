import io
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

class TTSRequest(BaseModel):
    text: str
    voice: Optional[str] = "vi-VN-NamMinhNeural"
    rate: Optional[str] = "+0%"
    speed: Optional[float] = None

def normalize_voice(voice: Optional[str]) -> str:
    if not voice:
        return "vi-VN-NamMinhNeural"
    v = voice.strip()
    # Nếu đã đúng chuẩn Edge-TTS (vd: vi-VN-NamMinhNeural, vi-VN-HoaiMyNeural)
    if v.endswith("Neural"):
        return v
    # Tự động nhận diện giọng nữ nếu web gửi tên giọng khác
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

    # Cách 1: Ưu tiên tạo giọng chất lượng cao bằng Edge-TTS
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
        print(f"Edge-TTS error ({e}), switching to gTTS fallback...")

    # Cách 2: Dự phòng tự động bằng gTTS (luôn tạo ra file MP3 thật, không bị lỗi 500)
    try:
        tts = gTTS(text=text, lang="vi", slow=False)
        fallback_buffer = io.BytesIO()
        tts.write_to_fp(fallback_buffer)
        fallback_buffer.seek(0)
        return StreamingResponse(fallback_buffer, media_type="audio/mpeg")
    except Exception as e2:
        raise HTTPException(status_code=500, detail=f"All TTS engines failed: {e2}")
