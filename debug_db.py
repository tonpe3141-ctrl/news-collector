import os
from notion_client import Client
from dotenv import load_dotenv
import json

load_dotenv()

NOTION_API_KEY = os.getenv("NOTION_API_KEY")
TAG_DATABASE_ID = os.getenv("NOTION_TAG_DATABASE_ID")

notion = Client(auth=NOTION_API_KEY)

def main():
    if not TAG_DATABASE_ID:
        print("TAG_DATABASE_ID is not set.")
        return

    print(f"Retrieving database info for ID: {TAG_DATABASE_ID}...")
    try:
        db_info = notion.databases.retrieve(database_id=TAG_DATABASE_ID)
        print("Database Properties:")
        for name, prop in db_info["properties"].items():
            print(f"- Name: {name}, Type: {prop['type']}")
    except Exception as e:
        print(f"Error retrieving database: {e}")

if __name__ == "__main__":
    main()
