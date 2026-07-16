from pathlib import Path
import json

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


INDEX_DIR = Path("index")
CORPUS_PATH = INDEX_DIR / "corpus.jsonl"


class LocalRetriever:
    def __init__(self, corpus_path: Path = CORPUS_PATH):
        self.records = self._load_corpus(corpus_path)
        self.texts = [r["text"] for r in self.records]

        self.vectorizer = TfidfVectorizer(
            lowercase=True,
            stop_words="english",
            max_features=50000,
        )
        self.matrix = self.vectorizer.fit_transform(self.texts)

    def _load_corpus(self, path: Path) -> list[dict]:
        records = []
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                records.append(json.loads(line))
        return records

    def search(self, query: str, k: int = 5) -> listquery_vec = self.vectorizer.transform([query])
        scores = cosine_similarity(query_vec, self.matrix).flatten()

        top_indices = scores.argsort()[::-1][:k]

        results = []
        for idx in top_indices:
            record = dict(self.records[idx])
            record["score"] = float(scores[idx])
            results.append(record)

        return results


if __name__ == "__main__":
    retriever = LocalRetriever()
    query = "How do I access Quantify Help?"
    results = retriever.search(query)

    for r in results:
        print("=" * 80)
        print(r["source_file"], r["score"])
        print(r["text"][:1000])