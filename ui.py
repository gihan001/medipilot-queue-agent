"""Shared MediPilot layout and data display."""
import pandas as pd
import streamlit as st

PAGES = {
    "Agent Control Center": ":material/hub:",
    "AI Assistant": ":material/forum:",
    "Agent Simulation Lab": ":material/science:",
    "Patient & Queue": ":material/format_list_numbered:",
    "Doctors & Availability": ":material/medical_services:",
    "Appointments": ":material/calendar_month:",
    "Rule Base & Decision Trace": ":material/account_tree:",
    "Evaluation Lab": ":material/bar_chart:",
}


def apply_style():
    st.markdown("""
    <style>
    .block-container {max-width: 1330px; padding-top: 3rem; padding-bottom: 3rem;}
    [data-testid="stSidebar"] {border-right: 1px solid #dedbea;}
    [data-testid="stSidebar"] h1 {font-size: 1.75rem; letter-spacing: -.045em;}
    [data-testid="stSidebar"] [role="radiogroup"] {gap: .48rem;}
    [data-testid="stMetric"] {
        background: #fff; border: 1px solid #e3dfed; border-radius: 14px;
        padding: .95rem 1rem;
    }
    [data-testid="stMetricValue"] {letter-spacing: -.035em;}
    [data-testid="stVerticalBlockBorderWrapper"], [data-testid="stForm"],
    [data-testid="stDataFrame"], [data-testid="stChatMessage"] {border-radius: 14px;}
    [data-testid="stChatMessage"] {border: 1px solid #e8e4ef; background: #fff;}
    .st-key-patient_workspace :is(h1, h2, h3) {overflow-wrap: anywhere; line-height: 1.3;}
    .st-key-patient_workspace h1 {font-size: clamp(1.6rem, 4vw, 2.1rem); padding-bottom: .15rem;}
    .st-key-patient_workspace h3 {font-size: 1.22rem;}
    .st-key-patient_workspace [data-testid="stButtonGroup"] div:has(> button) {
        display: flex; flex-wrap: wrap; gap: .45rem;
    }
    .st-key-patient_workspace [data-testid="stMetricValue"] {font-size: clamp(1.1rem, 3vw, 1.45rem);}
    .st-key-patient_workspace [data-testid="stMetricValue"] > div {overflow: visible; white-space: normal;}
    .st-key-patient_identity {border-radius: 12px; background: #efecf8;}
    .st-key-patient_identity [data-testid="stText"] {color: #233552; font-weight: 650;}
    @media (max-width: 640px) {
        .stMain:has(.st-key-patient_workspace) .block-container {padding: 2.2rem 1rem 1.5rem;}
        .st-key-patient_workspace [data-testid="stHorizontalBlock"] {flex-wrap: wrap; gap: .65rem;}
        .st-key-patient_workspace [data-testid="stColumn"] {min-width: min(100%, 9rem);}
    }
    h1, h2, h3 {letter-spacing: -.035em;}
    button {border-radius: 10px !important; transition: background-color .15s, border-color .15s;}
    @media (prefers-reduced-motion: reduce) {button {transition: none;}}
    </style>
    """, unsafe_allow_html=True)


def apply_auth_style():
    st.markdown("""
    <style>
    .stApp:has(.st-key-access_shell) {background: #E8E6F2;}
    .stApp:has(.st-key-access_shell) [data-testid="stHeader"] {display: none;}
    .stMain:has(.st-key-access_shell) .block-container {
        max-width: 960px;
        padding: clamp(1rem, 5vh, 3rem) 24px 2rem;
    }
    .stMain:has(.st-key-access_footer_login) .block-container {
        display: flex;
        flex-direction: column;
        min-height: 100vh;
        min-height: 100dvh;
        padding-block: 0;
    }
    .stMain:has(.st-key-access_footer_login) .block-container > [data-testid="stVerticalBlock"] {
        justify-content: safe center;
        gap: 0;
    }
    .st-key-access_shell {
        max-width: 900px;
        margin-inline: auto;
        background: #fff;
        border: 1px solid #e1deec;
        border-radius: 18px;
        overflow: hidden;
    }
    .st-key-access_shell [data-testid="stHorizontalBlock"] {align-items: stretch;}
    .st-key-access_shell [data-testid="stColumn"] {min-width: 0;}
    .st-key-access_shell [data-testid="stColumn"]:has(.st-key-access_brand) {
        display: flex; flex-direction: column;
        justify-content: center;
        background: #243751;
    }
    .st-key-access_brand, .st-key-access_panel {padding: clamp(1.25rem, 4vw, 2.5rem);}
    .st-key-access_shell :is(h1, h2, h3, p, label, input, button) {
        font-family: "Segoe UI", Inter, sans-serif;
        letter-spacing: normal;
    }
    .st-key-access_shell :is(p, label) {font-size: 13px; line-height: 1.5;}
    .st-key-access_shell :is(input, button, button p) {font-size: 14px;}
    .st-key-access_shell h3 {
        font-size: 22px; font-weight: 600; line-height: 1.25; padding: 0;
    }
    .access-wordmark {display: flex; align-items: center; gap: .7rem;}
    .access-wordmark h1 {
        color: #fff; font-size: 26px; line-height: 1.15; font-weight: 650; padding: 0;
    }
    .access-wordmark > span {
        position: relative; width: 2.625rem; height: 2.625rem;
        background: #516781; border-radius: 50%; flex-shrink: 0;
    }
    .access-wordmark > span::before, .access-wordmark > span::after {
        content: ""; position: absolute; inset: 50% auto auto 50%;
        width: 58%; height: 3px; background: #fff; border-radius: 2px;
        transform: translate(-50%, -50%);
    }
    .access-wordmark > span::after {transform: translate(-50%, -50%) rotate(90deg);}
    .access-intro {margin-top: clamp(1.5rem, 4vw, 3rem);}
    .access-intro h2 {
        color: #fff; font-size: 30px; line-height: 1.18; font-weight: 650; padding: 0;
    }
    .access-intro .access-tagline-accent {color: #d9d0f0;}
    .st-key-access_brand p {color: #dee6f3; max-width: 28ch;}
    .access-intro p {margin: .9rem 0 .4rem;}
    .st-key-access_features [data-testid="stMarkdownContainer"] p {
        display: flex; gap: .8rem; margin: .1rem 0 1.5rem;
    }
    .st-key-access_features [data-testid="stMarkdownContainer"] p > span {
        display: inline-block; text-align: center; line-height: 2.6rem;
        width: 2.6rem; height: 2.6rem; border-radius: 10px;
        background: #40536c; color: #ded5f2; font-size: 23px;
    }
    .st-key-access_brand [data-testid="stCaptionContainer"] p {font-size: 11px; max-width: none;}
    .st-key-access_shell [data-testid="stVerticalBlock"] {gap: .75rem;}
    .st-key-access_panel .stElementContainer:has([data-testid="stButtonGroup"]),
    .st-key-access_panel [data-testid="stButtonGroup"] {
        width: 100% !important;
    }
    .st-key-access_panel [data-testid="stButtonGroup"] div:has(> button) {
        display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
        min-width: 100%; gap: .5rem;
    }
    .st-key-access_panel [data-testid="stButtonGroup"] button {
        width: 100%; min-height: 2.5rem; white-space: normal;
        background: #f6f6fa; border: 1px solid #d5d8e4; color: #243751;
    }
    .st-key-access_panel [data-testid="stButtonGroup"] button:is([aria-pressed="true"], [data-testid$="Active"]) {
        background: #ede9f8; border-color: #6553A5;
    }
    .st-key-access_panel [data-testid="stForm"] {padding: 0;}
    .st-key-access_panel [data-testid="stTextInputRootElement"] [data-baseweb="input"] {
        border-radius: 8px; background: #f8f8fb;
    }
    .st-key-access_panel button[kind="primaryFormSubmit"] {
        width: 100%; min-height: 2.625rem;
        background: #6553A5; border-color: #6553A5; color: #fff;
    }
    .st-key-access_panel button[kind="primaryFormSubmit"]:hover {background: #56458f;}
    :is(.st-key-access_footer, .st-key-access_footer_login) {align-items: center; text-align: center;}
    :is(.st-key-access_footer, .st-key-access_footer_login) [data-testid="stButton"] {
        display: flex; justify-content: center; align-items: center; gap: .3rem;
    }
    .st-key-access_footer_login .stElementContainer:has([data-testid="stButton"]) {width: 100% !important;}
    .st-key-access_footer_login [data-testid="stButton"]::before {
        content: "New to MediPilot?"; white-space: nowrap; font: 13px "Segoe UI", Inter, sans-serif; color: #5f6779;
    }
    :is(.st-key-access_footer, .st-key-access_footer_login) button {color: #6553A5; font-weight: 600; min-height: 1.8rem;}
    :is(.st-key-access_footer, .st-key-access_footer_login) [data-testid="stCaptionContainer"] p {
        font-size: 11px; text-align: center;
    }
    .st-key-access_shell:has(.st-key-patient_signup) {overflow: visible;}
    .st-key-access_shell:has(.st-key-patient_signup) [data-testid="stColumn"]:has(.st-key-access_brand) {
        justify-content: flex-start;
        border-radius: 17px 0 0 17px;
    }
    .st-key-access_panel:has(.st-key-patient_signup) h3 {margin-bottom: .5rem;}
    .st-key-patient_signup [data-testid="stForm"] [data-testid="stVerticalBlock"] {gap: .625rem;}
    .st-key-patient_signup [data-testid="stForm"] [class*="st-key-signup_field_"] {gap: .25rem;}
    .st-key-patient_signup [data-testid="stForm"] .stElementContainer:has(> [data-testid="stEmpty"]) {
        display: none;
    }
    .st-key-patient_signup [data-testid="stAlert"] p {overflow-wrap: anywhere;}
    @media (max-width: 640px) {
        .stMain:has(.st-key-access_shell) .block-container {padding-inline: 16px;}
        .stMain:has(.st-key-access_footer) .block-container {padding-block: 1rem;}
        .st-key-access_shell [data-testid="stHorizontalBlock"] {flex-direction: column;}
        .st-key-access_shell [data-testid="stColumn"] {width: 100%; flex: 0 0 auto;}
        .st-key-access_brand p {max-width: 46ch;}
        .st-key-access_shell:has(.st-key-patient_signup) [data-testid="stColumn"]:has(.st-key-access_brand) {
            border-radius: 17px 17px 0 0;
        }
        .st-key-access_shell:has(.st-key-patient_signup) .access-intro {margin-top: 1.25rem;}
        .st-key-access_shell:has(.st-key-patient_signup) .st-key-access_features [data-testid="stMarkdownContainer"] p {
            margin-bottom: .75rem;
        }
    }
    </style>
    """, unsafe_allow_html=True)


def table(items, columns=None, empty="No records to show."):
    if not items:
        st.caption(empty)
        return
    frame = pd.DataFrame(items)
    st.dataframe(frame[columns] if columns else frame, hide_index=True)


def heading(title, description):
    st.title(title)
    st.caption(description)

