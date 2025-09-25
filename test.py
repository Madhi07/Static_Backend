# import sqlite3


# conn = sqlite3.connect("screenshot_data.db")
# cursor = conn.cursor()

# # List all tables
# cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
# print("Tables:", cursor.fetchall())

# # Check screenshot_data table content
# cursor.execute("SELECT * FROM screenshot_data WHERE id = ?", (148,))
# rows = cursor.fetchall()
# print("Rows in screenshot_data:", rows)

# conn.close()


import chromadb

# Connect to your persistent ChromaDB
client = chromadb.PersistentClient(path="./chroma_db")

# Pick the specific ddt_id
ddt_id = "166"   # 👈 change this to whichever you want
collection_name = f"ddt_{ddt_id}_embeddings"

# Load the collection
collection = client.get_collection(collection_name)

# Fetch stored documents + metadata
results = collection.get(include=["documents", "metadatas"])

print(f"=== Data for ddt_id {ddt_id} ===")
for doc, meta in zip(results["documents"], results["metadatas"]):
    print("Document:", doc)
    print("Metadata:", meta)
    print("-" * 50)




# query = "What is the pricing of AI agents?"
# results = collection.query(
#     query_texts=[query],
#     n_results=2
# )
# print("Query results:", results)

# for i, doc in enumerate(collection.peek()["documents"]):
#     print(f"\n--- Document {i+1} ---\n{doc[:300]}...")

# print("Metadata:", collection.peek()["metadatas"])

# import requests
# from bs4 import BeautifulSoup

# response = requests.get("https://testagent.episyche.com/product") #request library
# response.raise_for_status()
# soup = BeautifulSoup(response.text, "html.parser")
# print("output",soup)

# from playwright.sync_api import sync_playwright

# with sync_playwright() as p:
#     browser = p.chromium.launch(headless=True)
#     page = browser.new_page()
    
#     page.goto("https://testagent.episyche.com/product", timeout=60000)
#     page.wait_for_load_state("load")  # wait until the 'load' event fires
#     page.wait_for_load_state("networkidle")  # optional, wait until network is quiet
#     html = page.content()

    
#     with open("product_page.html", "w", encoding="utf-8") as f:
#         f.write(html)

#     print("✅ Full rendered HTML saved to product_page.html")
#     browser.close()
# from app import RAGRetrieverWrapper
# import json

# if __name__ == "__main__":
#     ddt_id = "148"  # Example dataset id
#     rag = RAGRetrieverWrapper(ddt_id=ddt_id)

#     user_question = "can i get your Phone number?"
#     response = rag.ask_question(user_question)

#     # ✅ Pretty-print the response
#     import pprint
#     pprint.pprint(response)

    # Or JSON format
    # print(json.dumps(response, indent=2))


