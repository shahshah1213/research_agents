import os, json, time
from typing import TypedDict
from concurrent.futures import ThreadPoolExecutor
from dotenv import load_dotenv
from langgraph.graph import StateGraph, START, END
from groq import Groq
import sources, routine, db

load_dotenv()
client = Groq()
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

LANG = " Write the entire report in clear English only. Use markdown with bullets and links."

PROMPTS = {
    "ai": "You are an AI research analyst. From the data, summarize today's top "
          "developments, important papers and trends." + LANG,
    "crypto": "You are a crypto research analyst. Summarize market movement, "
              "trending coins and news. Mention risks." + LANG,
    "finance": "You are a US markets research analyst. Summarize stocks, indices "
               "and Treasury yields (bonds), with a hint about the yield curve. "
               "This is research only, not financial advice." + LANG,
    "routine": "You are a market analyst. You get 17 indicators in a fixed order, "
               "each with its last 10 values and trend. Write one short numbered line "
               "per indicator in the same order, then a 3-line overall read "
               "(risk-on or risk-off). Research only, not financial advice." + LANG,
}
FETCHERS = {"ai": sources.fetch_ai, "crypto": sources.fetch_crypto,
            "finance": sources.fetch_finance, "routine": routine.fetch_routine}

class State(TypedDict):
    raw: dict
    report: str

def llm(system, content):
    """Groq free tier ki per-minute limit aaye to ruk kar dobara koshish karta hai."""
    for attempt in range(6):
        try:
            m = client.chat.completions.create(
                model=MODEL, max_tokens=3000,
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": content}])
            return m.choices[0].message.content
        except Exception as e:
            if any(k in str(e) for k in ("rate_limit", "429", "413")):
                time.sleep(25)
                continue
            raise
    raise RuntimeError("Groq rate limit baar baar aaya")

def build_agent(topic):
    def fetch(state):
        return {"raw": FETCHERS[topic]()}
    def analyze(state):
        data = json.dumps(state["raw"], default=str)[:8000]
        return {"report": llm(PROMPTS[topic], data)}
    def save(state):
        db.save_report(topic, state["report"], state["raw"])
        return {}
    g = StateGraph(State)
    g.add_node("fetch", fetch)
    g.add_node("analyze", analyze)
    g.add_node("save", save)
    g.add_edge(START, "fetch")
    g.add_edge("fetch", "analyze")
    g.add_edge("analyze", "save")
    g.add_edge("save", END)
    return g.compile()

AGENTS = {t: build_agent(t) for t in FETCHERS}

def run_one(topic):
    try:
        out = AGENTS[topic].invoke({"raw": {}, "report": ""})
        return topic, out["report"]
    except Exception as e:  # ek agent fail ho to baaqi chalte rahein
        print(f"[{topic}] failed: {e}")
        return topic, f"(Agent failed: {str(e)[:200]})"

def run_all():
    with ThreadPoolExecutor(1) as ex:
        results = dict(ex.map(run_one, FETCHERS))
    # Supervisor: reports ka daily brief (har report chhoti kar ke)
    combined = "\n\n".join(f"## {t.upper()}\n{r[:1500]}" for t, r in results.items())
    try:
        brief = llm("You are a supervisor. From the reports, write a short Daily Brief: "
                    "top 5 takeaways and a 'what to watch today' section. English only, markdown.",
                    combined)
    except Exception as e:
        brief = f"(Daily brief nahi ban saka: {str(e)[:200]})"
    db.save_report("brief", brief, {})
    return results

def run_topic(topic):
    if topic in FETCHERS:
        run_one(topic)
    else:
        run_all()
