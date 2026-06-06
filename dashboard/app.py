# Hot-reload trigger comment - V6
import streamlit as st
import requests
import time
import os
import base64
from components import render_kpis, render_chapter_performance, render_live_monitor

# Page Configuration
st.set_page_config(
    page_title="CallSakhi AI Voice Tutor - Analytics",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# Load background image and convert to base64
image_path = os.path.join(os.path.dirname(__file__), "image2.jpg")
image_base64 = ""
if os.path.exists(image_path):
    with open(image_path, "rb") as f:
        image_base64 = base64.b64encode(f.read()).decode()

# Inject background image CSS
if image_base64:
    st.markdown(f'''
    <style>
    .stApp {{
        background-image: url("data:image/jpeg;base64,{image_base64}") !important;
    }}
    </style>
    ''', unsafe_allow_html=True)

# Load style.css
css_path = os.path.join(os.path.dirname(__file__), "style.css")
with open(css_path) as f:
    st.markdown(f'<style>{f.read()}</style>', unsafe_allow_html=True)

# API Base URL (Assuming FastAPI runs on 8000 locally)
API_BASE = "http://127.0.0.1:8000/api/analytics"

# Fetch Data
@st.cache_data(ttl=5) # Cache data for 5 seconds to simulate real-time without overwhelming the server
def fetch_kpis():
    try:
        return requests.get(f"{API_BASE}/kpis").json()
    except:
        return {"error": "connection failed"}

@st.cache_data(ttl=5)
def fetch_chapters():
    try:
        return requests.get(f"{API_BASE}/chapter-performance").json()
    except:
        return {"error": "connection failed"}

@st.cache_data(ttl=5)
def fetch_live():
    try:
        return requests.get(f"{API_BASE}/live-monitor").json()
    except:
        return {"error": "connection failed"}

kpis = fetch_kpis()
chapters = fetch_chapters()
live_data = fetch_live()

# TOP HERO SECTION (Overlays branding text on left and KPI cards on right)
st.markdown('<div class="hero-canvas">', unsafe_allow_html=True)

col_left, col_right = st.columns([52, 48], gap="large")

with col_left:
    # Left column is left empty to let the background image's branding text and student illustration show through clearly.
    st.write("")

with col_right:
    # Floating KPI cards on the top right
    render_kpis(kpis)

st.markdown('</div>', unsafe_allow_html=True)

# Spacing separator to push bottom panels downward below student desk and waves
st.markdown('<div class="section-spacer"></div>', unsafe_allow_html=True)

# BOTTOM SECTION (Live Monitor & Quiz Accuracy Panels)
bottom_col1, bottom_col2 = st.columns([7, 5], gap="large")

with bottom_col1:
    render_live_monitor(live_data)
    # Refresh Telemetry button below the table
    if st.button("🔄 Refresh Telemetry"):
        st.rerun()

with bottom_col2:
    render_chapter_performance(chapters)
