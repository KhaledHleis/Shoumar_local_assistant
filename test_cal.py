import datetime, os
from google.oauth2 import service_account
from googleapiclient.discovery import build

KEY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "google-key.json")
CAL_ID = os.environ["GOOGLE_CALENDAR_ID"]

creds = service_account.Credentials.from_service_account_file(
    KEY, scopes=["https://www.googleapis.com/auth/calendar"])
svc = build("calendar", "v3", credentials=creds)

start = datetime.datetime.now().astimezone() + datetime.timedelta(hours=1)
end = start + datetime.timedelta(minutes=30)
ev = svc.events().insert(calendarId=CAL_ID, body={
    "summary": "Shoumar test",
    "start": {"dateTime": start.isoformat()},
    "end": {"dateTime": end.isoformat()},
}).execute()
print("Created:", ev["htmlLink"])

now = datetime.datetime.now().astimezone().isoformat()
res = svc.events().list(calendarId=CAL_ID, timeMin=now, maxResults=10,
                        singleEvents=True, orderBy="startTime").execute()
for e in res.get("items", []):
    print(e["start"].get("dateTime", e["start"].get("date")), e["summary"])
