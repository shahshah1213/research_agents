import os, json
from typing import TypedDict
from concurrent.futures import ThreadPoolExecutor
from dotenv import load_dotenv
from langgraph.graph import StateGraph, START, END
from groq import Groq
import sources, db
import routine

load_dotenv()
client = Groq()
MODEL = os.getenv("GROQ_MODEL","llama-3.3-70b-versatile")

LANG = " Write the entire report in clear English only. Use markdown with bullets and links."

PROMPTS = {
    "ai": "You are an AI research analyst. From the data, summarize today's top "
          "developments, important papers and trends." + LANG,
    "crypto": "You are a crypto research analyst. Summarize market movement, "
              "trending coins and news. Mention risks." + LANG,
    "finance": "You are a US markets research analyst. Summarize stocks, indices "
               "and Treasury yields (bonds), with a hint about the yield curve. "
               "This is research only, not financial advice." + LANG,
}
FETCHERS = {"ai": sources.fetch_ai, "crypto": sources.fetch_crypto,
            "finance": sources.fetch_finance}
FETCHERS["routine"] = routine.fetch_routine
PROMPTS["routine"] = ("You are a market analyst. You get 18 indicators in a fixed order, "
    "each with its last 10 values and trend. Write one short numbered line per indicator "
    "in the same order, then a 3-line overall read (risk-on or risk-off). Research only, "
    "not financial advice." + LANG)

class State(TypedDict):
    raw: dict
    report: str

def llm(system, content):
    m = client.chat.completions.create(
        model=MODEL, max_tokens=4000,
        messages=[{"role": "system", "content": system},
                  {"role": "user", "content": content}])
    return m.choices[0].message.content

def build_agent(topic):
    def fetch(state):
        return {"raw": FETCHERS[topic]()}
    def analyze(state):
        data = json.dumps(state["raw"], default=str)[:10000]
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
    out = AGENTS[topic].invoke({"raw": {}, "report": ""})
    return topic, out["report"]

def run_all():
    with ThreadPoolExecutor(1) as ex:
        results = dict(ex.map(run_one, FETCHERS))
    # Supervisor: teeno reports ka daily brief
    combined = "\n\n".join(f"## {t.upper()}\n{r}" for t, r in results.items())
    brief = llm("You are a supervisor. From the three reports, write a short Daily Brief: "
            "top 5 takeaways and a 'what to watch today' section. English only, markdown.", combined)
    db.save_report("brief", brief, {})
    return results

def run_topic(topic):
    if topic in FETCHERS:
        run_one(topic)
    else:
        run_all()
