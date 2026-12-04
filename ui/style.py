"""A little CSS for a soft look: rounded cards and light shadows."""
import streamlit as st

CSS = """
<style>
[data-testid="stSidebar"] { border-right: 1px solid #E3E8F4; }
[data-testid="stMetric"] {
    background: #FFFFFF; border: 1px solid #E3E8F4; border-radius: 14px;
    padding: 14px 18px; box-shadow: 0 1px 4px rgba(27, 37, 64, 0.06);
}
[data-testid="stVerticalBlockBorderWrapper"] { border-radius: 14px; }
.stButton > button, .stDownloadButton > button { border-radius: 10px; }
h1, h2, h3 { letter-spacing: -0.01em; }
</style>
"""


def apply() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
