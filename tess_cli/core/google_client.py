import os.path
import base64
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from email.mime.text import MIMEText
from .logger import setup_logger

logger = setup_logger("GoogleClient")

SCOPES = [
    'https://www.googleapis.com/auth/gmail.modify',
    'https://www.googleapis.com/auth/calendar'
]

class GoogleClient:
    """
    Client for interacting with Google APIs (Gmail, Calendar).
    Uses OAuth 2.0 flow for authentication.
    """
    def __init__(self, credentials_path="credentials.json", token_path=None):
        self.credentials_path = credentials_path
        self.token_path = token_path or os.path.join("data", "token.json")
        self.creds = None
        self.gmail_service = None
        self.calendar_service = None
        
        # Ensure data dir exists
        os.makedirs(os.path.dirname(self.token_path), exist_ok=True)

    def authenticate(self):
        """Authenticates the user and builds service objects."""
        try:
            # 1. Load existing token
            if os.path.exists(self.token_path):
                self.creds = Credentials.from_authorized_user_file(self.token_path, SCOPES)
            
            # 2. Refresh or Login if invalid
            if not self.creds or not self.creds.valid:
                if self.creds and self.creds.expired and self.creds.refresh_token:
                    logger.info("Refreshing Google Token...")
                    self.creds.refresh(Request())
                else:
                    if not os.path.exists(self.credentials_path):
                        logger.error(f"Credentials file not found at: {self.credentials_path}")
                        return False
                        
                    logger.info("Initiating Google Login Flow...")
                    flow = InstalledAppFlow.from_client_secrets_file(
                        self.credentials_path, SCOPES)
                    self.creds = flow.run_local_server(port=0)
                
                # Save the credentials for the next run
                with open(self.token_path, "w") as token:
                    token.write(self.creds.to_json())
            
            # 3. Build Services
            self.gmail_service = build('gmail', 'v1', credentials=self.creds)
            self.calendar_service = build('calendar', 'v3', credentials=self.creds)
            logger.info("GoogleClient Authenticated Successfully.")
            return True
            
        except Exception as e:
            logger.error(f"Google Auth Failed: {e}")
            return False

    # ==========================
    # GMAIL OPERATIONS
    # ==========================
    
    def list_emails(self, max_results=5):
        if not self.gmail_service and not self.authenticate():
            return "Error: Authentication failed."
            
        try:
            results = self.gmail_service.users().messages().list(
                userId='me', labelIds=['INBOX'], q="is:unread", maxResults=max_results
            ).execute()
            
            messages = results.get('messages', [])
            if not messages:
                return "No unread messages found."
            
            output = []
            for i, msg in enumerate(messages):
                txt = self.gmail_service.users().messages().get(
                    userId='me', id=msg['id'], format='minimal'
                ).execute()
                snippet = txt.get('snippet', '')
                output.append(f"{i+1}. {snippet}")
                
            return "\n".join(output)
        except Exception as e:
            logger.error(f"Gmail List Failed: {e}")
            return f"Error listing emails: {e}"

    def send_email(self, to_email, subject, body):
        if not self.gmail_service and not self.authenticate():
            return "Error: Authentication failed."

        try:
            message = MIMEText(body)
            message['to'] = to_email
            message['subject'] = subject
            raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
            
            self.gmail_service.users().messages().send(
                userId='me', body={'raw': raw}
            ).execute()
            return f"Email sent successfully to {to_email}"
        except Exception as e:
            logger.error(f"Gmail Send Failed: {e}")
            return f"Error sending email: {e}"

    # ==========================
    # CALENDAR OPERATIONS
    # ==========================
    
    def list_events(self, max_results=5):
        if not self.calendar_service and not self.authenticate():
            return "Error: Authentication failed."
            
        try:
            import datetime
            now = datetime.datetime.utcnow().isoformat() + 'Z'
            
            events_result = self.calendar_service.events().list(
                calendarId='primary', timeMin=now,
                maxResults=max_results, singleEvents=True,
                orderBy='startTime'
            ).execute()
            
            events = events_result.get('items', [])
            if not events:
                return "No upcoming events found."
            
            output = []
            for event in events:
                start = event['start'].get('dateTime', event['start'].get('date'))
                summary = event['summary']
                event_id = event.get('id', 'N/A')
                output.append(f"- {start}: {summary} (ID: {event_id})")
                
            return "\n".join(output)
        except Exception as e:
            logger.error(f"Calendar List Failed: {e}")
            return f"Error listing events: {e}"

    def create_event(self, summary, start_time_str, duration_minutes=60):
        """Create a new Google Calendar event."""
        if not self.calendar_service and not self.authenticate():
            return "Error: Authentication failed."
            
        try:
            import datetime
            # Robust datetime parsing
            try:
                from dateutil import parser
                start_dt = parser.parse(start_time_str)
            except ImportError:
                # Fallback parsing
                try:
                    start_dt = datetime.datetime.fromisoformat(start_time_str.replace('Z', '+00:00'))
                except ValueError:
                    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
                        try:
                            start_dt = datetime.datetime.strptime(start_time_str, fmt)
                            break
                        except ValueError:
                            continue
                    else:
                        return f"Error: Could not parse datetime string '{start_time_str}'. Use ISO format (YYYY-MM-DDTHH:MM:SS)."

            if start_dt.tzinfo is None:
                start_dt = start_dt.replace(tzinfo=datetime.timezone.utc)
                
            end_dt = start_dt + datetime.timedelta(minutes=duration_minutes)
            
            event_body = {
                'summary': summary,
                'start': {'dateTime': start_dt.isoformat(), 'timeZone': 'UTC'},
                'end': {'dateTime': end_dt.isoformat(), 'timeZone': 'UTC'},
            }
            
            event = self.calendar_service.events().insert(calendarId='primary', body=event_body).execute()
            return f"Event created: {event.get('htmlLink')} (ID: {event.get('id')})"
            
        except Exception as e:
            logger.error(f"Calendar Create Event Failed: {e}")
            return f"Error creating event: {e}"

    def delete_event(self, event_id):
        """Delete a Google Calendar event by ID."""
        if not self.calendar_service and not self.authenticate():
            return "Error: Authentication failed."
            
        if not event_id:
            return "Error: No event_id provided for deletion."
            
        try:
            self.calendar_service.events().delete(calendarId='primary', eventId=event_id).execute()
            return f"Event {event_id} deleted successfully."
        except Exception as e:
            logger.error(f"Calendar Delete Event Failed: {e}")
            return f"Error deleting event: {e}"
