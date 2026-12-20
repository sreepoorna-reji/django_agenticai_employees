import chromadb
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
import os
from pypdf import PdfReader

#initialize chromadb client
client = chromadb.PersistentClient(path="./chroma_db")


embedding_fn = DefaultEmbeddingFunction()


#get or create collection - like table in regular db
collection = client.get_or_create_collection(
    name="coolbreeze_docs",    
    embedding_function=embedding_fn,
    )

def chunk_text(text, chunk_size=500):
    #chunks is list -> chunk = [i will learn python] -i will learn python
    words = text.split()
    chunks = []
    current_chunk = []
    current_size = 0


    for word in words:
        current_chunk.append(word)  #current_chunk = [i]
        current_size +=  len(word) + 1

        if current_size >= chunk_size:
            chunks.append(" " .join(current_chunk))
            current_chunk = []
            current_size = 0

    if current_chunk:
        chunks.append(" " .join(current_chunk))

    return chunks


def load_documents():
    docs_path = "support/documents/"

    documents = []
    ids = []

    for filename in os.listdir(docs_path):  #os give the access to your filesystem of your computer
        if filename.endswith(".pdf"):
            filepath = os.path.join(docs_path, filename)
            reader = PdfReader(filepath)
            
            raw_text = ""
            for page in reader.pages:
                raw_text += page.extract_text()

            chunks = chunk_text(raw_text, chunk_size=500)

            for i, chunk in enumerate(chunks):
                documents.append(chunk)
                ids.append(f"{filename}_{i}")

    if documents:
        collection.add(documents=documents, ids=ids)

    print(f"loaded {len(documents)} chunks into ChromaDB")


def search_knowledge_base(query):
    results = collection.query(
        query_texts=[query],  #list of strings
        n_results=3   
    )
    if not results["documents"] [0]:
        return "no relevant information found"

    matched_chunks = results["documents"] [0]
    return "\n\n".join(matched_chunks)
    




