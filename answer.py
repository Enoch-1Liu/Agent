import os
from dotenv import load_dotenv
from openai import OpenAI

from retrieve import LocalRetriever


load_dotenv()

MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))


SYSTEM_PROMPT = """
You are a small expert assistant for company proprietary software documentation.

Rules:
1. Answer only using the provided documentation context.
2. If the context does not contain the answer, say:
   "I do not see that in the indexed documentation."
3. Do not invent steps.
4. Cite the source file names used.
5. Be concise but practical.
6. If the user asks for risky or system-changing actions, recommend human confirmation.
"""


def build_context(results: list[dict]) -> str:
    blocks = []

    for i, r in enumerate(results, start=1):
        blocks.append(
            f"[Source {i}]\n"
            f"File: {r['source_file']}\n"
            f"Chunk: {r['chunk_index']}\n"
            f"Text:\n{r['text']}\n"
        )

    return "\n\n".join(blocks)


def answer_question(question: str, k: int = 6) -> str:
    retriever = LocalRetriever()
    results = retriever.search(question, k=k)
    context = build_context(results)

    user_prompt = f"""
Question:
{question}

Documentation context:
{context}
"""

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.1,
    )

    return response.choices[0].message.content


if __name__ == "__main__":
    while True:
        question = input("\nAsk a Quantify question, or type 'exit': ")
        if question.lower().strip() == "exit":
            break

        print()
        print(answer_question(question))