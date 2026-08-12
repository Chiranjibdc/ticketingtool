CATEGORIES = [
    "Access Request",
    "Data Issue",
    "Workflow/Automation",
    "Integration",
    "Reporting",
    "Other",
]

PRIORITIES = ["low", "medium", "high", "urgent"]

STATUSES = ["open", "in_progress", "resolved", "closed"]

STATUS_LABELS = {
    "open": "Open",
    "in_progress": "In Progress",
    "resolved": "Resolved",
    "closed": "Closed",
}


def get_next_agent(conn):
    """Round-robin: pick the agent after the last-assigned one, wrapping around."""
    agents = conn.execute(
        "SELECT id FROM users WHERE role = 'agent' ORDER BY id"
    ).fetchall()
    if not agents:
        return None

    agent_ids = [row["id"] for row in agents]
    state = conn.execute(
        "SELECT last_agent_id FROM rotation_state WHERE id = 1"
    ).fetchone()
    last_agent_id = state["last_agent_id"] if state else None

    if last_agent_id in agent_ids:
        next_index = (agent_ids.index(last_agent_id) + 1) % len(agent_ids)
    else:
        next_index = 0

    next_agent_id = agent_ids[next_index]
    conn.execute(
        "UPDATE rotation_state SET last_agent_id = ? WHERE id = 1", (next_agent_id,)
    )
    return next_agent_id


def can_edit_or_delete(ticket, user):
    if ticket["status"] == "closed":
        return user["role"] == "admin"
    return user["role"] == "admin" or (
        user["role"] == "user" and ticket["requester_id"] == user["id"]
    )


def can_respond(ticket, user):
    if user["role"] == "admin":
        return True
    if user["role"] == "user":
        return ticket["requester_id"] == user["id"] and ticket["status"] != "closed"
    if user["role"] == "agent":
        return ticket["assigned_agent_id"] == user["id"] and ticket["status"] != "closed"
    return False


def can_manage(ticket, user):
    """Reassign / change status / close - agents & admins only."""
    if user["role"] == "admin":
        return True
    if user["role"] == "agent":
        return ticket["assigned_agent_id"] == user["id"]
    return False


def can_view(ticket, user):
    if user["role"] == "admin":
        return True
    if user["role"] == "user":
        return ticket["requester_id"] == user["id"]
    if user["role"] == "agent":
        return ticket["assigned_agent_id"] == user["id"]
    return False
