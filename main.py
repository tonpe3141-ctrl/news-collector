import os
import time
import json
import feedparser
from notion_client import Client
from dotenv import load_dotenv
from dateutil import parser
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
import google.generativeai as genai

# Load environment variables
load_dotenv()

NOTION_API_KEY = os.getenv("NOTION_API_KEY")
TAG_DATABASE_ID = os.getenv("NOTION_TAG_DATABASE_ID")
NEWS_DATABASE_ID = os.getenv("NOTION_NEWS_DATABASE_ID")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

notion = Client(auth=NOTION_API_KEY)

if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)
    # Using Gemini 3 Flash Preview as requested
    model = genai.GenerativeModel('gemini-3-flash-preview')

TRUSTED_SOURCES = [
    "日本経済新聞", "NHK", "朝日新聞", "読売新聞", "毎日新聞", "産経新聞",
    "ロイター", "Bloomberg", "時事通信", "共同通信", "TBS NEWS DIG", "FNNプライムオンライン",
    "テレビ朝日", "日テレNEWS", "PR TIMES"
]

def extract_description(entry):
    """Extract clean text from RSS entry description."""
    if not hasattr(entry, "description"):
        return ""
    try:
        soup = BeautifulSoup(entry.description, "html.parser")
        return soup.get_text(separator=" ", strip=True)
    except:
        return ""

def get_batch_summaries(entries):
    """Generate summaries for multiple entries in a single Gemini API call."""
    if not entries:
        return {}

    # Prepare article data
    articles = {}
    for i, entry in enumerate(entries):
        content = extract_description(entry)
        if not content or len(content) < 20:
            content = entry.title
        articles[str(i)] = {"title": entry.title, "content": content}

    if not GEMINI_API_KEY:
        # Fallback: use raw descriptions
        print("No GEMINI_API_KEY: using raw descriptions as summaries.")
        result = {}
        for key, val in articles.items():
            text = val["content"]
            result[key] = text[:300] if len(text) > 300 else text
        return result

    # Build batch prompt
    article_list = ""
    for key, val in articles.items():
        article_list += f"\n---\n記事{key}:\nタイトル: {val['title']}\n抜粋: {val['content']}\n"

    prompt = f"""以下の{len(articles)}件のニュース記事それぞれについて、300文字程度の日本語で要約してください。
重要な事実（誰が、何を、どうした）を簡潔にまとめてください。

必ず以下のJSON形式で返してください。他のテキストは含めないでください。
{{
  "0": "記事0の要約",
  "1": "記事1の要約"
}}

記事一覧:
{article_list}
"""

    try:
        print(f"Generating summaries for {len(articles)} articles in 1 API call...")
        response = model.generate_content(prompt)
        response_text = response.text.strip()

        # Clean markdown code block if present
        if response_text.startswith("```"):
            lines = response_text.split("\n")
            response_text = "\n".join(lines[1:-1])

        summaries = json.loads(response_text)
        print(f"Successfully generated {len(summaries)} summaries.")
        return summaries
    except json.JSONDecodeError as e:
        print(f"Error parsing JSON from Gemini: {e}")
        print(f"Raw response: {response_text[:500]}")
        # Fallback: return raw descriptions
        result = {}
        for key, val in articles.items():
            result[key] = val["content"][:300]
        return result
    except Exception as e:
        print(f"Error generating batch summaries with Gemini: {e}")
        result = {}
        for key, val in articles.items():
            result[key] = val["content"][:300]
        return result

def get_tags():
    """Fetch active tags from the Notion Tag Database."""
    print("Fetching active tags from Notion...")
    results = []
    has_more = True
    start_cursor = None

    while has_more:
        try:
            response = notion.databases.query(
                database_id=TAG_DATABASE_ID,
                start_cursor=start_cursor,
                filter={
                    "property": "チェックボックス",
                    "checkbox": {
                        "equals": True
                    }
                }
            )
            for page in response["results"]:
                try:
                    title_list = page["properties"]["Name"]["title"]
                    if not title_list:
                        continue
                    tag_name = title_list[0]["text"]["content"]
                    results.append({"name": tag_name, "id": page["id"]})
                except Exception as e:
                    print(f"Skipping a page due to error parsing properties: {e}")
            
            has_more = response["has_more"]
            start_cursor = response["next_cursor"]
        except Exception as e:
            print(f"Error fetching tags: {e}")
            break
            
    print(f"Found {len(results)} active tags.")
    return results

def get_trusted_source_name(entry):
    """Return the source name if it is a trusted source, otherwise None."""
    # Google News RSS usually puts source in entry.source.title
    source_name = ""
    if hasattr(entry, "source") and hasattr(entry.source, "title"):
        source_name = entry.source.title
    
    # Fallback: check if source is in the title string (e.g. "Headline - SourceName")
    if not source_name:
         parts = entry.title.rsplit(" - ", 1)
         if len(parts) > 1:
             source_name = parts[1]

    if not source_name:
        return None
        
    for trusted in TRUSTED_SOURCES:
        if trusted in source_name:
            # Return the trusted part as the clean source name, or the full detected name
            # Returning the detected name is safer but might vary. 
            # Let's return the full detected name but ensure it matches trusted logic.
            return source_name
            
    return None

def get_news(query):
    """Fetch news from Google News RSS for a given query."""
    encoded_query = query.replace(" ", "+")
    # Fetch Japanese news
    url = f"https://news.google.com/rss/search?q={encoded_query}&hl=ja&gl=JP&ceid=JP:ja"
    feed = feedparser.parse(url)
    return feed.entries

def news_exists(url):
    """Check if the news already exists in the Notion News Database."""
    # This is a simple check. For large DBs, this might be slow and need optimization (e.g. search last 24h only)
    # Here we search for the specific URL
    results = notion.databases.query(
        database_id=NEWS_DATABASE_ID,
        filter={
            "property": "URL",
            "url": {
                "equals": url
            }
        }
    )
    return len(results["results"]) > 0

def add_news_to_notion(entry, tag_id, tag_name, source_name, summary=""):
    """Add a news entry to the Notion News Database."""
    title = entry.title
    link = entry.link
    published = entry.published
    
    # Convert published date to ISO 8601 format with timezone
    try:
        dt = parser.parse(published)
        published_iso = dt.isoformat() 
    except:
        published_iso = datetime.now().isoformat()

    if news_exists(link):
        print(f"Skipping duplicate: {title}")
        return

    print(f"Adding news: {title} (Tag: {tag_name}, Source: {source_name})")
    try:
        properties = {
            "Title": {
                "title": [
                    {
                        "text": {
                            "content": title
                        }
                    }
                ]
            },
            "URL": {
                "url": link
            },
            "PublishedAt": {
                "date": {
                    "start": published_iso
                }
            },
            "Source": {
                "select": {
                    "name": source_name
                }
            },
            "Related Tag": {
                "relation": [
                    {
                        "id": tag_id
                    }
                ]
            }
        }
        
        if summary:
            properties["Summary"] = {
                "rich_text": [
                    {
                        "text": {
                            "content": summary
                        }
                    }
                ]
            }

        notion.pages.create(
            parent={"database_id": NEWS_DATABASE_ID},
            properties=properties
        )
    except Exception as e:
        print(f"Error adding to Notion: {e}")

def main():
    if not NOTION_API_KEY or not TAG_DATABASE_ID or not NEWS_DATABASE_ID:
        print("Error: Missing environment variables. Please check .env file.")
        return

    tags = get_tags()
    
    # Timezone-aware current time
    now = datetime.now().astimezone()
    time_limit = now - timedelta(hours=12)
    
    # Phase 1: Collect all new entries across all tags
    all_new_entries = []  # list of (entry, tag_id, tag_name, source_name)
    
    for tag in tags:
        print(f"Searching news for: {tag['name']}...")
        entries = get_news(tag['name'])
        
        # Filter for recent news AND trusted sources
        count = 0
        for entry in entries:
            try:
                # 1. Date Check
                published_dt = parser.parse(entry.published)
                if published_dt.tzinfo is None:
                    published_dt = published_dt.astimezone()
                
                if published_dt <= time_limit:
                    continue

                # 2. Source Check
                source_name = get_trusted_source_name(entry)
                if not source_name:
                    continue

                # 3. Duplicate Check (avoid sending duplicates to Gemini)
                if news_exists(entry.link):
                    print(f"Skipping duplicate: {entry.title}")
                    continue

                all_new_entries.append((entry, tag["id"], tag["name"], source_name))
                count += 1

            except Exception as e:
                print(f"Error processing entry {entry.title}: {e}")

        print(f"Found {count} new articles (last 12h, major media).")

    if not all_new_entries:
        print("No new articles to process.")
        print("Process completed.")
        return

    # Phase 2: Batch summarize all entries in 1 API call
    entries_only = [item[0] for item in all_new_entries]
    summaries = get_batch_summaries(entries_only)

    # Phase 3: Save each entry to Notion with its individual summary
    for i, (entry, tag_id, tag_name, source_name) in enumerate(all_new_entries):
        summary = summaries.get(str(i), "")
        add_news_to_notion(entry, tag_id, tag_name, source_name, summary)
        time.sleep(0.5)  # Only Notion API now, no Gemini delay needed

    print("Process completed.")

if __name__ == "__main__":
    main()
