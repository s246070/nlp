import os
from datetime import date, timedelta
from urllib.parse import urlsplit

import pandas as pd
import requests
import streamlit as st
import altair as alt

API_URL = os.getenv("STOCK_API_URL", "http://127.0.0.1:8000").rstrip("/")
PROJECT_START = date(2026, 9, 1)

STOCKS = {
    "Vestas": "VWS.CO",
    "Maersk": "MAERSK-B.CO",
    "Siemens Energy": "ENR.DE"
}


def fetch_report(ticker: str, start_date: date, end_date: date) -> dict:
    """Requests a financial report from the FastAPI backend."""
    response = requests.get(
        f"{API_URL}/api/v1/reports/{ticker}",
        params={"start_date": start_date.isoformat(), "end_date": end_date.isoformat()},
        timeout=(5, 600)
    )

    if not response.ok:
        try:
            detail = response.json().get("detail", response.reason)
        except ValueError:
            detail = response.reason

        raise RuntimeError(f"HTTP {response.status_code}: {detail}")

    return response.json()

def update_graph() -> dict:
    """Updates the knowledge graph through the FastAPI backend."""

    response = requests.post(
        f"{API_URL}/api/v1/update",
        params={"backfill": False},
        timeout=(5, 1800)
    )

    response.raise_for_status()

    return response.json()


def display_report(report: dict):
    """Displays historical prices, financial analysis and supporting sources."""
    st.header(f"{report['company']} ({report['ticker']})")
    st.caption(f"Requested interval: {report['start_date']} to {report['end_date']}")

    statistics = report["price_statistics"]
    prices = report["prices"]

    if statistics and prices:
        currency = statistics["currency"]
        change = statistics["percentage_change"]

        first, last, performance, observations = st.columns(4)

        first.metric("Starting close", f"{statistics['starting_close']:,.2f} {currency}")
        last.metric("Ending close", f"{statistics['ending_close']:,.2f} {currency}")
        performance.metric("Price change", f"{change:+.2f}%" if change is not None else "N/A")
        observations.metric("Trading observations", statistics["trading_days"])

        st.caption(
            f"Available price data: {statistics['first_trading_date']} to "
            f"{statistics['last_trading_date']}. Unadjusted closing prices; dividends excluded."
        )

        st.subheader("Historical stock prices")

        price_data = pd.DataFrame(prices)
        price_data["date"] = pd.to_datetime(price_data["date"])
        price_data = price_data.sort_values("date").set_index("date")
        chart = alt.Chart(price_data.reset_index()).mark_line(
            point=True,
            strokeWidth=2
        ).encode(
            x=alt.X("date:T", title="Date"),
            y=alt.Y(
                "closing_price:Q",
                title=f"Closing price ({currency})",
                scale=alt.Scale(zero=False)
            ),
            tooltip=[
                alt.Tooltip("date:T", title="Date", format="%d %b %Y"),
                alt.Tooltip("closing_price:Q", title=f"Closing price ({currency})", format=",.2f")
            ]
        ).properties(height=300).interactive()

        st.altair_chart(chart, use_container_width=True)

        if len(price_data) == 1:
            st.caption("Only one trading observation is available; no period return can be calculated.")

        with st.expander("Daily price observations"):
            st.dataframe(price_data.reset_index(), hide_index=True)

    else:
        st.info("No stock price observations are available for this interval.")

    st.divider()

    st.caption(f"{len(report['news'])} retrieved news records")
    st.markdown(report["summary"])

    st.divider()
    st.subheader("Supporting sources")

    if not report["news"]:
        st.info("No relevant news was retrieved for this interval.")

    for article in report["news"]:
        label = f"[{article['source_id']}] {article['datePublished']} - {article['headline']}"

        with st.expander(label):
            for url in article.get("source_urls") or [article["url"]]:
                if urlsplit(url).scheme in {"http", "https"} and urlsplit(url).netloc:
                    st.link_button("Open original article", url)

            for passage in article["passages"]:
                st.text(passage)

    st.download_button(
        "Download report (Markdown)",
        data=report["summary"],
        file_name=f"{report['ticker']}_{report['start_date']}_{report['end_date']}.md",
        mime="text/markdown"
    )


def main():
    """Runs the Streamlit frontend."""
    st.set_page_config(page_title="Stock Analyzer", page_icon="📈", layout="wide")

    st.title("Stock Analyzer")
    st.caption("Knowledge graph-grounded financial reports")

    today = date.today()
    default_start = max(PROJECT_START, today - timedelta(days=7))

    with st.sidebar:
        st.header("Report settings")

        with st.form("report_settings"):
            company = st.selectbox("Company", list(STOCKS))
            start_date = st.date_input("Start date", value=default_start, min_value=PROJECT_START, max_value=today)
            end_date = st.date_input("End date", value=today, min_value=PROJECT_START, max_value=today)
            submitted = st.form_submit_button("Generate report", type="primary")


        
        st.caption("Reports use the available historical knowledge graph. Generation may take some time.")

        st.divider()
        st.header("Knowledge graph")

        st.caption("Retrieve the latest stock prices and financial news.")

        if st.button("Update knowledge graph", use_container_width=True):

            try:
                with st.spinner("Updating knowledge graph..."):
                    result = update_graph()

                status = result["status"]

                if status == "completed":
                    st.success("Knowledge graph updated successfully.")

                elif status == "partial":
                    st.warning("Graph updated, but some data could not be retrieved or processed.")

                else:
                    st.error("Knowledge graph update failed.")

                st.metric("Total RDF triples", result["triples"])

                with st.expander("Update details"):
                    st.json(result)

            except requests.exceptions.Timeout:
                st.error("Update timed out. The backend may still be processing.")

            except requests.exceptions.RequestException as error:
                st.error(f"Graph update failed: {error}")

    if submitted:
        st.session_state.pop("report", None)

        if start_date > end_date:
            st.error("Start date must precede or equal end date.")

        else:
            try:
                with st.spinner("Retrieving evidence and generating the financial report..."):
                    st.session_state["report"] = fetch_report(STOCKS[company], start_date, end_date)

            except requests.exceptions.Timeout:
                st.error("The report request timed out. The backend may still be processing it.")

            except requests.exceptions.ConnectionError:
                st.error("Could not connect to FastAPI. Make sure the backend is running.")

            except (requests.exceptions.RequestException, RuntimeError, ValueError) as error:
                st.error(f"Report generation failed: {error}")

    if "report" in st.session_state:
        display_report(st.session_state["report"])
    else:
        st.info("Select a company and date interval, then generate a financial report.")

    st.caption("AI-generated analysis based on incomplete historical evidence. Not investment advice.")


if __name__ == "__main__":
    main()
