import json
import re

from fastapi import HTTPException

from backend import config
from backend.ai.client import embedding_space, vector_literal
from backend.ai.evidence import EXTRACTION_RULES, INSTRUCTION, EvidenceModel, sanitized


def index_document(db, org_id, document_id, pages, trace):
    clean, flagged = sanitized(pages)
    if flagged:
        raise HTTPException(422, "Knowledge documents with instruction-like content require editing before indexing")
    chunks = [(page_no, start // 950 + 1, page[start:start + 1150].strip())
              for page_no, page in enumerate(clean, 1) for start in range(0, len(page), 950)
              if page[start:start + 1150].strip()]
    vectors = trace.embeddings([body for _, _, body in chunks])
    with db.cursor() as cursor:
        cursor.executemany(
            """insert into policy_chunks(org_id,document_id,page,part,body,embedding,embedding_space)
               values(%s,%s,%s,%s,%s,%s::vector,%s)""",
            [(org_id, document_id, page, part, body, vector_literal(vector), embedding_space())
             for (page, part, body), vector in zip(chunks, vectors, strict=True)],
        )
    db.execute("update documents set extraction_status='indexed' where id=%s", (document_id,))
    return len(chunks)


def search_policies(db, org_id, question, trace, limit=5, *, keyword_query=None, kinds=None):
    vector = trace.embeddings([question])[0]
    rows = db.execute(
        """with query as (select %s::vector as embedding, websearch_to_tsquery('english',%s) as terms),
           candidates as (
             select d.id as document_id,d.title,d.kind,c.page,c.part,c.body,
                    case when c.embedding_space=%s then 1-(c.embedding <=> q.embedding) else 0 end as similarity,
                    ts_rank(c.fts,q.terms) as keyword
             from policy_chunks c join documents d on (d.org_id,d.id)=(c.org_id,c.document_id)
             cross join query q where c.org_id=%s and (%s::text[] is null or d.kind=any(%s))
           )
           select *,similarity + least(keyword*3,0.7) as score from candidates
           where similarity>0.24 or keyword>0.001 order by score desc,document_id,page,part limit %s""",
        (vector_literal(vector), keyword_query or question, embedding_space(), org_id, kinds, kinds, limit),
    ).fetchall()
    return [{"ref": index, "document_id": str(row["document_id"]), "title": row["title"], "kind": row["kind"],
             "page": row["page"], "part": row["part"], "excerpt": row["body"]}
            for index, row in enumerate(rows, 1)]


class Citation(EvidenceModel):
    ref: int
    excerpt: str


class CitationAnswer(EvidenceModel):
    evidence: list[Citation]


def resolve_citation(item, allowed):
    source = allowed.get(item.ref)
    if source and 12 <= len(item.excerpt) <= 700 and item.excerpt in source["excerpt"] and not INSTRUCTION.search(item.excerpt):
        return {**source, "excerpt": item.excerpt}
    return None


def cited_answer(question, sources, trace):
    if not sources:
        return {"answer": "I could not find relevant evidence in your organization’s knowledge base.", "citations": []}
    if config.LIVE:
        passages = [{"ref": source["ref"], "excerpt": source["excerpt"]} for source in sources]
        model = trace.structured(
            "cited_answer", EXTRACTION_RULES + " Select up to four excerpts that directly answer the question. "
            "Each excerpt must be a literal contiguous substring. Return an empty array when unsupported.",
            json.dumps({"question": question, "passages": passages}), CitationAnswer,
        )
        allowed = {source["ref"]: source for source in sources}
        citations = [passage for item in model.evidence[:4] if (passage := resolve_citation(item, allowed))]
    else:
        terms = set(re.findall(r"[a-z]{4,}", question.lower()))
        citations = [source for source in sources[:3]
                     if terms.intersection(re.findall(r"[a-z]{4,}", source["excerpt"].lower()))]
    if not citations:
        return {"answer": "I could not locate a cited answer for this question.", "citations": []}
    return {"answer": "\n\n".join(f"{item['excerpt']} [{item['ref']}]" for item in citations), "citations": citations}
