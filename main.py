import os
import time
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

def get_summary(entry):
    """Generate a summary using Gemini API based on the RSS entry description/content."""
    if not GEMINI_API_KEY:
        # Fallback to simple extraction if no API key
        if not hasattr(entry, "description"):
            return ""
        try:
            soup = BeautifulSoup(entry.description, "html.parser")
            text = soup.get_text(separator=" ", strip=True)
            if len(text) > 300:
                return text[:297] + "..."
            return text
        except:
            return ""

    content = ""
    if hasattr(entry, "description"):
        content = entry.description
    
    # Clean HTML quickly to save tokens
    try:
        soup = BeautifulSoup(content, "html.parser")
        content = soup.get_text(separator=" ", strip=True)
    except:
        pass

    if not content or len(content) < 20:
        return ""

    try:
        prompt = f"""
        以下のニュース記事の抜粋を読んで、300文字程度の日本語で要約してください。
        重要な事実（誰が、何を、どうした）を簡潔にまとめてください。
        
        記事タイトル: {entry.title}
        記事抜粋: {content}
        """
        response = model.generate_content(prompt)
        return response.text.strip()
    except Exception as e:
        print(f"Error generating summary with Gemini: {e}")
        return content[:300] # Fallback to raw content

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

def add_news_to_notion(entry, tag_id, tag_name, source_name):
    """Add a news entry to the Notion News Database."""
    title = entry.title
    link = entry.link
    published = entry.published
    summary = get_summary(entry)
    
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
    
    for tag in tags:
        print(f"Searching news for: {tag['name']}...")
        entries = get_news(tag['name'])
        
        # Filter for recent news AND trusted sources
        recent_and_trusted_entries = []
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

                # Store source_name in entry for later use
                entry.custom_source_name = source_name
                recent_and_trusted_entries.append(entry)

            except Exception as e:
                print(f"Error processing entry {entry.title}: {e}")

        print(f"Found {len(recent_and_trusted_entries)} articles (last 12h, major media).")

        for entry in recent_and_trusted_entries:
            add_news_to_notion(entry, tag["id"], tag["name"], entry.custom_source_name)
            time.sleep(5) # Be nice to the API and respect standard rate limits (15 RPM)

    print("Process completed.")

if __name__ == "__main__":
    main()
