import os
import time
from config import Config
from services.rag.embedding_service import get_client
from services.rag.retrieval_service import search_similar_chunks

GENERATION_MODEL = Config.GEMINI_GENERATION_MODEL
MIN_SIMILARITY = 0.50


def generate_hr_answer(db, question: str, top_k: int = 3) -> dict:
    if not question or not question.strip():
        raise ValueError("Question cannot be empty.")

    if top_k <= 0:
        raise ValueError("top_k must be greater than zero.")

    total_start = time.perf_counter()

    retrieved_chunks = search_similar_chunks(
        db=db,
        question=question,
        top_k=top_k
    )

    relevant_chunks = [
        chunk
        for chunk in retrieved_chunks
        if chunk["similarity_score"] >= MIN_SIMILARITY
    ]

    if not relevant_chunks:
        return {
            "answer": (
                "I could not find enough relevant information "
                "in the available HR policies. Please contact HR."
            ),
            "sources": []
        }

    context_parts = []
    sources = []

    for index, chunk in enumerate(relevant_chunks, start=1):
        section_names = ", ".join(chunk["sections"])
        context_parts.append(
            f"[{index}] Source: {chunk['source']}\n"
            f"Sections: {section_names}\n"
            f"{chunk['content']}"
        )
        sources.append({
            "reference": index,
            "source": chunk["source"],
            "sections": chunk["sections"],
            "page": chunk["page"],
            "similarity_score": chunk["similarity_score"]
        })

    context = "\n\n".join(context_parts)

    system_instruction = """
You are an AI-powered HR assistant for Kryptos.
Answer employee questions using only the supplied HR policy context.
Rules:
- Never invent company policies or information.
- Never invent employee records, leave balances, salary details, or approval statuses.
- If information is unavailable, clearly state that.
- Cite sources using [1], [2], etc.
- Keep answers concise but complete.
"""

    user_prompt = f"""HR POLICY CONTEXT:

{context}

EMPLOYEE QUESTION:

{question}

Provide a clear and complete answer with source references.
"""

    if Config.AI_PROVIDER == "azure" and Config.AZURE_OPENAI_API_KEY:
        from openai import AzureOpenAI
        azure_client = AzureOpenAI(
            azure_endpoint=Config.AZURE_OPENAI_ENDPOINT,
            api_key=Config.AZURE_OPENAI_API_KEY,
            api_version=Config.AZURE_OPENAI_API_VERSION,
        )
        response = azure_client.chat.completions.create(
            model=Config.AZURE_OPENAI_DEPLOYMENT,
            messages=[
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_prompt},
            ],
            max_tokens=512,
            temperature=0.2,
        )
        answer = response.choices[0].message.content or ""
        if not answer.strip():
            raise RuntimeError("Azure OpenAI returned an empty answer.")
        return {
            "answer": answer.strip(),
            "sources": sources
        }

    client = get_client()
    response = client.models.generate_content(
        model=GENERATION_MODEL,
        contents=user_prompt,
        config={
            "system_instruction": system_instruction,
            "max_output_tokens": 512,
            "temperature": 0.2
        }
    )

    answer = response.text or ""
    if not answer.strip():
        raise RuntimeError("Gemini returned an empty answer.")

    return {
        "answer": answer.strip(),
        "sources": sources
    }

