import os, json
from datetime import date
from dotenv import load_dotenv
load_dotenv()
import pandas as pd
import requests, streamlit as st
import db

API = os.getenv("API_URL")  # sirf apne laptop par (.env me), cloud par nahi
st.set_page_config(page_title="Research Dashboard", layout="wide")

def secret(name):
    v = os.getenv(name)
    if v:
        return v
    try:
        return st.secrets.get(name)
    except Exception:
        return None

PW = secret("APP_PASSWORD")
if PW and not st.session_state.get("ok"):
    if st.text_input("Password", type="password") == PW:
        st.session_state["ok"] = True
        st.rerun()
    st.stop()

st.title("📊 Daily Research Dashboard")
day = st.sidebar.date_input("Date", date.today()).isoformat()
if API:  # run buttons sirf local backend ke saath
    if st.sidebar.button("▶ Run all agents"):
        requests.post(f"{API}/run", params={"topic": "all"})
        st.sidebar.success("Started. Kuch minute baad refresh karo.")
    if st.sidebar.button("▶ Run Market Routine only"):
        requests.post(f"{API}/run", params={"topic": "routine"})
        st.sidebar.success("Started. 1-2 minute baad refresh karo.")
if st.sidebar.button("🔄 Refresh"):
    st.rerun()

def get(topic):
    r = db.get_report(topic, day)
    return r, (json.loads(r["raw"] or "{}") if r else {})

def show_routine(r, raw):
    rows = raw.get("rows", [])
    table = []
    for i, x in enumerate(rows, 1):
        if "error" in x:
            table.append({"#": i, "Name": x["name"], "Latest": "—", "1d": "—",
                          "10d": "—", "Trend": "⚠️ " + x["error"], "Last 10 days": []})
        else:
            table.append({"#": i, "Name": x["name"], "Latest": x["latest"],
                          "1d": x["d1"], "10d": x["d10"], "Trend": x["trend"],
                          "Last 10 days": x["values"]})
    st.dataframe(pd.DataFrame(table), hide_index=True, use_container_width=True,
                 column_config={"Last 10 days": st.column_config.LineChartColumn("Last 10 days")})
    st.markdown(r["report"])
    with st.expander("Pichle 10 din ki prices (tafseel)"):
        for x in rows:
            if "error" in x:
                continue
            st.markdown(f"**{x['name']}**")
            st.dataframe(pd.DataFrame({"Date": x["days"], "Value": x["values"]}),
                         hide_index=True, use_container_width=True)

tabs = st.tabs(["Market Routine", "Daily Brief", "AI", "Crypto", "Finance"])
for tab, topic in zip(tabs, ["routine", "brief", "ai", "crypto", "finance"]):
    with tab:
        try:
            r, raw = get(topic)
        except Exception as e:
            st.error(f"Database nahi mili: {e}")
            continue
        if not r:
            st.info("Is din ki report nahi mili.")
            continue
        st.caption(f"Updated: {r['created_at']}")
        if topic == "routine":
            show_routine(r, raw)
        else:
            st.markdown(r["report"])
            if raw:
                with st.expander("Raw data"):
                    st.json(raw)
