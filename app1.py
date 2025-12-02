from flask import Flask, request, jsonify, send_from_directory
import mysql.connector
from dotenv import load_dotenv
import os
import httpx
from groq import Groq
import re
import logging

logging.basicConfig(level=logging.DEBUG)
app = Flask(__name__)
load_dotenv()
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

if not GROQ_API_KEY:
    raise ValueError("GROQ_API_KEY not found. Please set it in your .env file.")


# In-memory storage for database connections. Not suitable for production with multiple users,
# but it illustrates the concept.
connections = {}
connection_configs = {}
# Hardcoded schema for demonstration purposes
TABLE_SCHEMA = """
Table: users
Columns:
- id (INT)
- name (VARCHAR)
- email (VARCHAR)
- age (INT)
- city (VARCHAR)
"""

def extract_sql(text: str) -> str:
    # A more robust extraction to handle various LLM outputs
    match = re.search(r"```sql\n(.*?)\n```", text, re.DOTALL)
    if match:
        return match.group(1).strip()
    match = re.search(r"(SELECT .*?;)", text, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return text.strip()


# def generate_sql(prompt: str, model: str = "llama-3.3-70b-versatile") -> str:
#     try:
#         client = Groq(
#             api_key=GROQ_API_KEY,
#             http_client=httpx.Client(verify=False)  # Disable SSL verification (for testing only)
#         )
#         full_prompt = f"""
#         You are a highly accurate MySQL assistant. Your sole purpose is to convert natural language questions into valid SQL queries for a MySQL database.

#         The database contains one table named 'users' with the following schema:
#         {TABLE_SCHEMA}

#         Please follow these rules strictly:
#         1.  Generate only the single, complete SQL query. Do not include any extra text, explanations, or formatting.
#         2.  Do not include the table schema in your response.
#         3.  Ensure the query is a valid MySQL statement.

#         Examples:
#         - "count all users" -> SELECT COUNT(*) FROM users;
#         - "find users in New York" -> SELECT * FROM users WHERE city = 'New York';
#         - "show me all users" -> SELECT * FROM users;

#         Now, generate the query for this request: {prompt}
#         """
#         response = client.chat.completions.create(
#             model=model,
#             messages=[{"role": "user", "content": full_prompt}]
#         )
#         sql_query = extract_sql(response.choices[0].message.content.strip())
#         logging.debug(f"Generated SQL for '{prompt}': {sql_query}")
#         return sql_query
#     except Exception as e:
#         logging.error(f"Error in generate_sql: {e}")
#         return f"Error generating SQL: {e}"

def generate_sql(prompt: str, session_id: str, model: str = "llama-3.3-70b-versatile") -> str:
    try:
        client = Groq(
            api_key=GROQ_API_KEY,
            http_client=httpx.Client(verify=False)  # Temporary workaround
        )
        schema_text = "\n".join(
            [f"Table: {table}\nColumns:\n{schema}" for table, schema in connection_configs[session_id]["schema"].items()]
        )
        full_prompt = f"""
        You are a highly accurate MySQL assistant. Your sole purpose is to convert natural language questions into valid SQL queries for a MySQL database.

        The database contains the following tables and schemas:
        {schema_text}

        Please follow these rules strictly:
        1.  Generate only the single, complete SQL query. Do not include any extra text, explanations, or formatting.
        2.  Do not include the table schemas in your response.
        3.  Ensure the query is a valid MySQL statement, supporting JOINs if multiple tables are involved.
        4.  Use table aliases if necessary for clarity in JOINs.

        Examples:
        - "count all users" -> SELECT COUNT(*) FROM users;
        - "find users in New York" -> SELECT * FROM users WHERE city = 'New York';
        - "show all orders with users" -> SELECT * FROM orders o JOIN users u ON o.user_id = u.id;
        - "count orders per city" -> SELECT u.city, COUNT(o.id) FROM users u LEFT JOIN orders o ON u.id = o.user_id GROUP BY u.city;

        Now, generate the query for this request: {prompt}
        """
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": full_prompt}]
        )
        sql_query = extract_sql(response.choices[0].message.content.strip())
        logging.debug(f"Generated SQL for '{prompt}': {sql_query}")
        return sql_query
    except Exception as e:
        logging.error(f"Error in generate_sql: {e}")
        return f"Error generating SQL: {e}"
@app.route("/")
def index():
    return send_from_directory("templates", "index.html")



# @app.route("/connect", methods=["POST"])
# def connect():
#     data = request.get_json()
#     db_host = data.get("host")
#     db_user = data.get("user")
#     db_password = data.get("password")
#     db_name = data.get("database")
#     db_port = data.get("port", 3306)

#     if not all([db_host, db_user, db_name]):
#         return jsonify({"reply": "Error: All database fields are required."}), 400

#     try:
#         conn = mysql.connector.connect(
#             host=db_host,
#             user=db_user,
#             password=db_password,
#             database=db_name,
#             port=db_port
#         )
#         session_id = request.headers.get('X-Session-ID', 'default')
#         connections[session_id] = conn
#         connection_configs[session_id] = {
#             "host": db_host,
#             "user": db_user,
#             "password": db_password,
#             "database": db_name,
#             "port": db_port
#         }
#         return jsonify({"reply": "✅ Database connected successfully. You can now ask your query."})
#     except mysql.connector.Error as err:
#         return jsonify({"reply": f"Connection Error: {err}"}), 500

@app.route("/connect", methods=["POST"])
def connect():
    data = request.get_json()
    db_host = data.get("host")
    db_user = data.get("user")
    db_password = data.get("password")
    db_name = data.get("database")
    db_port = data.get("port", 3306)

    if not all([db_host, db_user, db_name]):
        return jsonify({"reply": "Error: All database fields are required."}), 400

    try:
        conn = mysql.connector.connect(
            host=db_host,
            user=db_user,
            password=db_password,
            database=db_name,
            port=db_port
        )
        session_id = request.headers.get('X-Session-ID', 'default')
        connections[session_id] = conn
        connection_configs[session_id] = {
            "host": db_host,
            "user": db_user,
            "password": db_password,
            "database": db_name,
            "port": db_port
        }

        # Dynamically get all tables and their schemas
        cursor = conn.cursor()
        cursor.execute("SHOW TABLES")
        tables = cursor.fetchall()
        dynamic_schema = {}
        for table in tables:
            table_name = table[0]
            cursor.execute(f"SHOW COLUMNS FROM {table_name}")
            columns = cursor.fetchall()
            column_defs = "\n".join([f"- {col[0]} ({col[1]})" for col in columns])
            dynamic_schema[table_name] = column_defs
        cursor.close()

        # Store the dynamic schema for the session
        connection_configs[session_id]["schema"] = dynamic_schema

        return jsonify({"reply": f"✅ Database connected successfully with {len(tables)} tables. You can now ask your query."})
    except mysql.connector.Error as err:
        return jsonify({"reply": f"Connection Error: {err}"}), 500

# @app.route("/send", methods=["POST"])
# def send():
#     data = request.get_json()
#     user_message = data.get("message", "").strip().lower()
#     logging.debug(f"Received message: {user_message}")
    
#     if user_message in ["hi", "hello", "hey"]:
#         return jsonify({"reply": "👋 Hello! You can ask me things like: 'count users from Pune' or 'get all users under 30'."})

#     if "help" in user_message:
#         return jsonify({"reply": "You can ask me to generate and run queries for you. For example: 'count all users' or 'find the user named Jane Doe'."})

#     session_id = request.headers.get('X-Session-ID', 'default')
#     logging.debug(f"Session ID: {session_id}, Connections: {connections.keys()}")
#     conn = connections.get(session_id)

#     if not conn:
#         logging.warning("No database connection found, attempting reconnect")
#         config = connection_configs.get(session_id)
#         if config:
#             try:
#                 conn = mysql.connector.connect(**config)
#                 connections[session_id] = conn
#                 logging.info("Reconnection successful")
#             except mysql.connector.Error as err:
#                 return jsonify({"reply": f"❌ Reconnection failed: {err}. Please reconnect manually."})
#         else:
#             return jsonify({"reply": "❌ No connection config found. Please reconnect."})

#     if not conn.is_connected():
#         logging.warning("Database connection closed, attempting reconnect")
#         config = connection_configs.get(session_id)
#         if config:
#             try:
#                 if conn:  # Close existing connection if it exists
#                     conn.close()
#                 conn = mysql.connector.connect(**config)
#                 connections[session_id] = conn
#                 logging.info("Reconnection successful")
#             except mysql.connector.Error as err:
#                 return jsonify({"reply": f"❌ Reconnection failed: {err}. Please reconnect manually."})
#         else:
#             return jsonify({"reply": "❌ No connection config found. Please reconnect."})

#     try:
#         logging.debug(f"Generating SQL for: {user_message}")
#         sql_query = generate_sql(user_message)
#         logging.debug(f"Generated SQL: {sql_query}")
#         if "Error" in sql_query:
#             return jsonify({"reply": sql_query})

#         cursor = conn.cursor()
#         logging.debug(f"Executing SQL: {sql_query}")
#         cursor.execute(sql_query)
        
#         if sql_query.lower().startswith("select"):
#             rows = cursor.fetchall()
#             reply = f"Results: {rows}" if rows else "No results found."
#         else:
#             conn.commit()
#             reply = "Query executed successfully."

#     except mysql.connector.Error as err:
#         logging.error(f"MySQL Error: {err}")
#         reply = f"SQL Error: {err}"
#     except Exception as e:
#         logging.error(f"Unexpected error: {e}")
#         reply = f"Error: {e}"

#     finally:
#         if 'cursor' in locals():
#             cursor.close()

#     return jsonify({"reply": reply})

@app.route("/send", methods=["POST"])
def send():
    data = request.get_json()
    user_message = data.get("message", "").strip().lower()
    logging.debug(f"Received message: {user_message}")
    
    if user_message in ["hi", "hello", "hey"]:
        return jsonify({"reply": "👋 Hello! You can ask me things like: 'count users from Pune' or 'get all orders with users'."})

    if "help" in user_message:
        return jsonify({"reply": "You can ask me to generate and run queries for you. For example: 'count all users' or 'count orders per city'."})

    session_id = request.headers.get('X-Session-ID', 'default')
    logging.debug(f"Session ID: {session_id}, Connections: {connections.keys()}")
    conn = connections.get(session_id)

    if not conn:
        logging.warning("No database connection found, attempting reconnect")
        config = connection_configs.get(session_id)
        if config:
            try:
                conn = mysql.connector.connect(**{k: v for k, v in config.items() if k != "schema"})
                connections[session_id] = conn
                logging.info("Reconnection successful")
            except mysql.connector.Error as err:
                return jsonify({"reply": f"❌ Reconnection failed: {err}. Please reconnect manually."})
        else:
            return jsonify({"reply": "❌ No connection config found. Please reconnect."})

    if not conn.is_connected():
        logging.warning("Database connection closed, attempting reconnect")
        config = connection_configs.get(session_id)
        if config:
            try:
                if conn:
                    conn.close()
                conn = mysql.connector.connect(**{k: v for k, v in config.items() if k != "schema"})
                connections[session_id] = conn
                logging.info("Reconnection successful")
            except mysql.connector.Error as err:
                return jsonify({"reply": f"❌ Reconnection failed: {err}. Please reconnect manually."})
        else:
            return jsonify({"reply": "❌ No connection config found. Please reconnect."})

    try:
        logging.debug(f"Generating SQL for: {user_message}")
        sql_query = generate_sql(user_message, session_id)
        logging.debug(f"Generated SQL: {sql_query}")
        if "Error" in sql_query:
            return jsonify({"reply": sql_query})

        cursor = conn.cursor()
        logging.debug(f"Executing SQL: {sql_query}")
        cursor.execute(sql_query)
        
        if sql_query.lower().startswith("select"):
            rows = cursor.fetchall()
            reply = f"Results: {rows}" if rows else "No results found."
        else:
            conn.commit()
            reply = "Query executed successfully."

    except mysql.connector.Error as err:
        logging.error(f"MySQL Error: {err}")
        reply = f"SQL Error: {err}"
    except Exception as e:
        logging.error(f"Unexpected error: {e}")
        reply = f"Error: {e}"

    finally:
        if 'cursor' in locals():
            cursor.close()

    return jsonify({"reply": reply})
if __name__ == "__main__":
    app.run(debug=True)