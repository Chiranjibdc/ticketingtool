import secrets
from datetime import datetime, timezone

from flask import Flask, g, redirect, render_template, request, session, url_for, flash
from werkzeug.security import check_password_hash, generate_password_hash

from auth import load_logged_in_user, login_required, role_required
from db import get_db, init_db
import tickets as t

app = Flask(__name__)
app.config["SECRET_KEY"] = secrets.token_hex(32)

with app.app_context():
    init_db()


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat(sep=" ", timespec="seconds")


@app.before_request
def before_request():
    load_logged_in_user()


@app.context_processor
def inject_globals():
    return {"current_user": g.get("user"), "STATUS_LABELS": t.STATUS_LABELS}


# ---------------------------------------------------------------- home -----
@app.route("/")
def index():
    if g.user is None:
        return redirect(url_for("login"))
    if g.user["role"] == "admin":
        return redirect(url_for("admin_tickets"))
    if g.user["role"] == "agent":
        return redirect(url_for("agent_queue"))
    return redirect(url_for("my_tickets"))


# ---------------------------------------------------------------- auth -----
@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user is not None:
        return redirect(url_for("index"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        error = None
        if not name:
            error = "Name is required."
        elif not email:
            error = "Email is required."
        elif len(password) < 6:
            error = "Password must be at least 6 characters."

        conn = get_db()
        if error is None:
            existing = conn.execute(
                "SELECT id FROM users WHERE email = ?", (email,)
            ).fetchone()
            if existing:
                error = "An account with that email already exists."

        if error is None:
            conn.execute(
                "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, 'user')",
                (name, email, generate_password_hash(password)),
            )
            conn.commit()
            conn.close()
            flash("Account created. You can now log in.", "success")
            return redirect(url_for("login"))

        conn.close()
        flash(error, "error")

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user is not None:
        return redirect(url_for("index"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        conn.close()

        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Incorrect email or password.", "error")
        else:
            session.clear()
            session["user_id"] = user["id"]
            return redirect(url_for("index"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# -------------------------------------------------------------- helpers -----
def _fetch_ticket_or_404(conn, ticket_id):
    return conn.execute(
        """
        SELECT tickets.*, requester.name AS requester_name,
               agent.name AS agent_name
        FROM tickets
        JOIN users AS requester ON requester.id = tickets.requester_id
        LEFT JOIN users AS agent ON agent.id = tickets.assigned_agent_id
        WHERE tickets.id = ?
        """,
        (ticket_id,),
    ).fetchone()


# --------------------------------------------------------- user routes -----
@app.route("/tickets")
@login_required
def my_tickets():
    conn = get_db()
    rows = conn.execute(
        """
        SELECT tickets.*, agent.name AS agent_name
        FROM tickets
        LEFT JOIN users AS agent ON agent.id = tickets.assigned_agent_id
        WHERE tickets.requester_id = ?
        ORDER BY tickets.created_at DESC
        """,
        (g.user["id"],),
    ).fetchall()
    conn.close()
    return render_template("user_dashboard.html", tickets=rows)


@app.route("/tickets/new", methods=["GET", "POST"])
@login_required
def new_ticket():
    if request.method == "POST":
        subject = request.form.get("subject", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "")
        priority = request.form.get("priority", "medium")

        error = None
        if not subject:
            error = "Subject is required."
        elif not description:
            error = "Description is required."
        elif category not in t.CATEGORIES:
            error = "Choose a valid category."
        elif priority not in t.PRIORITIES:
            error = "Choose a valid priority."

        if error:
            flash(error, "error")
            return render_template(
                "ticket_form.html", categories=t.CATEGORIES, priorities=t.PRIORITIES,
                ticket=None, form=request.form,
            )

        conn = get_db()
        agent_id = t.get_next_agent(conn)
        conn.execute(
            """
            INSERT INTO tickets
                (subject, description, category, priority, status, requester_id, assigned_agent_id)
            VALUES (?, ?, ?, ?, 'open', ?, ?)
            """,
            (subject, description, category, priority, g.user["id"], agent_id),
        )
        conn.commit()
        conn.close()
        flash("Ticket submitted.", "success")
        return redirect(url_for("my_tickets"))

    return render_template(
        "ticket_form.html", categories=t.CATEGORIES, priorities=t.PRIORITIES,
        ticket=None, form={},
    )


@app.route("/tickets/<int:ticket_id>/edit", methods=["GET", "POST"])
@login_required
def edit_ticket(ticket_id):
    conn = get_db()
    ticket = _fetch_ticket_or_404(conn, ticket_id)
    if ticket is None:
        conn.close()
        flash("Ticket not found.", "error")
        return redirect(url_for("index"))

    if not t.can_edit_or_delete(ticket, g.user):
        conn.close()
        flash("You can't edit this ticket.", "error")
        return redirect(url_for("index"))

    if request.method == "POST":
        subject = request.form.get("subject", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "")
        priority = request.form.get("priority", "medium")

        error = None
        if not subject:
            error = "Subject is required."
        elif not description:
            error = "Description is required."
        elif category not in t.CATEGORIES:
            error = "Choose a valid category."
        elif priority not in t.PRIORITIES:
            error = "Choose a valid priority."

        if error:
            flash(error, "error")
            conn.close()
            return render_template(
                "ticket_form.html", categories=t.CATEGORIES, priorities=t.PRIORITIES,
                ticket=ticket, form=request.form,
            )

        conn.execute(
            """
            UPDATE tickets
            SET subject = ?, description = ?, category = ?, priority = ?, updated_at = ?
            WHERE id = ?
            """,
            (subject, description, category, priority, _now(), ticket_id),
        )
        conn.commit()
        conn.close()
        flash("Ticket updated.", "success")
        return redirect(url_for("ticket_detail", ticket_id=ticket_id))

    conn.close()
    return render_template(
        "ticket_form.html", categories=t.CATEGORIES, priorities=t.PRIORITIES,
        ticket=ticket, form=ticket,
    )


@app.route("/tickets/<int:ticket_id>/delete", methods=["POST"])
@login_required
def delete_ticket(ticket_id):
    conn = get_db()
    ticket = _fetch_ticket_or_404(conn, ticket_id)
    if ticket is None:
        conn.close()
        flash("Ticket not found.", "error")
        return redirect(url_for("index"))

    if not t.can_edit_or_delete(ticket, g.user):
        conn.close()
        flash("You can't delete this ticket.", "error")
        return redirect(url_for("index"))

    conn.execute("DELETE FROM ticket_comments WHERE ticket_id = ?", (ticket_id,))
    conn.execute("DELETE FROM tickets WHERE id = ?", (ticket_id,))
    conn.commit()
    conn.close()
    flash("Ticket deleted.", "success")
    return redirect(url_for("index"))


# -------------------------------------------------------- shared detail -----
@app.route("/tickets/<int:ticket_id>")
@login_required
def ticket_detail(ticket_id):
    conn = get_db()
    ticket = _fetch_ticket_or_404(conn, ticket_id)
    if ticket is None:
        conn.close()
        flash("Ticket not found.", "error")
        return redirect(url_for("index"))

    if not t.can_view(ticket, g.user):
        conn.close()
        flash("You don't have access to that ticket.", "error")
        return redirect(url_for("index"))

    comments = conn.execute(
        """
        SELECT ticket_comments.*, users.name AS author_name, users.role AS author_role
        FROM ticket_comments
        JOIN users ON users.id = ticket_comments.author_id
        WHERE ticket_id = ?
        ORDER BY ticket_comments.created_at ASC
        """,
        (ticket_id,),
    ).fetchall()

    agents = conn.execute(
        "SELECT id, name FROM users WHERE role = 'agent' ORDER BY name"
    ).fetchall()
    conn.close()

    return render_template(
        "ticket_detail.html",
        ticket=ticket,
        comments=comments,
        agents=agents,
        statuses=t.STATUSES,
        can_respond=t.can_respond(ticket, g.user),
        can_manage=t.can_manage(ticket, g.user),
        can_edit_or_delete=t.can_edit_or_delete(ticket, g.user),
    )


@app.route("/tickets/<int:ticket_id>/comment", methods=["POST"])
@login_required
def add_comment(ticket_id):
    conn = get_db()
    ticket = _fetch_ticket_or_404(conn, ticket_id)
    if ticket is None or not t.can_respond(ticket, g.user):
        conn.close()
        flash("You can't reply to this ticket.", "error")
        return redirect(url_for("index"))

    body = request.form.get("body", "").strip()
    if not body:
        conn.close()
        flash("Reply can't be empty.", "error")
        return redirect(url_for("ticket_detail", ticket_id=ticket_id))

    conn.execute(
        "INSERT INTO ticket_comments (ticket_id, author_id, body) VALUES (?, ?, ?)",
        (ticket_id, g.user["id"], body),
    )
    now = _now()
    new_status = "in_progress" if g.user["role"] == "agent" and ticket["status"] == "open" else ticket["status"]
    conn.execute(
        "UPDATE tickets SET updated_at = ?, status = ? WHERE id = ?",
        (now, new_status, ticket_id),
    )
    conn.commit()
    conn.close()
    flash("Reply posted.", "success")
    return redirect(url_for("ticket_detail", ticket_id=ticket_id))


@app.route("/tickets/<int:ticket_id>/reassign", methods=["POST"])
@login_required
def reassign_ticket(ticket_id):
    conn = get_db()
    ticket = _fetch_ticket_or_404(conn, ticket_id)
    if ticket is None or not t.can_manage(ticket, g.user):
        conn.close()
        flash("You can't reassign this ticket.", "error")
        return redirect(url_for("index"))

    new_agent_id = request.form.get("agent_id", type=int)
    agent = conn.execute(
        "SELECT id FROM users WHERE id = ? AND role = 'agent'", (new_agent_id,)
    ).fetchone()
    if agent is None:
        conn.close()
        flash("Choose a valid agent.", "error")
        return redirect(url_for("ticket_detail", ticket_id=ticket_id))

    now = _now()
    conn.execute(
        "UPDATE tickets SET assigned_agent_id = ?, updated_at = ? WHERE id = ?",
        (new_agent_id, now, ticket_id),
    )
    conn.commit()
    conn.close()
    flash("Ticket reassigned.", "success")
    return redirect(url_for("ticket_detail", ticket_id=ticket_id))


@app.route("/tickets/<int:ticket_id>/status", methods=["POST"])
@login_required
def update_status(ticket_id):
    conn = get_db()
    ticket = _fetch_ticket_or_404(conn, ticket_id)
    if ticket is None or not t.can_manage(ticket, g.user):
        conn.close()
        flash("You can't update this ticket.", "error")
        return redirect(url_for("index"))

    new_status = request.form.get("status")
    if new_status not in t.STATUSES:
        conn.close()
        flash("Choose a valid status.", "error")
        return redirect(url_for("ticket_detail", ticket_id=ticket_id))

    now = _now()
    closed_at = now if new_status == "closed" else None
    conn.execute(
        "UPDATE tickets SET status = ?, updated_at = ?, closed_at = ? WHERE id = ?",
        (new_status, now, closed_at, ticket_id),
    )
    conn.commit()
    conn.close()
    flash("Ticket status updated.", "success")
    return redirect(url_for("ticket_detail", ticket_id=ticket_id))


# -------------------------------------------------------- agent routes -----
@app.route("/agent")
@role_required("agent")
def agent_queue():
    conn = get_db()
    rows = conn.execute(
        """
        SELECT tickets.*, requester.name AS requester_name
        FROM tickets
        JOIN users AS requester ON requester.id = tickets.requester_id
        WHERE tickets.assigned_agent_id = ?
        ORDER BY
            CASE tickets.status WHEN 'closed' THEN 1 ELSE 0 END,
            tickets.created_at DESC
        """,
        (g.user["id"],),
    ).fetchall()
    conn.close()
    return render_template("agent_dashboard.html", tickets=rows)


# -------------------------------------------------------- admin routes -----
@app.route("/admin/tickets")
@role_required("admin")
def admin_tickets():
    conn = get_db()
    rows = conn.execute(
        """
        SELECT tickets.*, requester.name AS requester_name, agent.name AS agent_name
        FROM tickets
        JOIN users AS requester ON requester.id = tickets.requester_id
        LEFT JOIN users AS agent ON agent.id = tickets.assigned_agent_id
        ORDER BY tickets.created_at DESC
        """
    ).fetchall()
    agents = conn.execute(
        "SELECT id, name FROM users WHERE role = 'agent' ORDER BY name"
    ).fetchall()
    conn.close()
    return render_template("admin_tickets.html", tickets=rows, agents=agents)


@app.route("/admin/tickets/<int:ticket_id>/assign", methods=["POST"])
@role_required("admin")
def admin_assign_ticket(ticket_id):
    conn = get_db()
    agent_id = request.form.get("agent_id", type=int)
    agent = None
    if agent_id:
        agent = conn.execute(
            "SELECT id FROM users WHERE id = ? AND role = 'agent'", (agent_id,)
        ).fetchone()
    now = _now()
    conn.execute(
        "UPDATE tickets SET assigned_agent_id = ?, updated_at = ? WHERE id = ?",
        (agent["id"] if agent else None, now, ticket_id),
    )
    conn.commit()
    conn.close()
    flash("Assignment updated.", "success")
    return redirect(url_for("admin_tickets"))


@app.route("/admin/users")
@role_required("admin")
def admin_users():
    conn = get_db()
    rows = conn.execute("SELECT * FROM users ORDER BY created_at").fetchall()
    conn.close()
    return render_template("admin_users.html", users=rows)


@app.route("/admin/users/<int:user_id>/role", methods=["POST"])
@role_required("admin")
def admin_update_role(user_id):
    new_role = request.form.get("role")
    if new_role not in ("user", "agent", "admin"):
        flash("Choose a valid role.", "error")
        return redirect(url_for("admin_users"))

    conn = get_db()
    if user_id == g.user["id"] and new_role != "admin":
        conn.close()
        flash("You can't remove your own admin access.", "error")
        return redirect(url_for("admin_users"))

    conn.execute("UPDATE users SET role = ? WHERE id = ?", (new_role, user_id))
    conn.commit()
    conn.close()
    flash("Role updated.", "success")
    return redirect(url_for("admin_users"))


if __name__ == "__main__":
    app.run(debug=True, use_reloader=False)
