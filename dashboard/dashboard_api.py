from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import jsonlines

app = FastAPI()

# اجازه دسترسی از فرانت
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)

@app.get("/logs")
def get_logs():
    data = []
    with jsonlines.open("logs/conversations.jsonl") as reader:
        for obj in reader:
            data.append(obj)
    return {"logs": data}
