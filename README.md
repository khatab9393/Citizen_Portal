# Citizen Portal

A citizen services app (ID, passport, birth certificate, driver's license) with a developer console
and local AI. All data is sample data in a local SQLite file (`data/egov.db`), and the AI runs locally
through Ollama.

- **Citizen app** (simple): Home shows what needs attention, the next appointment and new messages.
  Plus Documents (with add-from-photo), Appointments, Messages and an Assistant.
- **Developer console** (powerful): Overview, Documents, Citizens, Appointments, Activity, and an
  AI Assistant that can both answer questions and carry out instructions.

Built with Python, FastAPI, SQLite, plain JavaScript and Qwen2.5 models running in Ollama.

This is a demo. It is not connected to any government service, and it is not meant for real personal data.

## Screenshots

**Citizen home**

![Citizen home page with the status of each document](docs/screenshots/citizen-home.png)

**Citizen documents**

![List of a citizen's documents with numbers and dates](docs/screenshots/citizen-documents.png)

**Developer overview**

![Developer overview with totals and status by document type](docs/screenshots/overview.png)

**Developer AI assistant**

![Assistant answering "Show expired licenses" with a table](docs/screenshots/ai-assistant.png)

**Sign in**

![Sign in page](docs/screenshots/sign-in.png)

## Setup

1. Install Python 3.10+ and [Ollama](https://ollama.com).
2. Pull the models (3B for a weaker machine, 7B for a good GPU):
   ```
   ollama pull qwen2.5vl:3b     # reads document photos
   ollama pull qwen2.5:3b       # assistant + developer AI
   ```
3. Install and run (Windows PowerShell):
   ```
   python -m pip install -r requirements.txt
   python scripts/make_docs.py    # optional: sample document images for testing the scanner
   python -m uvicorn app.main:app --reload
   ```
4. Open http://localhost:8000

## Sign in

| Who | Login | Password |
|---|---|---|
| Citizens | citizen numbers `1001` to `1030` | PIN `1234` |
| Developer | "Developer sign in" on the login page: `developer` | `dev1234` |

Change the developer login with the environment variables `DEV_USER` and `DEV_PASSWORD`.
Citizens only ever see their own data. Developer pages are blocked for citizen sessions on the server.

Handy accounts: `1001` everything valid, `1002` passport expiring in about 45 days, `1003` expired license,
`1004` only a national ID, `1005` expired ID. `1006` to `1009` have a passport that expires within a month.
The developer console's Citizens tab lists everyone.

## Everything is saved

Messages, appointments, document changes and the activity log are stored in `data/egov.db`.
A message the developer sends is still in the citizen's Messages tab after they sign out and in again,
and open sessions update by themselves every few seconds. "Reset data" on the developer Overview
page restores the starting set (deleting everything you added). Sample appointments cover the three
weeks after the data is created, so reset it if they are all in the past.

## What the developer AI can do

Type in plain English. The model turns your request into a short plan; code checks and runs it.
Anything that changes data shows a preview table first and waits for your confirmation.

| You say | What happens |
|---|---|
| "Show documents that need renewal" / "show expired licenses" | table of matching documents |
| "Which passports expire in 60 days?" | filtered table |
| "Who has the nearest appointment?" | the soonest booked appointment |
| "Remind everyone whose passport expires within a month to renew it" | previews one message per person, then sends to their inbox |
| "Do the same for the rest of the documents" | repeats the last action for all other document types |
| "Send a message to everyone: the office is closed on Sunday" | custom message to all 30 citizens |
| "Send him a message: please bring two photos" / "tell 1004 to bring two photos" | message to one citizen ("him" = the last citizen discussed) |
| "Book a passport appointment for 1004" | books the earliest free slot and notifies them |
| "Renew his passport" / "process 1004 passport" | renews or issues the document, closes the appointment, notifies the citizen |
| "Cancel the appointment for 1007" | frees the slot and notifies them |
| "Overview" / "Give me recommendations" | statistics and suggested priorities |

Safety: the model can only pick from these tools. It can never change data unless your request contains
an action word (send, remind, book, cancel, renew, process...), and every change needs a click on Confirm.
If Ollama is off or the model returns nonsense, a built-in rule-based parser handles the same phrases
(each answer shows which one understood it). Set `DEV_USE_AI=off` to use only the rules.

## Models

`set VL_MODEL=qwen2.5vl:7b` and `set TEXT_MODEL=qwen2.5:7b` (macOS/Linux: `export ...`) before starting.
If `make_docs.py` can't use your fonts, set `FONT_PATH` to any .ttf file.

## Tests

```
python -m unittest discover tests
```

The tests use a temporary database and don't need Ollama.

## Structure

- `app/services.py`: document status and expiry logic and service guides. Plain code, not AI.
- `app/devtools.py`: developer queries, actions, the AI planner and the rule-based fallback.
- `app/ai.py`: Ollama calls for document reading and the citizen assistant.
- `app/main.py`: the API with citizen and developer roles.
- `app/seed.py`: the 30 starting citizens, offices, time slots and a few booked appointments.
- `tests/`: checks for document status, sign in, permissions and booking.
- `static/`: `index.html`, `style.css`, `app.js` (no build step).

Dates, statuses, permissions and slot availability are decided by code. The AI reads documents,
understands requests and explains things.

The images made by `make_docs.py` carry a "SAMPLE - NOT A REAL DOCUMENT" stamp; keep that if you share them.
