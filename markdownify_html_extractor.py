import uuid
import requests
from typing import List, Dict, Any, Optional
from dotenv import load_dotenv
from bs4 import BeautifulSoup
import markdownify

load_dotenv()


class HTMLExtractorWrapper:
    """Handles HTML parsing, content extraction, and XPath generation"""

    def __init__(self):
        pass

    def generate_xpath(self, element, soup):
        """Generate accurate XPath for an element"""
        if not element or not element.name:
            return ""

        path_parts = []
        current = element

        while current and current.name and current != soup:
            # Get all siblings with the same tag name
            parent = current.parent
            if parent:
                siblings = [s for s in parent.children if hasattr(
                    s, 'name') and s.name == current.name]

                if len(siblings) == 1:
                    # Only child with this tag name
                    path_parts.append(current.name)
                else:
                    # Multiple siblings, need index
                    index = siblings.index(current) + 1  # XPath is 1-based
                    path_parts.append(f"{current.name}[{index}]")

                current = parent
            else:
                break

        # Reverse to get correct order (from root to element)
        path_parts.reverse()

        # Ensure we start with html
        if path_parts and path_parts[0] != 'html':
            path_parts.insert(0, 'html')
        elif not path_parts:
            path_parts = ['html']

        return "/" + "/".join(path_parts)

    def extract_html_content(self, url: str) -> str:
        """Extract HTML content with accurate XPath annotations"""
        try:
            # Handle anchor/hash URLs by removing the hash part for fetching
            base_url = url.split('#')[0] if '#' in url else url
            section_id = url.split('#')[1] if '#' in url else None

            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
            }
            response = requests.get(base_url, headers=headers, timeout=10)
            response.raise_for_status()

            # Parse HTML
            soup = BeautifulSoup(response.content, 'html.parser')

            # If we have a section ID, try to focus on that section
            if section_id:
                section_element = soup.find(id=section_id) or soup.find(
                    'section', {'id': section_id})
                if section_element:
                    print(
                        f"Found section #{section_id}, focusing content extraction on that section")
                    # Still process the whole page but add section marker
                    section_marker = soup.new_tag('div')
                    section_marker.string = f"=== SECTION: {section_id.upper()} ==="
                    section_element.insert(0, section_marker)

            # Remove script and style elements but keep their structure for XPath accuracy
            for script in soup(["script", "style"]):
                script.clear()  # Clear content but keep the tag for XPath counting

            # Find interactive elements and add XPath annotations
            interactive_selectors = [
                'a[href]',  # Links with href
                'button',   # Buttons
                # Button inputs
                'input[type="submit"]', 'input[type="button"]', 'input[type="reset"]',
                # Text inputs
                'input[type="text"]', 'input[type="email"]', 'input[type="password"]',
                'select',   # Dropdowns
                'textarea',  # Text areas
                'form',     # Forms
                '[onclick]',  # Elements with click handlers
                # Elements with data-action attributes (common in SPAs)
                '[data-action]',
                '.btn', '.button',  # Common button classes
                '[role="button"]'  # ARIA button role
            ]

            processed_elements = set()  # Avoid duplicate processing

            for selector in interactive_selectors:
                elements = soup.select(selector)
                for element in elements:
                    if id(element) not in processed_elements:
                        processed_elements.add(id(element))
                        xpath = self.generate_xpath(element, soup)

                        # Create XPath comment
                        xpath_comment = soup.new_string(
                            f"\n<!-- XPath: {xpath} -->\n")

                        # Insert comment after the element
                        if element.next_sibling:
                            element.insert_after(xpath_comment)
                        else:
                            element.insert_after(xpath_comment)

            # Convert to markdown preserving XPath comments
            markdown_content = self.html_to_markdown_with_xpath(str(soup))

            # Add URL context with section information
            if section_id:
                url_context = f"[Page URL: {url} - Section: #{section_id}]\n\n"
            else:
                url_context = f"[Page URL: {url}]\n\n"

            return (url_context + markdown_content).strip()

        except Exception as e:
            print(f"Error extracting content from {url}: {e}")
            return f"Error: Could not extract content from {url}"

    def html_to_markdown_with_xpath(self, html_content: str) -> str:
        """Convert HTML to markdown while preserving XPath comments"""
        # First convert to markdown
        markdown = markdownify.markdownify(html_content, heading_style="ATX")

        # Clean up and format XPath comments
        import re

        # Find and format XPath comments
        xpath_pattern = r'<!--\s*XPath:\s*([^>]+)\s*-->'

        def format_xpath_comment(match):
            xpath = match.group(1).strip()
            return f"\n*XPath: {xpath}*\n"

        markdown = re.sub(xpath_pattern, format_xpath_comment, markdown)

        return markdown

    def process_urls(self, urls: List[str]) -> Dict[str, Any]:
        """Process multiple URLs and extract HTML content"""
        results = {
            "success": [],
            "failed": [],
            "total_processed": 0,
            "extracted_data": []
        }

        for url in urls:
            try:
                # Generate unique ID for each URL
                page_id = str(uuid.uuid4())

                # Extract HTML content
                html_content = self.extract_html_content(url)

                # Store extracted data
                data = {
                    "id": page_id,
                    "page_url": url,
                    "html_extracted_text": html_content
                }

                results["extracted_data"].append(data)
                results["success"].append(url)
                results["total_processed"] += 1

            except Exception as e:
                print(f"Failed to process {url}: {e}")
                results["failed"].append({"url": url, "error": str(e)})

        return results
