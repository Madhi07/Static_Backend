import uuid
import requests
from typing import List, Dict, Any, Optional
from dotenv import load_dotenv
from bs4 import BeautifulSoup, Doctype, NavigableString
from playwright.sync_api import sync_playwright
import json
import re
import time

load_dotenv()

class HTMLExtractorWrapper:
    """Handles HTML parsing, content extraction, and XPath generation"""

    def __init__(self):
        pass

    # CUSTOM CODE - DO NOT MODIFY
    def get_xpath(self, element) -> str:
        """Generate XPath for a given BeautifulSoup element."""
        components = []
        child = element if element.name else element.parent
        for parent in child.parents:
            siblings = (parent.find_all(child.name, recursive=False) if child.name else [])
            if len(siblings) > 1:
                index = siblings.index(child) + 1
                components.append(f"{child.name}[{index}]")
            else:
                components.append(child.name)
            child = parent
        components.reverse()
        return "/" + "/".join(filter(None, components))

    def process_list_item(self, li_tag):
        """Process a single <li> tag into structured data with nested links and items"""
        item = {"text": li_tag.get_text(strip=True), "nested_items": []}

        # Capture links inside li
        links = []
        for a in li_tag.find_all("a", recursive=False):
            links.append({
                "text": a.get_text(strip=True),
                "href": a.get("href", ""),
                "xpath": self.get_xpath(a),
            })
        if links:
            item["links"] = links

        # Capture nested lists
        nested_list = li_tag.find(["ul", "ol"], recursive=False)
        if nested_list:
            item["nested_items"] = [
                self.process_list_item(child_li) for child_li in nested_list.find_all("li", recursive=False)
            ]

        return item
    
    def clean_html_tags(self, text: str) -> str:
        """Remove HTML tags and clean the text safely (preserve emails)."""
        # Remove HTML tags
        clean_text = re.sub(r"<[^>]+>", "", text)
        # Remove multiple spaces
        clean_text = re.sub(r"\s+", " ", clean_text)

        # Remove Vue.js directives only if they look like attributes, not text content
        clean_text = re.sub(r"\s@[\w.-]+", "", clean_text)   # handles attributes like " @click"
        clean_text = re.sub(r"\sv-[\w-]+", "", clean_text)   # handles " v-if", " v-model"
        clean_text = re.sub(r"\s:[\w-]+", "", clean_text)    # handles " :key", " :class"

        return clean_text.strip()

    def is_javascript_content(self, text: str) -> bool:
        """Check if the content is JavaScript-related."""
        return text.startswith("javascript:") or text == "javascript:;" or text == ""

    def remove_duplicates_from_json_list(self, json_list: List[Dict]) -> List[Dict]:
        """
        Remove duplicate JSON objects from a list by comparing all attributes.

        Args:
            json_list (List[Dict]): List of JSON objects to deduplicate

        Returns:
            List[Dict]: List with duplicates removed
        """
        unique_items = []
        seen_items = set()

        for item in json_list:
            # Convert dictionary to a string representation for comparison
            item_str = json.dumps(item, sort_keys=True)

            # If we haven't seen this exact item before, add it to our results
            if item_str not in seen_items:
                seen_items.add(item_str)
                unique_items.append(item)

        return unique_items

    def extract_email_from_protected(self, soup: BeautifulSoup) -> List[str]:
        """Extract email addresses from protected elements."""
        emails = []

        # Look for common email protection patterns
        # Pattern 1: data-email attributes
        email_elements = soup.find_all(attrs={"data-email": True})
        for element in email_elements:
            email = element.get("data-email")
            if email:
                emails.append(email)

        # Pattern 2: JavaScript encoded emails
        scripts = soup.find_all("script")
        for script in scripts:
            if script.string:
                # Look for common email encoding patterns
                # Example: var email = "user" + "@" + "domain.com";
                email_parts = re.findall(
                    r'["\']([^"\']+)["\']\s*\+\s*["\']@["\']\s*\+\s*["\']([^"\']+)["\']',
                    script.string,
                )
                for user, domain in email_parts:
                    emails.append(f"{user}@{domain}")

                # Look for base64 encoded emails
                base64_emails = re.findall(
                    r'atob\(["\']([^"\']+)["\']\)', script.string
                )
                for encoded in base64_emails:
                    try:
                        import base64

                        email = base64.b64decode(encoded).decode("utf-8")
                        emails.append(email)
                    except:
                        continue

        # Pattern 3: Common email protection classes
        protected_elements = soup.find_all(
            class_=lambda x: x and ("email" in x.lower() or "mail" in x.lower())
        )
        for element in protected_elements:
            # Try to find email in data attributes
            for attr in element.attrs:
                if "data-" in attr and "@" in str(element[attr]):
                    emails.append(str(element[attr]))

            # Try to find email in onclick attributes
            onclick = element.get("onclick", "")
            if onclick:
                email_matches = re.findall(r"[\w\.-]+@[\w\.-]+", onclick)
                emails.extend(email_matches)

        return list(set(emails))  # Remove duplicates

    def extract_page_content(self, url: str) -> List[Dict]:
        """Extract content from a webpage and return structured content in JSON format."""
        # Fetch and parse HTML
        # response = requests.get(url) #request library
        # response.raise_for_status()
        # soup = BeautifulSoup(response.text, "html.parser")
        # print("output",soup)
        # Remove all script tags and their content
        print("request output: \n\n",url)
        #Using playwright to fetch the url after the page loads

        # try:
        #     with sync_playwright() as p:
        #         browser = p.chromium.launch(headless=True)
        #         page = browser.new_page()

        #         # navigate with timeout (ms)
        #         page.goto(url, timeout=60000, wait_until="domcontentloaded")

        #         # wait extra time if needed (e.g., JS loads data slowly)
        #         page.wait_for_timeout(10000)  # wait 5 seconds

        #         html_content = page.content()

        #         with open("product_page.html", "w", encoding="utf-8") as f:
        #             f.write(html_content)

        #         print("✅ Full rendered HTML saved to product_page.html")
        #         browser.close()


        # Use Playwright to get the fully rendered HT
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page()

                # First try with domcontentloaded (faster for React sites)
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                # time.sleep(4)
                page.wait_for_timeout(5000)
                # Wait for a stable React root element instead of exact text
                try:
                    page.wait_for_selector("body", timeout=10000)
                except:
                    try:
                        page.wait_for_selector("#root", timeout=30000)
                    except:
                        # Fallback: wait for body
                        page.wait_for_selector("div.app", timeout=10000)

                # Scroll a bit to trigger lazy loading (if any)
                # page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                # page.wait_for_timeout(2000)

                # Get the rendered HTML content after waiting
                html_content = page.content()
                # html = page.content()

                with open("product_page.html", "w", encoding="utf-8") as f:
                    f.write(html_content)
                browser.close()

        except Exception as e:
            print(f"Error fetching page with Playwright: {e}")
            return []



        # Now, parse the rendered HTML with BeautifulSoup as you were before
        soup = BeautifulSoup(html_content, "html.parser")

        print("output",soup)

        for script in soup.find_all("script"):
            script.decompose()

        extracted_content = []

        # Extract emails first
        emails = self.extract_email_from_protected(soup)
        if emails:
            extracted_content.append(
                {"type": "emails", "path": "emails", "emails": emails}
            )

        def process_element(element, current_path: List[str], is_leaf: bool = False):
            """Process an HTML element and extract its content."""
            if element is None or isinstance(element, Doctype):
                return

            # Handle text nodes (NavigableString)
            if isinstance(element, NavigableString):
                text = self.clean_html_tags(str(element))
                if text:
                    extracted_content.append(
                        {
                            "type": "text",
                            "path": "/".join(current_path),
                            "xpath": self.get_xpath(element),
                            "text": text,
                        }
                    )
                return

            if hasattr(element, "name") and element.name in ["noscript", "style", "script"]:
                return
            
            # Create new path for this element
            new_path = current_path.copy()
            if hasattr(element, "name") and element.name:
                new_path.append(element.name)
            

            # Process different types of elements
            if element.name == "img":
                # Handle images
                src = element.get("src", "")
                alt = element.get("alt", "")
                if src and not self.is_javascript_content(src):
                    # Find the parent element's content
                    parent_content = None
                    for content in extracted_content:
                        if content["path"] == "/".join(current_path):
                            parent_content = content
                            break

                    if parent_content:
                        # Add image to parent's content
                        if "images" not in parent_content:
                            parent_content["images"] = []
                        parent_content["images"].append({"src": src, "alt": alt})
                    else:
                        # Create new content with image
                        extracted_content.append(
                            {
                                "type": "content_with_image",
                                "path": "/".join(current_path),
                                "xpath": self.get_xpath(element),
                                "images": [{"src": src, "alt": alt}],
                            }
                        )
                return

            elif element.name == "a":
                # Handle links - preserve all links
                href = element.get("href", "")
                text = element.get_text(strip=True)
                if text:
                    # Check if it's a mailto link
                    if href.startswith("mailto:"):
                        email = href[7:]  # Remove 'mailto:'
                        extracted_content.append(
                            {
                                "type": "email",
                                "path": "/".join(new_path),
                                "xpath": self.get_xpath(element),
                                "email": email,
                            }
                        )
                    else:
                        extracted_content.append(
                            {
                                "type": "link",
                                "path": "/".join(new_path),
                                "xpath": self.get_xpath(element),
                                "text": text,
                                "href": href,
                            }
                        )
                else:
                    img = element.find("img")
                    if img and img.get("alt"):
                        text = img["alt"]
                    else:
                        text = None  # still keep the link, but no text
                    extracted_content.append(
                        {
                            "type": "link",
                            "path": "/".join(new_path),
                            "xpath": self.get_xpath(element),
                            "text": text,
                            "href": href,
                        }
                    )
                return

            elif element.name == "input":
                input_type = element.get("type", "text").lower()
                attributes = {
                    "type": input_type,
                    "name": element.get("name", ""),
                    "value": element.get("value", ""),
                    "placeholder": element.get("placeholder", ""),
                }

                if input_type in ["radio", "checkbox"]:
                    attributes["checked"] = bool(element.get("checked"))
                elif input_type == "file":
                    attributes["accept"] = element.get("accept", "")

                extracted_content.append(
                    {
                        "type": "input",
                        "path": "/".join(new_path),
                        "xpath": self.get_xpath(element),
                        "attributes": attributes,
                    }
                )
                return

            elif element.name == "textarea":
                name = element.get("name", "")
                placeholder = element.get("placeholder", "")
                text_value = element.get("value", "") or element.get_text(strip=True)
                extracted_content.append(
                    {
                        "type": "textarea",
                        "path": "/".join(new_path),
                        "xpath": self.get_xpath(element),
                        "attributes": {
                            "name": name,
                            "placeholder": placeholder,
                            "value": text_value,
                        },
                    }
                )
                return

            elif element.name == "button":
                btn_type = element.get("type", "button")
                name = element.get("name", "")
                text = element.get_text(strip=True)
                role = element.get("role", "")
                extracted_content.append(
                    {
                        "type": "button",
                        "path": "/".join(new_path),
                        "xpath": self.get_xpath(element),
                        "attributes": {"type": btn_type, "name": name, "text": text,"role": role,},
                    }
                )
                return

            elif element.name == "select":
                name = element.get("name", "")
                options = [
                    {
                        "value": opt.get("value", ""),
                        "text": opt.get_text(strip=True),
                        "selected": bool(opt.get("selected")),
                    }
                    for opt in element.find_all("option")
                ]
                extracted_content.append(
                    {
                        "type": "select",
                        "path": "/".join(new_path),
                        "xpath": self.get_xpath(element),
                        "attributes": {"name": name, "options": options},
                    }
                )
                return

            elif element.name == "table":
                # Handle tables
                table_data = {
                    "type": "table",
                    "path": "/".join(new_path),
                    "xpath": self.get_xpath(element),
                    "headers": [],
                    "rows": [],
                }

                # Extract headers
                headers = element.find_all("th")
                if headers:
                    table_data["headers"] = [
                        self.clean_html_tags(header.get_text()) for header in headers
                    ]

                # Extract rows
                rows = element.find_all("tr")
                for row in rows:
                    cells = row.find_all(["td", "th"])
                    if cells:
                        row_data = []
                        for cell in cells:
                            # Handle links in table cells
                            links = cell.find_all("a")
                            if links:
                                cell_text = []
                                for link in links:
                                    href = link.get("href", "")
                                    text = link.get_text(strip=True)
                                    cell_text.append(f"[{text}]({href})")
                                cell_text = " ".join(cell_text)
                            else:
                                cell_text = self.clean_html_tags(cell.get_text())
                            if cell_text:
                                row_data.append(cell_text)
                        if row_data:
                            table_data["rows"].append(row_data)

                if table_data["headers"] or table_data["rows"]:
                    extracted_content.append(table_data)
                return

            elif element.name in ["h1", "h2", "h3", "h4", "h5", "h6"]:
                # Handle headings
                text = self.clean_html_tags(element.get_text())
                if text:
                    extracted_content.append(
                        {
                            "type": "heading",
                            "level": int(element.name[1]),
                            "path": "/".join(new_path),
                            "xpath": self.get_xpath(element),
                            "text": text,
                        }
                    )
                return

            elif element.name in ["strong", "b"]:
                # Handle bold text
                text = self.clean_html_tags(element.get_text())
                if text:
                    extracted_content.append(
                        {
                            "type": "bold",
                            "path": "/".join(new_path),
                            "xpath": self.get_xpath(element),
                            "text": text,
                        }
                    )
                return

            elif element.name in ["em", "i"]:
                # Handle italic text
                text = self.clean_html_tags(element.get_text())
                if text:
                    extracted_content.append(
                        {
                            "type": "italic",
                            "path": "/".join(new_path),
                            "xpath": self.get_xpath(element),
                            "text": text,
                        }
                    )
                return

            elif element.name in ["ul", "ol"]:
                list_type = "unordered" if element.name == "ul" else "ordered"

                for li in element.find_all("li", recursive=False):
                    processed_item = self.process_list_item(li)
                    if processed_item:
                        # If li contains <a>, prefer <a> xpath
                        if "links" in processed_item and processed_item["links"]:
                            for link in processed_item["links"]:
                                extracted_content.append(
                                    {
                                        "type": "list_item",
                                        "list_type": list_type,
                                        "path": "/".join(new_path + ["li"]),
                                        "xpath": link.get("xpath", self.get_xpath(li)),
                                        "text": link.get("text", processed_item.get("text", "")),
                                        "href": link.get("href", ""),
                                        "nested_items": processed_item.get("nested_items", [])
                                    }
                                )
                        else:
                            extracted_content.append(
                                {
                                    "type": "list_item",
                                    "list_type": list_type,
                                    "path": "/".join(new_path + ["li"]),
                                    "xpath": self.get_xpath(li),
                                    "text": processed_item.get("text", ""),
                                    "nested_items": processed_item.get("nested_items", [])
                                }
                            )


            # Process text content only for leaf nodes
            if is_leaf:
                text = self.clean_html_tags(element.get_text())
                if text and not any(
                    parent.name in ["a", "table", "ul", "ol"]
                    for parent in element.parents
                ):
                    extracted_content.append(
                        {
                            "type": "text",
                            "path": "/".join(new_path),
                            "xpath": self.get_xpath(element),
                            "text": text,
                        }
                    )

            # Process children
            if hasattr(element, "children"):
                for child in element.children:
                    # Mark as leaf if it's a direct text node or has no children
                    is_leaf_node = isinstance(
                        child, NavigableString
                    ) or not child.find_all(recursive=False)
                    process_element(child, new_path, is_leaf_node)

        # Start extraction from the body
        body = soup.find("body")
        if body:
            process_element(body, [])
        else:
            process_element(soup, [])

        return self.remove_duplicates_from_json_list(extracted_content)

    def process_json_to_markdown(content: List[Dict]) -> str:
        """Convert the extracted JSON content to markdown format."""
        markdown_lines = []

        def process_list_items(items, indent_level=0):
            for item in items:
                if item is None:  # Skip None items
                    continue
                if isinstance(item, dict) and "nested_items" in item:
                    # Handle nested list item
                    if item["text"]:  # Only add parent text if it exists
                        markdown_lines.append(
                            f"{'  ' * indent_level}- {item['text']}\n"
                        )
                    process_list_items(item["nested_items"], indent_level + 1)
                else:
                    # Handle regular list item
                    if item:  # Only add if item has content
                        markdown_lines.append(f"{'  ' * indent_level}- {item}\n")

        for item in content:
            if item["type"] == "heading":
                # Add appropriate number of # for heading level
                markdown_lines.append(f"{'#' * item['level']} {item['text']}\n")

            elif item["type"] == "link":
                if not is_javascript_content(item["href"]):
                    markdown_lines.append(f"[{item['text']}]({item['href']})\n")

            elif item["type"] == "email":
                markdown_lines.append(f"Email: {item['email']}\n")

            elif item["type"] == "emails":
                markdown_lines.append("\n## Contact Emails\n")
                for email in item["emails"]:
                    markdown_lines.append(f"- {email}\n")

            elif item["type"] == "bold":
                markdown_lines.append(f"**{item['text']}**\n")

            elif item["type"] == "italic":
                markdown_lines.append(f"*{item['text']}*\n")

            elif item["type"] == "content_with_image":
                # Add images for content
                if "images" in item:
                    for image in item["images"]:
                        markdown_lines.append(f"![{image['alt']}]({image['src']})\n")

            elif item["type"] == "text":
                if not is_javascript_content(item["text"]):
                    markdown_lines.append(f"{item['text']}\n")
                    # Add any associated images
                    if "images" in item:
                        for image in item["images"]:
                            markdown_lines.append(
                                f"![{image['alt']}]({image['src']})\n"
                            )

            elif item["type"] == "list":
                # Filter out None items and empty items
                valid_items = [item for item in item["items"] if item is not None]
                if valid_items:  # Only process if there are valid items
                    process_list_items(valid_items)
                    markdown_lines.append("\n")

            elif item["type"] == "table":
                # Add headers
                if item["headers"]:
                    markdown_lines.append("| " + " | ".join(item["headers"]) + " |\n")
                    markdown_lines.append(
                        "| " + " | ".join(["---"] * len(item["headers"])) + " |\n"
                    )

                # Add rows
                for row in item["rows"]:
                    markdown_lines.append("| " + " | ".join(row) + " |\n")
                markdown_lines.append("\n")

        return "".join(markdown_lines)

    def process_json_to_markdown_v2(self, json_content: list) -> str:
        """
        Convert extracted JSON (list of dicts) into Markdown v2 with XPath lines.
        Preserves your previous format and adds <select> with options.
        Supports: heading, text, bold, italic, link, input, textarea, button, select, list, table, email(s), images.
        """

        lines = []

        def add(s: str):
            lines.append(s)

        def add_xpath(xp: str):
            if xp:
                add(f"{xp}\n")

        
        def process_list_items(items, indent=0):
            for it in items:
                if it is None:
                    continue
                if isinstance(it, dict):
                    # If li contains links, only print <a> with its XPath
                    if "links" in it and it["links"]:
                        for link in it["links"]:
                            href = link.get("href", "")
                            txt = link.get("text", "")
                            if txt and href:
                                add(f"{'  '*indent}- [{txt}]({href})\n")
                                add_xpath(link.get("xpath", ""))  # <a> xpath only
                    else:
                        # Otherwise, fall back to <li> text and xpath
                        txt = (it.get("text") or "").strip()
                        if txt:
                            add(f"{'  '*indent}- {txt}\n")
                            add_xpath(it.get("xpath", ""))  # <li> xpath
                    # Handle nested sub-lists
                    if "nested_items" in it:
                        process_list_items(it.get("nested_items", []), indent + 1)
                else:
                    add(f"{'  '*indent}- {str(it)}\n")


        for item in json_content:
            t = (item.get("type") or "").lower()
            xpath = item.get("xpath", "")
            attrs = item.get("attributes", {}) or {}

            name = attrs.get("name", "")
            placeholder = attrs.get("placeholder", "")
            value = attrs.get("value", "")
            text = item.get("text", "")

            if t == "heading":
                level = int(item.get("level", 1))
                add(f"{'#'*level} {text}\n\n")
                add_xpath(xpath)

            elif t == "text":
                if text:
                    add(f"{text}\n")
                    add_xpath(xpath)

            elif t == "bold":
                add(f"**{item.get('text','')}**\n")
                add_xpath(xpath)

            elif t == "italic":
                add(f"*{item.get('text','')}*\n")
                add_xpath(xpath)

            elif t == "link":
                href = item.get("href", "") or attrs.get("href", "")
                link_text = item.get("text", "") or "(no text)"
                if href:
                    add(f"- **Link**: {link_text}\n")
                    add(f"    - Href: {href}\n")
                    add_xpath(xpath)

            elif t == "input":
                input_type = attrs.get("type", "text")
                add(f"- **Input** ({input_type}) `{name}`\n")
                if placeholder:
                    add(f"    - Placeholder: {placeholder}\n")
                if input_type in ("radio", "checkbox") and value:
                    add(f"    - Default: {value}\n")
                elif value and input_type not in ("password",):
                    add(f"    - Default: {value}\n")
                add_xpath(xpath)

            elif t == "textarea":
                add(f"- **Textarea** `{name}`\n")
                if placeholder:
                    add(f"    - Placeholder: {placeholder}\n")
                if value:
                    add(f"    - Default: {value}\n")
                add_xpath(xpath)

            elif t == "button":
                btn_type = attrs.get("type", "button")
                btn_name = attrs.get("name", "")
                btn_text = attrs.get("text", "") or text
                btn_role = attrs.get("role", "")
                add(f"- **Button** ({btn_type}) `{btn_name}`: {btn_text}\n")
                if btn_role:
                    add(f"    - Role: {btn_role}\n")
                add_xpath(xpath)

            elif t == "select":
                add(f"- **Select** `{name}`\n")
                for opt in (attrs.get("options", []) or []):
                    opt_label = opt.get("text", "")
                    opt_value = opt.get("value", "")
                    selected = opt.get("selected", False)
                    mark = "✅" if selected else "⬜"
                    add(f"    - {mark} {opt_label} (value: `{opt_value}`)\n")
                add_xpath(xpath)

            elif t == "list":
                process_list_items(item.get("nested_items", []))
                add("\n")
                add_xpath(xpath)

            elif t == "table":
                headers = item.get("headers", [])
                if headers:
                    add("| " + " | ".join(headers) + " |\n")
                    add("| " + " | ".join(["---"] * len(headers)) + " |\n")
                for row in item.get("rows", []):
                    add("| " + " | ".join(row) + " |\n")
                add("\n")
                add_xpath(xpath)

            elif t == "content_with_image":
                for im in item.get("images", []):
                    alt = im.get("alt", "")
                    src = im.get("src", "")
                    if src:
                        add(f"![{alt}]({src})\n")
                add_xpath(xpath)

            elif t == "email":
                add(f"Email: {item.get('email','')}\n")
                add_xpath(xpath)

            elif t == "emails":
                add("\n## Contact Emails\n")
                for em in item.get("emails", []):
                    add(f"- {em}\n")

            else:
                if text:
                    add(f"{text}\n")
                    add_xpath(xpath)

        return "".join(lines)

        # END CUSTOM CODE

    def extract_html_content(self, url: str) -> str:
        """Extract HTML content using custom XPath and markdown conversion"""
        try:
            # Handle anchor/hash URLs by removing the hash part for fetching
            base_url = url.split("#")[0] if "#" in url else url
            section_id = url.split("#")[1] if "#" in url else None

            # Extract content using custom method
            json_content = self.extract_page_content(base_url)

            # Convert to markdown using custom method
            markdown_content = self.process_json_to_markdown_v2(json_content)

            # Add URL context with section information
            if section_id:
                url_context = f"[Page URL: {url} - Section: #{section_id}]\n\n"
            else:
                url_context = f"[Page URL: {url}]\n\n"

            return (url_context + markdown_content).strip()

        except Exception as e:
            print(f"Error extracting content from {url}: {e}")
            return f"Error: Could not extract content from {url}"

    def process_urls(self, urls: List[str]) -> Dict[str, Any]:
        """Process multiple URLs and extract HTML content"""
        results = {
            "success": [],
            "failed": [],
            "total_processed": 0,
            "extracted_data": [],
        }

        for url in urls:
            try:
                # Generate unique ID for each URL
                page_id = str(uuid.uuid4())

                # Extract HTML content using custom method
                html_content = self.extract_html_content(url)

                # Store extracted data
                data = {
                    "id": page_id,
                    "page_url": url,
                    "html_extracted_text": html_content,
                }

                results["extracted_data"].append(data)
                results["success"].append(url)
                results["total_processed"] += 1

            except Exception as e:
                print(f"Failed to process {url}: {e}")
                results["failed"].append({"url": url, "error": str(e)})
        print("\n\n\n", results)
        return results

    def get_html_markdown_content(self, page_url):
        """Convenience method to get markdown content for a single URL"""
        json_output = self.extract_page_content(page_url)
        markdown_content = self.process_json_to_markdown_v2(json_output)
        return markdown_content
