import streamlit as st
import psycopg2

def get_conn():
    return psycopg2.connect(st.secrets["DATABASE_URL"], sslmode="require")

def init_db():
    conn = get_conn()
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS emisor (
                    id INTEGER PRIMARY KEY, nombre TEXT, nif TEXT,
                    direccion TEXT, telefono TEXT, email TEXT, iban TEXT)""")
    c.execute("INSERT INTO emisor VALUES (1, '', '', '', '', '', '') ON CONFLICT (id) DO NOTHING")

    c.execute("""CREATE TABLE IF NOT EXISTS clientes (
                    id SERIAL PRIMARY KEY, codigo TEXT UNIQUE, nombre TEXT,
                    nif TEXT, direccion TEXT, telefono TEXT, email TEXT)""")

    cols_dir = [
        "calle", "numero_dir", "escalera", "piso",
        "puerta", "cp", "localidad", "provincia"
    ]
    for col in cols_dir:
        c.execute(f"ALTER TABLE clientes ADD COLUMN IF NOT EXISTS {col} TEXT DEFAULT ''")

    c.execute("""CREATE TABLE IF NOT EXISTS catalogo (
                    id SERIAL PRIMARY KEY, codigo TEXT UNIQUE, categoria TEXT,
                    descripcion TEXT, precio REAL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS documentos (
                    id SERIAL PRIMARY KEY, tipo TEXT, numero TEXT UNIQUE,
                    fecha TEXT, cliente_id INTEGER, subtotal REAL,
                    iva_pct REAL, iva_imp REAL, total REAL, notas TEXT,
                    doc_origen_id INTEGER)""")

    c.execute("ALTER TABLE documentos ADD COLUMN IF NOT EXISTS memoria_txt TEXT DEFAULT ''")
    c.execute("ALTER TABLE documentos ADD COLUMN IF NOT EXISTS memoria_img TEXT DEFAULT ''")

    c.execute("""CREATE TABLE IF NOT EXISTS lineas (
                    id SERIAL PRIMARY KEY, doc_id INTEGER, descripcion TEXT,
                    cantidad REAL, precio REAL, importe REAL)""")
    conn.commit()
    conn.close()
