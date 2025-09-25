import sqlite3
from rag_retriver import RAGRetrieverWrapper

class DynamicRAGHandler:
    """Handles dynamic page navigation over RAGRetrieverWrapper"""

    def __init__(self, ddt_id: str, start_url: str = None, chroma_db_path: str = "./chroma_db"):
        self.rag = RAGRetrieverWrapper(ddt_id, chroma_db_path=chroma_db_path)

        if start_url:
            self.current_page_url = start_url
        else:
            conn = sqlite3.connect("screenshot_data.db")
            cursor = conn.cursor()
            # Fetch the first page URL from screenshot_data for this ddt_id
            cursor.execute("SELECT page_url FROM screenshot_data WHERE ddt_id = ? LIMIT 1", (ddt_id,))
            row = cursor.fetchone()
            conn.close()

            if row:
                self.current_page_url = row[0]
            else:
                raise ValueError(f"No start_url found for ddt_id={ddt_id}")

    def ask(self, question: str):
        """Ask question and dynamically navigate pages if needed"""
        while True:
            response = self.rag.ask_question(question, current_page_url=self.current_page_url)
            if not response.get("xpath") or response.get("page_url") == "":
                # 2️⃣ Retry across all pages
                response = self.rag.ask_question(question, current_page_url=None)
            next_url = response.get("page_url")
            if next_url and next_url != self.current_page_url:
                print(f"Navigating to {next_url}...")
                self.current_page_url = next_url
                continue
            break
        return response
