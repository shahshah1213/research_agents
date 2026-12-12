"""GitHub Actions roz yeh chalata hai: sab agents + market routine, phir DB save."""
from dotenv import load_dotenv
load_dotenv()
import db, agents

db.init()
agents.run_all()
print("Daily run complete")
