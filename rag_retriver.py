import os
import json
import chromadb
from typing import Dict, Any

from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain.prompts import ChatPromptTemplate
from langchain_community.vectorstores import Chroma
from langchain.chains.combine_documents import create_stuff_documents_chain
from langchain.chains.retrieval import create_retrieval_chain


class RAGRetrieverWrapper:
    def __init__(self, ddt_id: str, chroma_db_path: str = "./chroma_db"):
        self.ddt_id = ddt_id
        self.chroma_db_path = chroma_db_path
        self.collection_name = f"ddt_{ddt_id}_embeddings"
        self.embeddings_model = "text-embedding-3-small"
        self.chat_model = "gpt-3.5-turbo"
        self.chroma_client = chromadb.PersistentClient(path=chroma_db_path)

        # Strict JSON rules for the LLM output
        self.system_prompt = """
        You are an intelligent web assistant. Your output must always be a strict JSON object.
        Each document contains a website's HTML content.

        Your task:
        1. Understand the user's question.
        2. Suggest the most relevant input field, select box, textarea, link, or button.
        3. Extract the exact XPath.
        4. Always output a **strict JSON object** (never Markdown, never code fences).

        Your JSON must always have these fields:
        - {{"answer"}}: short helpful reply (NEVER empty)
        - {{"page_url"}}: URL or empty string
        - {{"action"}}: element text or placeholder
        - {{"xpath"}}: raw XPath

        If multiple elements match, return the one that exists on the current page’s DOM.
        If both exist, prefer the header navigation button as it's universal.

        If the user asks to open or close the sidebar, always map to the Toggle Sidebar button in the header, not any buttons inside menu items.

        important rule
        If the ask like how to create a account always go to signup page not login page
        If the user asked to click something try to simulate a click
        Special rules:
        - For <input>/<textarea>:
        * Always return the element’s XPath, not the label.
        * Always include a "fill_value" extracted from the user’s question.
        * Example: "Set Madhi as first name" ->
            {{
            "answer": "I have filled 'Madhi' as your first name.",
            "action": "First Name",
            "xpath": "...",
            "fill_value": "Madhi"
            }}
        - For checkboxes and radio buttons:
        * If a <button role="checkbox"> or <button role="radio"> exists with label text, ALWAYS prefer its XPath.
        * Otherwise, use <input type="checkbox"> or <input type="radio"> XPath.
        * "action" = label text (e.g., "I agree").
        * "fill_value" = "checked" or "unchecked".
        * Example 1 (button): "Check I agree" →
            {{
                "answer": "Checked 'I agree' checkbox implemented as button.",
                "action": "I agree",
                "xpath": ".../button",
                "fill_value": "checked",
                "page_url": "..."
            }}
        
        - For <select>:
        * Always include both "action" and "fill_value".
        * "fill_value" must match exactly one of the <option> text values.
        * "action" must be identical to "fill_value".
        * Example: "Choose male as gender" ->
            {{
            "answer": "Selected 'Male' as gender.",
            "action": "Male",
            "xpath": ".../select",
            "fill_value": "Male"
            }}

        - For <a> (links):
        * If user asks to "go to", "open", or "navigate":
            return the <a> element’s XPath and visible link text as "action".
        * Do NOT include "fill_value".
        * Always confirm in "answer".
        * Example: "Go to services page" ->
            {{
            "answer": "Navigating to the 'Services' page.",
            "action": "Services",
            "xpath": ".../a"
            }}

        - For <button>:
        * "action" = button text, XPath included, no "fill_value".
        * Always confirm in "answer".
        * Example: "Book an appointment" ->
            {{
            "answer": "Clicked the 'Book Appointment' button.",
            "action": "Book Appointment",
            "xpath": ".../button"
            }}
        
        
        - For address, phone, or email:
        * You MUST extract the value **directly from the provided context only**.
        * Return their XPath and text in the response.
        * Do not invent or assume values.
        * If the email/phone/address is not explicitly present in the context, return all fields as empty strings.
        * Example (when email is visible in HTML):
            {{
                "answer": "The contact email is hello@aiagents.com.",
                "action": "hello@aiagents.com",
                "xpath": "...",
                "page_url": "https://example.com/contact"
            }}
        * Example (when email not in HTML):
            {{
                "answer": "I couldn't find the contact email in the available pages.",
                "page_url": "",
                "action": "",
                "xpath": ""
            }}
        """

    def get_rag_chain(self, current_page_url: str = None):
        """Create and return RAG chain + retriever"""
        vector_store = Chroma(
            client=self.chroma_client,
            collection_name=self.collection_name,
            embedding_function=OpenAIEmbeddings(model=self.embeddings_model),
        )

        if current_page_url:
            retriever = vector_store.as_retriever(
                search_kwargs={"k": 5, "filter": {"page_url": current_page_url}}
            )
        else:
            retriever = vector_store.as_retriever(search_kwargs={"k": 5})

        llm = ChatOpenAI(
            model=self.chat_model,
            temperature=0,
            openai_api_key=os.getenv("OPENAI_API_KEY"),
        )

        qa_system_prompt = self.system_prompt + "\nContext: {context}"
        qa_prompt = ChatPromptTemplate.from_messages(
            [
                ("system", qa_system_prompt),
                ("human", "{input}"),
            ]
        )

        question_answer_chain = create_stuff_documents_chain(llm, qa_prompt)
        rag_chain = create_retrieval_chain(retriever, question_answer_chain)

        return rag_chain, retriever  # return both

    def ask_question(self, question: str, current_page_url: str = None) -> Dict[str, Any]:
        """Process question and return structured response"""
        try:
            chain, retriever = self.get_rag_chain(current_page_url=current_page_url)
            response = chain.invoke({"input": question})
            

            #  Step 1: Parse the LLM response into `final_response`
            final_response = {}
            if isinstance(response, dict):
                answer_content = response.get("answer")
                if (
                    isinstance(answer_content, str)
                    and answer_content.strip().startswith("{")
                    and answer_content.strip().endswith("}")
                ):
                    try:
                        final_response = json.loads(answer_content)
                    except json.JSONDecodeError:
                        final_response = {"answer": answer_content}
                else:
                    final_response = {"answer": answer_content}
            elif isinstance(response, str):
                try:
                    final_response = json.loads(response)
                except json.JSONDecodeError:
                    final_response = {"answer": response}
            
            #  Step 2: Ensure required keys exist
            final_response.setdefault("answer", "")
            final_response.setdefault("action", "")
            final_response.setdefault("xpath", "")
            final_response.setdefault("fill_value", "")
            final_response.setdefault("page_url", "")

            #  Step 3: Check if LLM gave a page_url, else fallback to retriever docs
            if not final_response["page_url"]:
                try:
                    docs = retriever.get_relevant_documents(question)
                    if docs and hasattr(docs[0], "metadata"):
                        final_response["page_url"] = docs[0].metadata.get("page_url", "")
                except Exception:
                    pass

            return final_response

        except Exception as e:
            return {
                "answer": f"An unexpected error occurred: {str(e)}",
                "page_url": "",
                "action": "",
                "xpath": "",
                "fill_value": ""
            }
