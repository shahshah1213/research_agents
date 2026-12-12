import threading
from datetime import date
from dotenv import load_dotenv
load_dotenv()
from fastapi import FastAPI
from apscheduler.schedulers.background import BackgroundScheduler
import db, agents

db.init()
app = FastAPI(title="Research Agents API")

# Roz subah 7:00 (apna timezone yahan change karo)
sched = BackgroundScheduler(timezone="Asia/Karachi")
sched.add_job(agents.run_all, "cron", hour=7, minute=0)
sched.start()

@app.get("/reports/{topic}")
def get_report(topic: str, day: str | None = None):
    return db.get_report(topic, day or date.today().isoformat())

@app.get("/history/{topic}")
def history(topic: str):
    return db.history(topic)

@app.post("/run")
def run(topic: str = "all"):
    threading.Thread(target=agents.run_topic, args=(topic,), daemon=True).start()
    return {"status": "started", "topic": topic}
