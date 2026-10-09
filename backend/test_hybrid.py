import asyncio
import re
from sqlalchemy import text
from app.core.database import AsyncSessionLocal

def build_tsquery_term(query_text: str) -> str:
    # Extract alphanumeric words > 2 chars, filter out common filler words
    stopwords = {"the", "and", "from", "for", "with", "this", "that", "what", "where", "which", "how", "all", "are", "can", "you", "tell", "give", "want"}
    words = re.findall(r"\b[a-zA-Z0-9_-]+\b", query_text.lower())
    filtered = [w for w in words if w not in stopwords and len(w) > 1]
    if not filtered:
        return ""
    # Join with | (OR) to get high recall, or & (AND) for tight groups
    return " | ".join(filtered[:8])

async def test_search():
    query = "I want the all the syllabus from unit 1 from course Generative AI models and Applications"
    ts_term = build_tsquery_term(query)
    print("Extracted ts_term:", ts_term)

    async with AsyncSessionLocal() as db:
        sql = text("""
            SELECT d.filename, c.id, ts_rank_cd(to_tsvector('english', c.content), to_tsquery('english', :q)) as rank, c.content
            FROM document_chunks c
            JOIN documents d ON c.document_id = d.id
            WHERE to_tsvector('english', c.content) @@ to_tsquery('english', :q)
            ORDER BY rank DESC
            LIMIT 5
        """)
        res = await db.execute(sql, {"q": ts_term})
        rows = res.all()
        print(f"Found {len(rows)} keyword matches:")
        for r in rows:
            print(f"- {r[0]} (rank: {r[2]:.4f}): {r[3][:100]}...")

if __name__ == "__main__":
    asyncio.run(test_search())
