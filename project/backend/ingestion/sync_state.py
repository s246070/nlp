import json
from pathlib import Path


class SyncState:
    def __init__(self, filepath: str | Path):
        self.filepath = Path(filepath)
        self.state = {}

        if self.filepath.exists():
            self.load()

    def is_processed(self, ticker: str, article_id: str) -> bool:
        """
        Checks whether an article has already been processed.

        Args:
            ticker (str): The stock ticker associated with the article.
            article_id (str): The unique article identifier.

        Returns:
            bool: True if the article has already been processed.
        """

        return article_id in self.state.get(ticker, {})

    def mark_processed(self, ticker: str, article_id: str, status: str) -> None:
        """
        Records the processing status of an article.

        Args:
            ticker (str): The stock ticker associated with the article.
            article_id (str): The unique article identifier.
            status (str): The outcome of processing the article.
        """

        if ticker not in self.state:
            self.state[ticker] = {}

        self.state[ticker][article_id] = status

    def get_status(self, ticker: str, article_id: str) -> str | None:
        """
        Retrieves the processing status of an article.

        Args:
            ticker (str): The stock ticker associated with the article.
            article_id (str): The unique article identifier.

        Returns:
            str | None: The processing status, or None if unprocessed.
        """

        return self.state.get(ticker, {}).get(article_id)

    def save(self) -> None:
        """
        Saves the synchronization state to a JSON file.
        """

        self.filepath.parent.mkdir(parents=True, exist_ok=True)

        temporary_path = self.filepath.with_suffix(".tmp")

        with temporary_path.open("w", encoding="utf-8") as file:
            json.dump(self.state, file, indent=4)

        temporary_path.replace(self.filepath)

    def load(self) -> None:
        """
        Loads the synchronization state from a JSON file.
        """

        with self.filepath.open("r", encoding="utf-8") as file:
            self.state = json.load(file)