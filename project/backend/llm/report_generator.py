import json
from pathlib import Path
from openai import OpenAI


class ReportGenerator:
    def __init__(self, client: OpenAI, model: str):
        self.client = client
        self.model = model

        prompt_path = Path(__file__).parent / "prompts" / "financial_report.txt"
        self.system_prompt = prompt_path.read_text(encoding="utf-8")

    @staticmethod
    def calculate_price_statistics(prices: list[dict]) -> dict | None:
        """
        Calculates stock price statistics for the requested interval.

        Args:
            prices (list[dict]): Historical stock price observations.

        Returns:
            dict | None: Calculated price statistics, or None if no
                price observations are available.
        """

        if not prices:
            return None

        prices = sorted(prices, key=lambda observation: observation["date"])

        first = prices[0]
        last = prices[-1]

        start_price = first["closing_price"]
        end_price = last["closing_price"]

        price_change = None
        percentage_change = None

        if len(prices) > 1:
            price_change = end_price - start_price

            if start_price != 0:
                percentage_change = (price_change / start_price) * 100

        highest = max(prices, key=lambda observation: observation["high_price"])
        lowest = min(prices, key=lambda observation: observation["low_price"])

        daily_returns = []

        for previous, current in zip(prices, prices[1:]):

            previous_close = previous["closing_price"]
            current_close = current["closing_price"]

            if previous_close == 0:
                continue

            daily_return = ((current_close - previous_close) / previous_close) * 100

            daily_returns.append({
                "date": current["date"],
                "percentage_change": round(daily_return, 2)
            })

        gains = [observation for observation in daily_returns if observation["percentage_change"] > 0]
        losses = [observation for observation in daily_returns if observation["percentage_change"] < 0]

        return {
            "currency": first["currency"],
            "trading_days": len(prices),
            "first_trading_date": first["date"],
            "last_trading_date": last["date"],
            "starting_close": round(start_price, 2),
            "ending_close": round(end_price, 2),
            "absolute_change": round(price_change, 2) if price_change is not None else None,
            "percentage_change": round(percentage_change, 2) if percentage_change is not None else None,
            "highest_price": round(highest["high_price"], 2),
            "highest_price_date": highest["date"],
            "lowest_price": round(lowest["low_price"], 2),
            "lowest_price_date": lowest["date"],
            "largest_daily_gain": max(gains, key=lambda observation: observation["percentage_change"]) if gains else None,
            "largest_daily_loss": min(losses, key=lambda observation: observation["percentage_change"]) if losses else None
        }

    @staticmethod
    def prepare_news(news: list[dict]) -> list[dict]:
        """
        Consolidates duplicate articles and assigns source references.

        Args:
            news (list[dict]): News articles and their extracted passages.

        Returns:
            list[dict]: Consolidated news evidence with source identifiers.
        """

        articles = {}
        seen_passages = {}

        news = sorted(news, key=lambda article: (article["datePublished"], article["url"]))

        for article in news:

            published = article["datePublished"][:10]
            content_hash = article.get("content_hash") or article["url"]

            # Preserve articles published on different dates.
            key = (published, content_hash)

            if key not in articles:

                articles[key] = {
                    "headline": article["headline"],
                    "datePublished": published,
                    "url": article["url"],
                    "source_urls": [],
                    "passages": []
                }

                seen_passages[key] = set()

            if article["url"] not in articles[key]["source_urls"]:
                articles[key]["source_urls"].append(article["url"])

            for passage in article["passages"]:

                normalized = " ".join(passage.split())

                if not normalized or normalized in seen_passages[key]:
                    continue

                articles[key]["passages"].append(passage)
                seen_passages[key].add(normalized)

        prepared_news = []

        for index, article in enumerate(articles.values(), start=1):
            prepared_news.append({
                "source_id": f"N{index}",
                **article
            })

        return prepared_news

    def generate_report(self, report_data: dict) -> dict:
        """
        Generates a financial report using historical stock prices
        and relevant news passages.

        Args:
            report_data (dict): Company information, analysis interval,
                historical prices and relevant news.

        Returns:
            dict: Prepared financial evidence and the generated report.

        Raises:
            ValueError: If no financial evidence is available or the
                language model returns an empty response.
        """

        prices = sorted(report_data["prices"], key=lambda observation: observation["date"])
        news = self.prepare_news(report_data["news"])

        if not prices and not news:
            raise ValueError("No financial evidence available for the requested interval.")

        price_statistics = self.calculate_price_statistics(prices)

        prepared_data = {
            "company": report_data["company"],
            "ticker": report_data["ticker"],
            "start_date": report_data["start_date"],
            "end_date": report_data["end_date"],
            "prices": prices,
            "price_statistics": price_statistics,
            "news": news,
            "news_statistics": {
                "retrieved_articles": len(report_data["news"]),
                "unique_articles": len(news),
                "consolidated_duplicates": len(report_data["news"]) - len(news)
            }
        }

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": self.system_prompt
                },
                {
                    "role": "user",
                    "content": json.dumps(prepared_data, ensure_ascii=False, allow_nan=False)
                }
            ]
        )

        summary = response.choices[0].message.content

        if not summary or not summary.strip():
            raise ValueError("The language model returned an empty report.")

        return {
            **prepared_data,
            "summary": summary
        }