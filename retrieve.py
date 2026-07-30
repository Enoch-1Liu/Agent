from pathlib import Path
import json

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


INDEX_DIR = Path("index")
CORPUS_PATH = INDEX_DIR / "corpus.jsonl"


class LocalRetriever:
    def __init__(self, corpus_path=CORPUS_PATH):
        """
        Load the indexed document chunks and build a TF-IDF search matrix.
        """
        self.corpus_path = Path(corpus_path)
        self.records = self._load_corpus(self.corpus_path)

        self.texts = []
        for record in self.records:
            self.texts.append(record["text"])

        self.vectorizer = TfidfVectorizer(
            lowercase=True,
            stop_words="english",
            max_features=50000,
        )

        self.matrix = self.vectorizer.fit_transform(self.texts)

    def _load_corpus(self, path):
        """
        Load records from index/corpus.jsonl.

        Each line in corpus.jsonl should be a JSON object like:
        {
            "chunk_id": "...",
            "source_file": "...",
            "chunk_index": 0,
            "text": "..."
        }
        """
        if not path.exists():
            raise FileNotFoundError(
                f"Corpus file not found: {path}. Run `python ingest.py` first."
            )

        records = []

        with path.open("r", encoding="utf-8") as file:
            for line in file:
                line = line.strip()

                if not line:
                    continue

                record = json.loads(line)

                if "text" not in record:
                    raise ValueError(f"Corpus record is missing a 'text' field: {record}")

                records.append(record)

        if not records:
            raise ValueError(f"No records found in corpus file: {path}")

        return records

    def search(self, query, k=5):
        """
        Search the indexed documentation and return the top k matching chunks.
        """
        if not query or not query.strip():
            raise ValueError("Search query cannot be empty.")

        query_vec = self.vectorizer.transform([query])
        scores = cosine_similarity(query_vec, self.matrix).flatten()

        top_indices = scores.argsort()[::-1][:k]

        results = []

        for idx in top_indices:
            record = dict(self.records[idx])
            record["score"] = float(scores[idx])
            results.append(record)

        return results


def print_results(results):
    """
    Pretty-print retrieval results in the terminal.
    """
    for result in results:
        print("=" * 80)
        print(f"Source: {result.get('source_file', 'Unknown source')}")
        print(f"Chunk: {result.get('chunk_index', 'Unknown chunk')}")
        print(f"Score: {result.get('score', 0):.4f}")
        print()
        print(result.get("text", "")[:1000])
        print()


if __name__ == "__main__":
    retriever = LocalRetriever()

    query = "How do I access Quantify Help?"
    results = retriever.search(query, k=5)

    print_results(results)