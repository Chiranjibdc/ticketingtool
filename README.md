# HubSpot Ticket Desk

A small internal ticketing tool for a HubSpot management team, built with Flask + SQLite (no build step, no external services).

## Roles

- **User** — registers, submits tickets, tracks status, edits/deletes their own tickets (while not closed), and replies on the ticket thread.
- **Agent** — created by an admin. New tickets are auto-assigned to agents on a round-robin basis. Agents see their queue, can reply, reassign a ticket to another agent, change status, and close tickets.
- **Admin** — full access: every ticket (with manual assignment), and a user directory to change anyone's role (`user` / `agent` / `admin`).

## Run it

```bash
pip install -r requirements.txt
python app.py
```

Open http://localhost:5000 in your browser.

On first run, a `ticket_desk.db` SQLite file is created and a single admin account is seeded. The generated email/password are printed to the console and written to `ADMIN_CREDENTIALS.txt` in this folder — log in with those, then use **Users** in the nav to promote any registered account to `agent` or `admin`. Delete `ADMIN_CREDENTIALS.txt` once you've noted the credentials.

## How assignment works

Agents are ordered by account creation. Each new ticket goes to the next agent after whoever received the last one, cycling back to the start — a simple round-robin. Agents (for tickets in their own queue) and admins (for any ticket) can override this at any time from the ticket detail page.

## Notes

- Data lives in `ticket_desk.db` (SQLite) in this folder — delete it to reset the app.
- There's no email/notification system; status changes are visible in-app only.
