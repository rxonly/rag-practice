import glob, hashlib, io, os, sys
import psycopg2, requests
from minio import Minio

OLLAMA = "http://localhost:11434/api/embeddings"
MODEL = "nomic-embed-text"
DB = dict(host="127.0.0.1", port=5433, user="rag", password="rag", dbname="rag")


def embed(text):
    r = requests.post(OLLAMA, json={"model": MODEL, "prompt": text}, timeout=60)
    r.raise_for_status()
    return "[" + ",".join(map(str, r.json()["embedding"])) + "]"


def chunk(text, size=200, overlap=40):
    words = text.split()
    step = size - overlap
    return [" ".join(words[i:i + size]) for i in range(0, max(len(words), 1), step)]


def ingest():
    s3 = Minio("localhost:9000", "minioadmin", "minioadmin", secure=False)
    if not s3.bucket_exists("raw-docs"):
        s3.make_bucket("raw-docs")
    conn = psycopg2.connect(**DB)
    cur = conn.cursor()
    for path in glob.glob("docs/*.md"):
        raw = open(path, "rb").read()
        doc_id, sha = os.path.basename(path), hashlib.sha256(raw).hexdigest()
        cur.execute("SELECT sha256 FROM documents WHERE doc_id=%s", (doc_id,))
        row = cur.fetchone()
        if row and row[0] == sha:
            print("без изменений:", doc_id)
            continue
        s3.put_object("raw-docs", doc_id, io.BytesIO(raw), len(raw))
        cur.execute("DELETE FROM documents WHERE doc_id=%s", (doc_id,))
        cur.execute("INSERT INTO documents(doc_id,title,sha256) VALUES (%s,%s,%s)", (doc_id, doc_id, sha))
        for n, c in enumerate(chunk(raw.decode("utf-8"))):
            cur.execute("INSERT INTO chunks(doc_id,chunk_no,content,embedding) VALUES (%s,%s,%s,%s)",
                        (doc_id, n, c, embed(c)))
        print("загружен:", doc_id)
    conn.commit()


HYBRID_SQL = """
WITH v AS (SELECT chunk_id, row_number() OVER (ORDER BY embedding <=> %(q)s::vector) AS r
           FROM chunks ORDER BY embedding <=> %(q)s::vector LIMIT 20),
     f AS (SELECT chunk_id, row_number() OVER (ORDER BY ts_rank(tsv, plainto_tsquery('russian', %(t)s)) DESC) AS r
           FROM chunks WHERE tsv @@ plainto_tsquery('russian', %(t)s) LIMIT 20)
SELECT c.doc_id, c.content,
       COALESCE(1.0/(60+v.r),0) + COALESCE(1.0/(60+f.r),0) AS rrf
FROM chunks c LEFT JOIN v USING (chunk_id) LEFT JOIN f USING (chunk_id)
WHERE v.chunk_id IS NOT NULL OR f.chunk_id IS NOT NULL
ORDER BY rrf DESC LIMIT 5;
"""


def search(question):
    cur = psycopg2.connect(**DB).cursor()
    cur.execute(HYBRID_SQL, {"q": embed(question), "t": question})
    for doc, content, score in cur.fetchall():
        print(f"[{score:.4f}] {doc}: {content[:120]}...")


if __name__ == "__main__":
    ingest() if sys.argv[1] == "ingest" else search(" ".join(sys.argv[2:]))
