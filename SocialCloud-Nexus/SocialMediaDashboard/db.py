import sqlite3
import hashlib
import os

# Database Configuration (Set these in your environment variables for Production)
DB_TYPE = os.getenv("DB_TYPE", "sqlite").lower() # Options: 'sqlite', 'mysql', 'postgres'
RDS_HOST = os.getenv("RDS_HOST", "localhost")
RDS_USER = os.getenv("RDS_USER", "admin")
RDS_PASSWORD = os.getenv("RDS_PASSWORD", "password")
RDS_DB_NAME = os.getenv("RDS_DB_NAME", "socialcloud")

SQLITE_DB_NAME = "users.db"

def get_connection():
    """Returns the database connection and the SQL parameter placeholder."""
    if DB_TYPE == "mysql":
        import pymysql
        conn = pymysql.connect(
            host=RDS_HOST,
            user=RDS_USER,
            password=RDS_PASSWORD,
            database=RDS_DB_NAME
        )
        return conn, "%s"
    elif DB_TYPE == "postgres":
        import psycopg2
        conn = psycopg2.connect(
            host=RDS_HOST,
            user=RDS_USER,
            password=RDS_PASSWORD,
            dbname=RDS_DB_NAME
        )
        return conn, "%s"
    else:
        conn = sqlite3.connect(SQLITE_DB_NAME, timeout=30)
        return conn, "?"

def init_db():
    conn, p = get_connection()
    c = conn.cursor()
    
    # Create Users and Activity tables depending on the Database dialect
    if DB_TYPE == "mysql":
        c.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INT AUTO_INCREMENT PRIMARY KEY,
                username VARCHAR(255) UNIQUE NOT NULL,
                password_hash VARCHAR(255) NOT NULL,
                email VARCHAR(255) UNIQUE NOT NULL,
                role VARCHAR(50) DEFAULT 'user',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        c.execute('''
            CREATE TABLE IF NOT EXISTS activity_log (
                id INT AUTO_INCREMENT PRIMARY KEY,
                username VARCHAR(255),
                action TEXT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(username) REFERENCES users(username)
            )
        ''')
    elif DB_TYPE == "postgres":
        c.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                username VARCHAR(255) UNIQUE NOT NULL,
                password_hash VARCHAR(255) NOT NULL,
                email VARCHAR(255) UNIQUE NOT NULL,
                role VARCHAR(50) DEFAULT 'user',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        c.execute('''
            CREATE TABLE IF NOT EXISTS activity_log (
                id SERIAL PRIMARY KEY,
                username VARCHAR(255),
                action TEXT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(username) REFERENCES users(username)
            )
        ''')
    else: # sqlite
        c.execute('PRAGMA journal_mode=WAL;')
        c.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                role TEXT DEFAULT 'user',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        # Check if role column exists (Migration for sqlite)
        c.execute("PRAGMA table_info(users)")
        columns = [column[1] for column in c.fetchall()]
        if 'role' not in columns:
            c.execute("ALTER TABLE users ADD COLUMN role TEXT DEFAULT 'user'")
            c.execute("UPDATE users SET role = 'admin' WHERE id = 1")
            
        c.execute('''
            CREATE TABLE IF NOT EXISTS activity_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT,
                action TEXT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(username) REFERENCES users(username)
            )
        ''')
        
    conn.commit()
    conn.close()

def _hash_password(password):
    salt = "aws_secure_salt_123"
    return hashlib.sha256((password + salt).encode('utf-8')).hexdigest()

def add_user(username, email, password, role='user'):
    try:
        conn, p = get_connection()
        c = conn.cursor()
        c.execute(f"INSERT INTO users (username, email, password_hash, role) VALUES ({p}, {p}, {p}, {p})",
                  (username, email, _hash_password(password), role))
        conn.commit()
        conn.close()
        return True
    except Exception as e:
        # Catching generic exception as MySQL/Postgres raise different IntegrityErrors than SQLite
        print(f"Error adding user: {e}")
        return False

def verify_user(username, password):
    conn, p = get_connection()
    c = conn.cursor()
    c.execute(f"SELECT password_hash, role FROM users WHERE username = {p}", (username,))
    result = c.fetchone()
    conn.close()
    
    if result and result[0] == _hash_password(password):
        return result[1] # Return the user's role
    return None

def get_all_users():
    conn, p = get_connection()
    c = conn.cursor()
    c.execute("SELECT username, email, role, created_at FROM users")
    users = c.fetchall()
    conn.close()
    return [{"username": u[0], "email": u[1], "role": u[2], "joined": u[3]} for u in users]

def log_activity(username, action):
    try:
        conn, p = get_connection()
        c = conn.cursor()
        c.execute(f"INSERT INTO activity_log (username, action) VALUES ({p}, {p})", (username, action))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"Error logging activity: {e}")

def get_activity_log(username=None):
    try:
        conn, p = get_connection()
        c = conn.cursor()
        if username == "admin_all": # Admin can see all logs
            c.execute("SELECT username, action, timestamp FROM activity_log ORDER BY timestamp DESC LIMIT 50")
        else:
            c.execute(f"SELECT username, action, timestamp FROM activity_log WHERE username = {p} ORDER BY timestamp DESC LIMIT 20", (username,))
        logs = c.fetchall()
        conn.close()
        return logs
    except Exception as e:
        print(f"Error getting activity log: {e}")
        return []
