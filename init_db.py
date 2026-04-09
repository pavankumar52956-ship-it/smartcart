import sqlite3
import os

def build_db():
    # Force absolute path for PythonAnywhere
    base_dir = os.path.dirname(os.path.abspath(__file__))
    db_path = os.path.join(base_dir, 'smartcart.db')
    schema_path = os.path.join(base_dir, 'schema.sql')

    conn = sqlite3.connect(db_path)
    
    with open(schema_path, 'r') as f:
        conn.executescript(f.read())
    
    conn.commit()
    conn.close()
    print("✅ Database created with all tables from Day 1 to Now!")

if __name__ == "__main__":
    build_db()