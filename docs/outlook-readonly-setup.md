# Read-only classic Outlook access

JARVIS reads mail through classic Outlook for Windows using the default MAPI profile already configured on this computer. There is no Entra app registration, Graph permission, separate password, or token cache.

## Setup

1. Install and configure **classic Outlook for Windows**, then open it once and confirm your mailbox is available.
2. Install backend dependencies from the backend directory:

   ```powershell
   .\venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. Restart the JARVIS backend, open **Outlook Inbox**, and choose **Use Outlook profile**.

JARVIS accesses Outlook through its local COM interface. Outlook may display its own profile or security prompt; do not bypass or automate around Outlook's security controls.

## Read-only limits

JARVIS reads up to 50 recent inbox items, searches within the loaded page, and reads the body of a selected item. It does not open messages in Outlook's UI, mark messages read, change folders, modify or delete mail, send messages, or read attachments. The message-detail route only accepts IDs from the currently loaded inbox page.

Outlook remains responsible for account sign-in and policy enforcement. The backend does not persist Outlook credentials or email content. Email content is shown in JARVIS and is not automatically sent to Ollama or saved to JARVIS memory.
