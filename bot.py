import os
import json
import requests  # <-- We are back to using requests
from datetime import datetime
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# --- ZeroEntropy API Setup (Requests version) ---
ZE_API_KEY = os.environ.get("ZEROENTROPY_API_KEY")
ZE_BASE_URL = "https://api.zeroentropy.dev" # Main API URL
ZE_COLLECTION_NAME = os.environ.get("ZEROENTROPY_COLLECTION_NAME", "slack_memory")

# --- Standard Headers for all requests ---
REQUEST_HEADERS = {
    "Authorization": f"Bearer {ZE_API_KEY}",
    "Content-Type": "application/json"
}

if not ZE_API_KEY:
    print(":x: ERROR: ZEROENTROPY_API_KEY not found in .env file.")
    exit(1)

# --- NEW: Function to check and create the collection (Requests version) ---
# --- NEW: Function to check and create the collection (Requests version) ---
def setup_collection(collection_name: str):
    """Tries to create the collection. Ignores 'Conflict' error if it already exists."""
    print(f"Ensuring collection '{collection_name}' exists...")
    
    add_url = f"{ZE_BASE_URL}/v1/collections/add-collection"
    
    try:
        # 1. Just try to create the collection
        add_payload = {"collection_name": collection_name} 
        add_response = requests.post(add_url, headers=REQUEST_HEADERS, json=add_payload)
        add_response.raise_for_status() # Raise error for bad responses
        
        # If it gets here, it means the collection was newly created
        print(f"Collection '{collection_name}' created successfully.")

    except requests.exceptions.HTTPError as e:
        # 2. Check if the error is a 409 (Conflict)
        if e.response.status_code == 409:
            # This is OK! It just means the collection already exists.
            print(f"Collection '{collection_name}' already exists. Ready.")
        else:
            # This is a *real* error (like 401, 404, 500)
            print(f":x: Error during collection setup: {e.response.status_code}")
            print(f"Response: {e.response.text}")
            print("Please check your API key and permissions.")
            exit(1) # Stop the bot
    except Exception as e:
        print(f":x: A critical error occurred: {e}")
        exit(1)

# --- Slack App Initialization ---
app = App(token=os.environ["SLACK_BOT_TOKEN"])
print(":robot_face: Slack app initialized!")

try:
    auth_result = app.client.auth_test()
    BOT_USER_ID = auth_result["user_id"]
    print(f":robot_face: Bot User ID is {BOT_USER_ID}")
except Exception as e:
    print(f":x: Error fetching bot user ID: {e}")
    exit(1)

indexed_messages_count = 0

# --- UPDATED: Indexing function (Requests version) ---
def index_message(message, channel_name, user_name):
    """Index a single message to ZeroEntropy using the Requests library"""
    global indexed_messages_count
    
    # Use the endpoint we learned from the SDK
    index_url = f"{ZE_BASE_URL}/v1/documents/add-document"
    
    try:
        # Prepare the metadata
        metadata = {
            "channel": channel_name,
            "user": user_name,
            "timestamp": message['ts'],
            "date": datetime.fromtimestamp(float(message['ts'])).isoformat()
        }
        
        # Prepare the full payload
        payload = {
            "collection_name": ZE_COLLECTION_NAME,
            "content": {
                "type": "text",
                "text": message['text']
            },
            "metadata": metadata,
            "path": message['ts']  # Use timestamp as unique ID
        }

        response = requests.post(index_url, headers=REQUEST_HEADERS, json=payload)
        response.raise_for_status() # Check for errors
        
        # Assuming a successful response JSON looks like: {"message": "Success!"}
        if response.json().get('message', '').lower() == 'success!':
            indexed_messages_count += 1
            return 1 # 1 = NEW
        else:
            print(f":x: Failed to index (API): {response.text}")
            return -1 # -1 = ERROR
            
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 409:
            return 0 # 0 = ALREADY EXISTS
        print(f":x: Error indexing message: {e.response.status_code} - {e.response.text}")
        return -1 # -1 = ERROR
    except Exception as e:
        print(f":x: Error in index_message: {e}")
        return -1 # -1 = ERROR

# --- UPDATED: Search function (Requests version) ---
def search_messages(query):
    """Search indexed messages using the Requests library"""
    
    search_url = f"{ZE_BASE_URL}/v1/queries/top-snippets"
    
    try:
        payload = {
            "collection_name": ZE_COLLECTION_NAME,
            "query": query,
            "k": 1,
            "include_content": True,
            "include_metadata": True 
        }
        
        response = requests.post(search_url, headers=REQUEST_HEADERS, json=payload)
        response.raise_for_status()
        
        # --- FIX: Return the *entire* JSON response ---
        return response.json()
        
    except requests.exceptions.HTTPError as e:
        print(f":x: Search error: {e.response.status_code} - {e.response.text}")
        return {} # Return an empty dict on error
    except Exception as e:
        print(f":x: Error in search_messages: {e}")
        return {} # Return an empty dict on error
    
# --- Slack Event Handler (No changes needed here) ---
@app.event("app_mention")
def handle_mention(event, say, client):
    """Handle when someone mentions the bot"""
    
    text = event['text']
    query = ' '.join(text.split()[1:])
    channel_id = event['channel']
    
    if query.lower() == 'help':
        help_text = """
*:wave: Hi! I'm your Memory Bot!* (Requests Version)

*Commands:*
• `@MemoryBot index` - Index this channel's history
• `@MemoryBot search [your question]` - Search indexed messages
• `@MemoryBot stats` - Show bot statistics
• `@MemoryBot help` - Show this help message
        """
        say(help_text)
        
    elif query.lower() == 'index':
        say(":arrows_counterclockwise: Starting to index channel history... This may take a moment.")
        
        try:
            result = client.conversations_history(channel=channel_id, limit=100)
            messages = result['messages']
            
            channel_info = client.conversations_info(channel=channel_id)
            channel_name = channel_info['channel']['name']
            
            newly_indexed_count = 0
            already_indexed_count = 0
            
            for msg in messages:
                msg_text = msg.get('text', '')
                
                # Filter out bot messages AND user's queries to our bot
                if (msg.get('type') == 'message' and 
                    msg_text and 
                    not msg.get('bot_id') and 
                    not msg_text.startswith(f'<@{BOT_USER_ID}>')):
                    
                    user_name = "Unknown"
                    if 'user' in msg:
                        try:
                            user_info = client.users_info(user=msg['user'])
                            user_name = user_info['user']['real_name'] or user_info['user']['name']
                        except:
                            pass
                    
                    # Check the return code from our new function
                    result_code = index_message(msg, channel_name, user_name)
                    
                    if result_code == 1:
                        newly_indexed_count += 1
                    elif result_code == 0:
                        already_indexed_count += 1
            
            # --- FIX 3: Give a more detailed reply ---
            say(f":white_check_mark: Indexing complete! Added {newly_indexed_count} new messages. {already_indexed_count} messages were already up-to-date.")
            
        except Exception as e:
            say(f":x: Error indexing channel: {str(e)}")
            
    elif query.lower() == 'stats':
        say(f":bar_chart: *Bot Statistics:*\n• Total messages indexed this session: {indexed_messages_count}")
        
    # --- FIX 3: Change response format for 'search' and default ---
    elif query.lower().startswith('search '):
        search_query = query[7:]
        say(f":mag: Searching for: _{search_query}_")
        
        response_data = search_messages(search_query)
        snippets = response_data.get('results', [])
        
        if snippets:
            # Get the first (and only) snippet
            top_snippet = snippets[0]
            answer_text = top_snippet.get('content', 'Sorry, I found a result but could not load the text.')
            say(answer_text) # Just say the text directly
        else:
            say("Sorry, I couldn't find any relevant messages.")
    
    else:
        # Default to search
        say(f":mag: Searching for: _{query}_")
        response_data = search_messages(query)
        snippets = response_data.get('results', [])
        
        if snippets:
            # Get the first (and only) snippet
            top_snippet = snippets[0]
            answer_text = top_snippet.get('content', 'Sorry, I found a result but could not load the text.')
            say(answer_text) # Just say the text directly
        else:
            say("Sorry, I couldn't find any relevant messages.")

@app.event("message")
def handle_message(event, logger):
    pass

if __name__ == "__main__":
    setup_collection(ZE_COLLECTION_NAME)
    
    # Start the bot
    handler = SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"])
    print(":zap: Bot is running! Press Ctrl+C to stop.")
    handler.start()