"""A few layout rules. Colors and fonts live in .streamlit/config.toml."""
import streamlit as st

CSS = """
<style>
[data-testid="stMainBlockContainer"] { max-width: 1040px; padding-top: 3.5rem; }
h1 { font-size: 1.75rem; }
h2 { font-size: 1.25rem; }
h3 { font-size: 1.05rem; }
[data-testid="stMetric"], [data-testid="stForm"], [data-testid="stExpander"] details {
    background: #FFFFFF;
}
[data-testid="stMetric"] { padding: 0.9rem 1.1rem; border-radius: 0.5rem; }
</style>
"""


def apply() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
