# Оформление элементов интерфейса Streamlit.
import streamlit as st

def apply_styles():

    st.markdown(
        """
        <style>

        .block-container {
            padding-top: 2rem;
            padding-bottom: 3rem;
            max-width: 1500px;
        }

        [data-testid="stSidebar"] {
            border-right: 1px solid #263449;
        }

        [data-testid="stMetric"] {
            background-color: #151F32;
            border: 1px solid #263449;
            border-radius: 14px;
            padding: 16px 14px;
            container-type: inline-size;
        }

        [data-testid="stMetricValue"] {
            font-size: clamp(14px, 15cqi, 32px) !important;
            font-weight: 700;
            color: #F1F5F9;
        }

        [data-testid="stMetricLabel"] {
            color: #94A3B8;
        }

        [data-testid="stFormSubmitButton"] button[kind="primaryFormSubmit"] {
            color: #0B1220;
        }

        .stButton > button {
            border-radius: 8px;
            font-weight: 600;
            min-height: 42px;
        }

        h1, h2, h3 {
            color: #F1F5F9;
        }

        </style>
        """,
        unsafe_allow_html=True
    )