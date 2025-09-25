import os
import sqlite3
from flask import Flask, request, jsonify
from dotenv import load_dotenv
from flask_cors import CORS

from custom_html_extractor import HTMLExtractorWrapper
from data_processor import DataProcessorWrapper
from rag_retriver import RAGRetrieverWrapper
from dynamic_rag_handler import DynamicRAGHandler
from web_extractor import WebElementFinder

load_dotenv()

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": ["https://testagent.episyche.com"]}},
     supports_credentials=True,
     allow_headers=["Content-Type", "Authorization"],
     methods=["GET", "POST", "OPTIONS"])

@app.before_request
def handle_options():
    if request.method == "OPTIONS":
        return jsonify({"status": "ok"}), 200

# Global SQLite DB path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SQLITE_DB_PATH = os.path.join(BASE_DIR, "screenshot_data.db")

# Ensure SQLite tables exist globally
DataProcessorWrapper.ensure_db(SQLITE_DB_PATH)

# Combined Pipeline Manager
class RAGPipelineManager:
    def __init__(self, ddt_id: str, chroma_db_path: str = "./chroma_db", sqlite_db: str = None):
        sqlite_db = sqlite_db or SQLITE_DB_PATH
        self.ddt_id = ddt_id
        self.html_extractor = HTMLExtractorWrapper()
        self.data_processor = DataProcessorWrapper(ddt_id, chroma_db_path, sqlite_db)
        self.rag_retriever = RAGRetrieverWrapper(ddt_id, chroma_db_path=chroma_db_path)


    def create_pipeline_from_urls(self, urls: list):
        extraction_results = self.html_extractor.process_urls(urls)
        storage_results = self.data_processor.store_extracted_data(extraction_results["extracted_data"])
        embedding_results = self.data_processor.create_embeddings_and_store()
        return {
            "extraction_results": extraction_results,
            "storage_results": storage_results,
            "embedding_results": embedding_results
        }

    def add_urls_to_pipeline(self, urls: list):
        extraction_results = self.html_extractor.process_urls(urls)
        storage_results = self.data_processor.store_extracted_data(extraction_results["extracted_data"])
        embedding_results = self.data_processor.create_embeddings_and_store()
        return {
            "extraction_results": extraction_results,
            "storage_results": storage_results,
            "embedding_results": embedding_results
        }

    def ask_question(self, question: str):
        return self.rag_retriever.ask_question(question)

    def get_pipeline_info(self):
        data = self.data_processor.read_from_sqlite()
        urls = [item['page_url'] for item in data]
        return {
            "ddt_id": self.ddt_id,
            "total_pages": len(data),
            "urls": urls
        }

# ------------------ Flask Routes ------------------

@app.route('/health', methods=['GET'])
def health_check():
    return jsonify({"status": "healthy", "message": "RAG Pipeline API is running"})

@app.route('/create-spa-pipeline', methods=['POST'])
def create_spa_pipeline():
    try:
        data = request.get_json()
        ddt_id = data.get('ddt_id')
        base_url = data.get('base_url')
        sections = data.get('sections', [])

        if not ddt_id or not base_url:
            return jsonify({"error": "ddt_id and base_url are required"}), 400

        urls = [base_url] + [f"{base_url}#{s}" for s in sections] if sections else [base_url]
        pipeline_manager = RAGPipelineManager(ddt_id)
        results = pipeline_manager.create_pipeline_from_urls(urls)

        return jsonify({
            "message": "SPA Pipeline created successfully",
            "ddt_id": ddt_id,
            "base_url": base_url,
            "sections": sections,
            "urls_processed": urls,
            "results": results
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/create-pipeline', methods=['POST'])
def create_pipeline():
    try:
        data = request.get_json()
        ddt_id = data.get('ddt_id')
        urls = data.get('urls', [])
        if not ddt_id or not urls:
            return jsonify({"error": "ddt_id and urls list are required"}), 400

        pipeline_manager = RAGPipelineManager(ddt_id)
        results = pipeline_manager.create_pipeline_from_urls(urls)

        return jsonify({
            "message": "Pipeline created successfully",
            "ddt_id": ddt_id,
            "results": results
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/add-urls', methods=['POST'])
def add_urls():
    try:
        data = request.get_json()
        ddt_id = data.get('ddt_id')
        urls = data.get('urls', [])
        if not ddt_id or not urls:
            return jsonify({"error": "ddt_id and urls list are required"}), 400

        pipeline_manager = RAGPipelineManager(ddt_id)
        results = pipeline_manager.add_urls_to_pipeline(urls)

        return jsonify({
            "message": "URLs added successfully",
            "ddt_id": ddt_id,
            "results": results
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/ask', methods=['POST'])
def ask_question():
    try:
        data = request.get_json()
        ddt_id = data.get('ddt_id')
        question = data.get('question')
        start_url = data.get('current_page_url')
        if not ddt_id or not question:
            return jsonify({"error": "ddt_id and question are required"}), 400

        # Pass chroma_db_path explicitly as keyword
        handler = DynamicRAGHandler(ddt_id, start_url=start_url, chroma_db_path="./chroma_db")
        answer = handler.ask(question)

        return jsonify({
            "ddt_id": ddt_id,
            "question": question,
            "response": answer
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/pipeline-info/<ddt_id>', methods=['GET'])
def get_pipeline_info(ddt_id):
    try:
        pipeline_manager = RAGPipelineManager(ddt_id)
        info = pipeline_manager.get_pipeline_info()
        return jsonify(info)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/pipelines', methods=['GET'])
def list_pipelines():
    try:
        conn = sqlite3.connect(SQLITE_DB_PATH)
        cursor = conn.cursor()
        cursor.execute('SELECT DISTINCT ddt_id, COUNT(*) as page_count FROM screenshot_data GROUP BY ddt_id')
        rows = cursor.fetchall()
        conn.close()

        pipelines = [{"ddt_id": r[0], "page_count": r[1]} for r in rows]
        return jsonify({"pipelines": pipelines, "total_pipelines": len(pipelines)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ------------------ Run Flask ------------------

if __name__ == "__main__":

    os.makedirs("./chroma_db", exist_ok=True)


    print("🚀 Starting RAG Pipeline Flask App...")
    print("📋 Available endpoints:")
    print("  GET  /health - Health check")
    print("  POST /create-pipeline - Create new pipeline with URLs")
    print("  POST /create-spa-pipeline - Create SPA pipeline with sections")
    print("  POST /add-urls - Add more URLs to existing pipeline")
    print("  POST /ask - Ask questions to the pipeline")
    print("  GET  /pipeline-info/<ddt_id> - Get pipeline information")
    print("  GET  /pipelines - List all pipelines")

    app.run(debug=True, host='0.0.0.0', port=5000)
