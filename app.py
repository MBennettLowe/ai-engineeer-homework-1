import os
from flask import Flask, request, redirect, url_for
from databricks.sdk import WorkspaceClient
import psycopg
from psycopg_pool import ConnectionPool

app = Flask(__name__)
w = WorkspaceClient()

# Lakebase auth uses short-lived OAuth tokens, so each new connection
# needs a fresh one generated at connect time.
class OAuthConnection(psycopg.Connection):
    @classmethod
    def connect(cls, conninfo='', **kwargs):
        endpoint_name = os.environ["ENDPOINT_NAME"]
        credential = w.postgres.generate_database_credential(endpoint=endpoint_name)
        kwargs['password'] = credential.token
        return super().connect(conninfo, **kwargs)

pool = ConnectionPool(
    conninfo=(
        f"dbname={os.environ['PGDATABASE']} "
        f"user={os.environ['PGUSER']} "
        f"host={os.environ['PGHOST']} "
        f"port={os.environ.get('PGPORT', '5432')} "
        f"sslmode={os.environ.get('PGSSLMODE', 'require')}"
    ),
    connection_class=OAuthConnection,
    min_size=1,
    max_size=10,
    open=True,
)

@app.route('/')
def list_tickets():
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT t.ticket_id, t.title, t.status, COUNT(m.message_id) AS message_count
                FROM support_system.tickets t
                LEFT JOIN support_system.ticket_messages m ON m.ticket_id = t.ticket_id
                GROUP BY t.ticket_id, t.title, t.status
                ORDER BY t.ticket_id;
            """)
            rows = cur.fetchall()

    rows_html = "".join(
        f'<tr><td><a href="/ticket/{r[0]}">{r[0]}</a></td><td>{r[1]}</td><td>{r[2]}</td><td>{r[3]}</td></tr>'
        for r in rows
    )
    return f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <meta name="viewport" content="width=device-width, initial-scale=1">
            <title>Support Tickets Queue</title>
            <style>
                body {{
                    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, sans-serif;
                    background-color: #f5f5f5;
                    margin: 0;
                    padding: 20px;
                }}
                .container {{
                    max-width: 1200px;
                    margin: 0 auto;
                    background-color: white;
                    padding: 30px;
                    border-radius: 8px;
                    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.1);
                }}
                h1 {{
                    color: #4169e1;
                    margin-top: 0;
                    padding-bottom: 15px;
                    border-bottom: 3px solid #4169e1;
                }}
                table {{
                    width: 100%;
                    border-collapse: collapse;
                    margin-top: 20px;
                }}
                th {{
                    background-color: #4169e1;
                    color: white;
                    padding: 12px;
                    text-align: left;
                    font-weight: 600;
                    border: 1px solid #3158d0;
                }}
                td {{
                    padding: 12px;
                    border: 1px solid #ddd;
                    color: #333;
                }}
                tr:nth-child(even) {{
                    background-color: #f9f9f9;
                }}
                tr:hover {{
                    background-color: #e8f0ff;
                }}
                a {{
                    color: #4169e1;
                    text-decoration: none;
                }}
                a:hover {{
                    text-decoration: underline;
                }}
                .btn {{
                    display: inline-block;
                    padding: 10px 20px;
                    background-color: #4169e1;
                    color: white;
                    text-decoration: none;
                    border-radius: 4px;
                    border: none;
                    cursor: pointer;
                    font-size: 14px;
                    margin: 10px 5px 10px 0;
                }}
                .btn:hover {{
                    background-color: #3158d0;
                }}
                .btn-secondary {{
                    background-color: #6c757d;
                }}
                .btn-secondary:hover {{
                    background-color: #5a6268;
                }}
                .form-group {{
                    margin-bottom: 15px;
                }}
                label {{
                    display: block;
                    margin-bottom: 5px;
                    font-weight: 600;
                    color: #333;
                }}
                input[type="text"], textarea, select {{
                    width: 100%;
                    padding: 8px;
                    border: 1px solid #ddd;
                    border-radius: 4px;
                    box-sizing: border-box;
                }}
                textarea {{
                    resize: vertical;
                    min-height: 100px;
                }}
                .message {{
                    background-color: #f9f9f9;
                    padding: 15px;
                    margin: 10px 0;
                    border-left: 3px solid #4169e1;
                    border-radius: 4px;
                }}
                .status-badge {{
                    padding: 5px 10px;
                    border-radius: 4px;
                    font-size: 14px;
                    font-weight: 600;
                }}
                .status-open {{
                    background-color: #4169e1;
                    color: white;
                }}
                .status-in-progress {{
                    background-color: #ffa500;
                    color: white;
                }}
                .status-closed {{
                    background-color: #28a745;
                    color: white;
                }}
            </style>
        </head>
        <body>
            <div class="container">
                <h1>Support Tickets Queue</h1>
                <a href="/ticket/new" class="btn">Create New Ticket</a>
                <table>
                    <tr><th>ID</th><th>Title</th><th>Status</th><th>Messages</th></tr>
                    {rows_html}
                </table>
            </div>
        </body>
        </html>
    """

@app.route('/ticket/<int:ticket_id>')
def view_ticket(ticket_id):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            # Get ticket details
            cur.execute("""
                SELECT ticket_id, title, status
                FROM support_system.tickets
                WHERE ticket_id = %s
            """, (ticket_id,))
            ticket = cur.fetchone()
            
            if not ticket:
                return "<h1>Ticket not found</h1><a href='/'>Back to queue</a>", 404
            
            # Get messages
            cur.execute("""
                SELECT message_id, message_text
                FROM support_system.ticket_messages
                WHERE ticket_id = %s
                ORDER BY message_id ASC
            """, (ticket_id,))
            messages = cur.fetchall()
    
    messages_html = "".join(
        f"""
        <div class="message">
            <div>Message #{m[0]}: {m[1]}</div>
        </div>
        """
        for m in messages
    )
    
    status_class = f"status-{ticket[2].lower().replace(' ', '-')}"
    
    return f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <meta name="viewport" content="width=device-width, initial-scale=1">
            <title>Ticket #{ticket[0]} - {ticket[1]}</title>
            <style>
                body {{
                    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, sans-serif;
                    background-color: #f5f5f5;
                    margin: 0;
                    padding: 20px;
                }}
                .container {{
                    max-width: 1200px;
                    margin: 0 auto;
                    background-color: white;
                    padding: 30px;
                    border-radius: 8px;
                    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.1);
                }}
                h1, h2 {{
                    color: #4169e1;
                    margin-top: 0;
                }}
                a {{
                    color: #4169e1;
                    text-decoration: none;
                }}
                a:hover {{
                    text-decoration: underline;
                }}
                .btn {{
                    display: inline-block;
                    padding: 10px 20px;
                    background-color: #4169e1;
                    color: white;
                    text-decoration: none;
                    border-radius: 4px;
                    border: none;
                    cursor: pointer;
                    font-size: 14px;
                    margin: 10px 5px 10px 0;
                }}
                .btn:hover {{
                    background-color: #3158d0;
                }}
                .btn-secondary {{
                    background-color: #6c757d;
                }}
                .btn-secondary:hover {{
                    background-color: #5a6268;
                }}
                .form-group {{
                    margin-bottom: 15px;
                }}
                label {{
                    display: block;
                    margin-bottom: 5px;
                    font-weight: 600;
                    color: #333;
                }}
                input[type="text"], textarea, select {{
                    width: 100%;
                    padding: 8px;
                    border: 1px solid #ddd;
                    border-radius: 4px;
                    box-sizing: border-box;
                }}
                textarea {{
                    resize: vertical;
                    min-height: 100px;
                }}
                .message {{
                    background-color: #f9f9f9;
                    padding: 15px;
                    margin: 10px 0;
                    border-left: 3px solid #4169e1;
                    border-radius: 4px;
                }}
                .ticket-header {{
                    display: flex;
                    justify-content: space-between;
                    align-items: center;
                    margin-bottom: 20px;
                }}
                .status-badge {{
                    padding: 5px 10px;
                    border-radius: 4px;
                    font-size: 14px;
                    font-weight: 600;
                }}
                .status-open {{
                    background-color: #4169e1;
                    color: white;
                }}
                .status-in-progress {{
                    background-color: #ffa500;
                    color: white;
                }}
                .status-closed {{
                    background-color: #28a745;
                    color: white;
                }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="ticket-header">
                    <h1>Ticket #{ticket[0]}: {ticket[1]}</h1>
                    <span class="status-badge {status_class}">{ticket[2]}</span>
                </div>
                
                <h2>Messages</h2>
                {messages_html if messages_html else '<p>No messages yet.</p>'}
                
                <h2>Add Message</h2>
                <form method="POST" action="/ticket/{ticket[0]}/message">
                    <div class="form-group">
                        <label for="message_text">Message:</label>
                        <textarea name="message_text" id="message_text" required></textarea>
                    </div>
                    <button type="submit" class="btn">Add Message</button>
                </form>
                
                <h2>Update Status</h2>
                <form method="POST" action="/ticket/{ticket[0]}/status">
                    <div class="form-group">
                        <label for="status">Status:</label>
                        <select name="status" id="status">
                            <option value="Open" {'selected' if ticket[2] == 'Open' else ''}>Open</option>
                            <option value="In Progress" {'selected' if ticket[2] == 'In Progress' else ''}>In Progress</option>
                            <option value="Closed" {'selected' if ticket[2] == 'Closed' else ''}>Closed</option>
                        </select>
                    </div>
                    <button type="submit" class="btn">Update Status</button>
                </form>
                
                <a href="/" class="btn btn-secondary">Back to Queue</a>
            </div>
        </body>
        </html>
    """

@app.route('/ticket/new', methods=['GET', 'POST'])
def new_ticket():
    if request.method == 'POST':
        title = request.form.get('title')
        
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO support_system.tickets (title, status)
                    VALUES (%s, 'Open')
                    RETURNING ticket_id
                """, (title,))
                ticket_id = cur.fetchone()[0]
                conn.commit()
        
        return redirect(url_for('view_ticket', ticket_id=ticket_id))
    
    return f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <meta name="viewport" content="width=device-width, initial-scale=1">
            <title>Create New Ticket</title>
            <style>
                body {{
                    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, sans-serif;
                    background-color: #f5f5f5;
                    margin: 0;
                    padding: 20px;
                }}
                .container {{
                    max-width: 800px;
                    margin: 0 auto;
                    background-color: white;
                    padding: 30px;
                    border-radius: 8px;
                    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.1);
                }}
                h1 {{
                    color: #4169e1;
                    margin-top: 0;
                    padding-bottom: 15px;
                    border-bottom: 3px solid #4169e1;
                }}
                .btn {{
                    display: inline-block;
                    padding: 10px 20px;
                    background-color: #4169e1;
                    color: white;
                    text-decoration: none;
                    border-radius: 4px;
                    border: none;
                    cursor: pointer;
                    font-size: 14px;
                    margin: 10px 5px 10px 0;
                }}
                .btn:hover {{
                    background-color: #3158d0;
                }}
                .btn-secondary {{
                    background-color: #6c757d;
                }}
                .btn-secondary:hover {{
                    background-color: #5a6268;
                }}
                .form-group {{
                    margin-bottom: 15px;
                }}
                label {{
                    display: block;
                    margin-bottom: 5px;
                    font-weight: 600;
                    color: #333;
                }}
                input[type="text"] {{
                    width: 100%;
                    padding: 8px;
                    border: 1px solid #ddd;
                    border-radius: 4px;
                    box-sizing: border-box;
                }}
                a {{
                    color: #4169e1;
                    text-decoration: none;
                }}
                a:hover {{
                    text-decoration: underline;
                }}
            </style>
        </head>
        <body>
            <div class="container">
                <h1>Create New Ticket</h1>
                <form method="POST">
                    <div class="form-group">
                        <label for="title">Title:</label>
                        <input type="text" name="title" id="title" required>
                    </div>
                    <button type="submit" class="btn">Create Ticket</button>
                    <a href="/" class="btn btn-secondary">Cancel</a>
                </form>
            </div>
        </body>
        </html>
    """

@app.route('/ticket/<int:ticket_id>/message', methods=['POST'])
def add_message(ticket_id):
    message_text = request.form.get('message_text')
    
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO support_system.ticket_messages (ticket_id, message_text)
                VALUES (%s, %s)
            """, (ticket_id, message_text))
            conn.commit()
    
    return redirect(url_for('view_ticket', ticket_id=ticket_id))

@app.route('/ticket/<int:ticket_id>/status', methods=['POST'])
def update_status(ticket_id):
    status = request.form.get('status')
    
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE support_system.tickets
                SET status = %s
                WHERE ticket_id = %s
            """, (status, ticket_id))
            conn.commit()
    
    return redirect(url_for('view_ticket', ticket_id=ticket_id))

if __name__ == '__main__':
    app.run(host="0.0.0.0", port=8000)
