import os
import sqlite3
from typing import List, Dict, Any
from dotenv import load_dotenv
from openai import OpenAI
import chromadb
from chromadb.config import Settings

load_dotenv()

# Define SQLite DB path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SQLITE_DB_PATH = os.path.join(BASE_DIR, "screenshot_data.db")


class DataProcessorWrapper:
    """Handles data storage, chunking, embedding, and metadata processing"""

    def __init__(self, ddt_id: str, chroma_db_path: str = "./chroma_db", sqlite_db: str = None):
        self.ddt_id = ddt_id
        self.chroma_db_path = chroma_db_path
        self.sqlite_db = sqlite_db or SQLITE_DB_PATH
        self.collection_name = f"ddt_{ddt_id}_embeddings"
        self.embeddings_model = "text-embedding-3-small"

        # Initialize OpenAI client
        self.client = OpenAI()

        # Initialize ChromaDB client
        # self.chroma_client = chromadb.PersistentClient(
        #     path=self.chroma_db_path,
        #     settings=Settings(
        #         chroma_db_impl="duckdb+parquet",
        #         persist_directory=self.chroma_db_path
        #     )
        # )

        self.chroma_client = chromadb.PersistentClient(path=self.chroma_db_path)


        # Ensure tables exist
        self.create_sqlite_table()
        # Ensure metadata exists for this ddt_id
        self.insert_metadata_if_missing()


    @staticmethod
    def ensure_db(sqlite_db: str = None):
        """Ensure global SQLite tables exist"""
        sqlite_db = sqlite_db or SQLITE_DB_PATH
        conn = sqlite3.connect(sqlite_db)
        cursor = conn.cursor()

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS screenshot_data (
                id TEXT PRIMARY KEY,
                ddt_id TEXT,
                page_url TEXT,
                html_extracted_text TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS ddt_metadata (
                ddt_id TEXT PRIMARY KEY,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                description TEXT
            )
        ''')

        conn.commit()
        conn.close()

    def create_sqlite_table(self):
        """Create SQLite tables for storing HTML and metadata"""
        conn = sqlite3.connect(self.sqlite_db)
        cursor = conn.cursor()

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS screenshot_data (
                id TEXT PRIMARY KEY,
                ddt_id TEXT,
                page_url TEXT,
                html_extracted_text TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS ddt_metadata (
                ddt_id TEXT PRIMARY KEY,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                description TEXT
            )
        ''')

        conn.commit()
        conn.close()

    def insert_metadata_if_missing(self, description: str = None):
        """Insert metadata row for this ddt_id if not present"""
        conn = sqlite3.connect(self.sqlite_db)
        cursor = conn.cursor()

        cursor.execute("SELECT ddt_id FROM ddt_metadata WHERE ddt_id = ?", (self.ddt_id,))
        exists = cursor.fetchone()

        if not exists:
            cursor.execute(
                "INSERT INTO ddt_metadata (ddt_id, description) VALUES (?, ?)",
                (self.ddt_id, description or f"Metadata for DDT {self.ddt_id}")
            )
            conn.commit()
            print(f"✅ Metadata created for ddt_id={self.ddt_id}")

        conn.close()

    def write_to_sqlite(self, data: Dict[str, Any]):
        """Write extracted data to SQLite database"""
        conn = sqlite3.connect(self.sqlite_db)
        cursor = conn.cursor()
        values = (
            str(data['id']),
            str(data['ddt_id']),
            str(data['page_url']),
            str(data.get('html_extracted_text', ''))
        )
        try:
            cursor.execute(
                'INSERT OR REPLACE INTO screenshot_data (id, ddt_id, page_url, html_extracted_text) VALUES (?, ?, ?, ?)',
                values
            )
            conn.commit()
            print(f"✅ Stored data for URL: {data['page_url']}")
        except Exception as e:
            print(f"SQLite insert error: {e}")
            conn.rollback()
        finally:
            conn.close()

    def read_from_sqlite(self) -> List[Dict[str, Any]]:
        """Read data from SQLite database"""
        conn = sqlite3.connect(self.sqlite_db)
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM screenshot_data WHERE ddt_id = ?', (self.ddt_id,))
        rows = cursor.fetchall()
        conn.close()

        return [
            {"id": row[0], "ddt_id": row[1], "page_url": row[2], "html_extracted_text": row[3]}
            for row in rows
        ]

    def extract_text_for_embedding(self, records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Prepare text data for embeddings"""
        output = []
        for item in records:
            if item.get("html_extracted_text"):
                full_text = f"[Page URL: {item['page_url']}]\n\n{item['html_extracted_text']}"
                print("🔎 Preview of embedded text:\n", full_text[:500])
                output.append({"id": item["id"], "text": full_text, "page_url": item["page_url"]})
        return output

    def create_embeddings_and_store(self) -> Dict[str, Any]:
        """Create embeddings and store them in ChromaDB"""
        data = self.read_from_sqlite()
        if not data:
            print("No data to embed.")
            return {"status": "error", "message": "No data to embed"}

        processed = self.extract_text_for_embedding(data)

        # Get or create collection
        try:
            collection = self.chroma_client.get_collection(name=self.collection_name)
            print(f"Using existing collection: {self.collection_name}")
        except:
            collection = self.chroma_client.create_collection(name=self.collection_name)
            print(f"Created new collection: {self.collection_name}")

        texts = [x['text'] for x in processed]
        ids = [x['id'] for x in processed]
        metadatas = [{"ddt_id": self.ddt_id, "page_url": x['page_url']} for x in processed]

        try:
            embeddings = self.client.embeddings.create(
                input=texts,
                model=self.embeddings_model
            ).data

            collection.add(
                ids=ids,
                embeddings=[e.embedding for e in embeddings],
                documents=texts,
                metadatas=metadatas
            )
            print(f"✅ Stored {len(texts)} embeddings.")
            return {"status": "success", "embeddings_count": len(texts)}
        except Exception as e:
            print(f"Error creating embeddings: {e}")
            return {"status": "error", "message": str(e)}

    def store_extracted_data(self, extracted_data: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Store extracted HTML data"""
        results = {"success": [], "failed": [], "total_stored": 0}
        print("extracted_data\n\n\n0", extracted_data)
        for data in extracted_data:
            try:
                data["ddt_id"] = self.ddt_id
                self.write_to_sqlite(data)
                results["success"].append(data["url"])
                results["total_stored"] += 1
            except Exception as e:
                print(f"Failed to store data for {data}: {e}")
                # print(f"Failed to store data for {data.get('url', 'unknown')}: {e}")
                results["failed"].append({"url": data.get("url", "unknown"), "error": str(e)})

        return results


    