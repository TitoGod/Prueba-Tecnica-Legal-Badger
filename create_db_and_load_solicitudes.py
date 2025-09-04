
"""

- Crea un rol y una base de datos en PostgreSQL (si no existen).
- Crea las tablas necesarias según la estructura del JSON de solicitudes.
- Carga los datos del JSON en las tablas (con lógica upsert para solicitantes y solicitudes;
  clases y descripciones se reemplazan por los datos del JSON para mantener consistencia).

Variables .env necesarias:
  PG_HOST, PG_PORT, PG_SUPERDB, PG_SUPERUSR, PG_SUPERPW,
  NEW_DB, NEW_OWNER, NEW_OW_PW

"""

from __future__ import annotations
import json
import os
import argparse
import logging
from datetime import date

import psycopg2
from psycopg2 import sql
from dotenv import load_dotenv

load_dotenv()

# Logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("create_db_loader")

# Configuración desde .env
PG_HOST     = os.getenv("PG_HOST")
PG_PORT     = os.getenv("PG_PORT")
PG_SUPERDB  = os.getenv("PG_SUPERDB")
PG_SUPERUSR = os.getenv("PG_SUPERUSR")
PG_SUPERPW  = os.getenv("PG_SUPERPW")

NEW_DB      = os.getenv("NEW_DB")
NEW_OWNER   = os.getenv("NEW_OWNER")
NEW_OW_PW   = os.getenv("NEW_OW_PW")

# DDL para las tablas adaptadas al JSON
DDL_TABLES = {
    "solicitantes": """
        CREATE TABLE IF NOT EXISTS solicitantes (
            id              SERIAL PRIMARY KEY,
            nombre          TEXT,
            estado_civil    VARCHAR(50),
            cedula          VARCHAR(64) NOT NULL UNIQUE,
            domicilio       TEXT
        );
    """,
    "solicitudes": """
        CREATE TABLE IF NOT EXISTS solicitudes (
            solicitud_numero   VARCHAR(64) PRIMARY KEY,
            solicitante_id     INTEGER NOT NULL REFERENCES solicitantes(id) ON DELETE RESTRICT,
            tipo_marca         VARCHAR(120),
            reservas           TEXT,
            fecha_presentacion DATE,
            fecha_publicacion  DATE,
            registrador        VARCHAR(200),
            codigo_interno     VARCHAR(100)
        );
        CREATE INDEX IF NOT EXISTS idx_solicitudes_fechas ON solicitudes(fecha_presentacion, fecha_publicacion);
        CREATE INDEX IF NOT EXISTS idx_codigo_interno ON solicitudes(codigo_interno);
    """,
    "solicitud_clases": """
        CREATE TABLE IF NOT EXISTS solicitud_clases (
            id                 SERIAL PRIMARY KEY,
            solicitud_numero   VARCHAR(64) NOT NULL REFERENCES solicitudes(solicitud_numero) ON DELETE CASCADE,
            clase              INTEGER NOT NULL,
            UNIQUE (solicitud_numero, clase)
        );
        CREATE INDEX IF NOT EXISTS idx_clase ON solicitud_clases(clase);
    """,
    "solicitud_descripciones": """
        CREATE TABLE IF NOT EXISTS solicitud_descripciones (
            id                 SERIAL PRIMARY KEY,
            solicitud_numero   VARCHAR(64) NOT NULL REFERENCES solicitudes(solicitud_numero) ON DELETE CASCADE,
            clase              INTEGER, -- NULL = descripción general
            descripcion        TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_desc_clase ON solicitud_descripciones(clase);
    """
}

# Funciones auxiliares

def _connect_as_superuser(dbname=None):
    """Conexión al servidor con credenciales superuser (pg_superuser)."""
    return psycopg2.connect(
        host=PG_HOST,
        port=int(PG_PORT),
        dbname=dbname or PG_SUPERDB,
        user=PG_SUPERUSR,
        password=PG_SUPERPW
    )

def create_role_and_db():
    """Crea rol y base de datos si no existen."""
    logger.info("Conectando como superuser a %s", PG_SUPERDB)
    conn = _connect_as_superuser()
    conn.autocommit = True
    cur = conn.cursor()

    # 1) Crear rol si no existe
    try:
        cur.execute(sql.SQL("CREATE ROLE {rol} WITH LOGIN PASSWORD {pw};").format(
            rol=sql.Identifier(NEW_OWNER),
            pw=sql.Literal(NEW_OW_PW)
        ))
        logger.info("Rol %s creado.", NEW_OWNER)
    except psycopg2.errors.DuplicateObject:
        conn.rollback()
        logger.info("Rol %s ya existe.", NEW_OWNER)


    # 2) Crear base de datos si no existe
    cur.execute("SELECT 1 FROM pg_database WHERE datname = %s;", [NEW_DB])
    if not cur.fetchone():
        logger.info("Creando base de datos '%s'...", NEW_DB)
        cur.execute(sql.SQL(
            "CREATE DATABASE {db} OWNER {owner} ENCODING 'UTF8' LC_COLLATE 'en_US.UTF-8' LC_CTYPE 'en_US.UTF-8' TEMPLATE template0;"
        ).format(db=sql.Identifier(NEW_DB), owner=sql.Identifier(NEW_OWNER)))
        logger.info("Base de datos creada: %s", NEW_DB)
    else:
        logger.info("Base de datos '%s' ya existe.", NEW_DB)

    cur.close()
    conn.close()

def create_tables():
    """Crea tablas en la base de datos nueva conectando como new owner."""
    logger.info("Conectando a %s como %s para crear tablas...", NEW_DB, NEW_OWNER)
    conn = psycopg2.connect(host=PG_HOST, port=int(PG_PORT), dbname=NEW_DB, user=NEW_OWNER, password=NEW_OW_PW)
    cur = conn.cursor()
    for name, ddl in DDL_TABLES.items():
        logger.info("Creando tabla %s...", name)
        cur.execute(ddl)
    conn.commit()
    cur.close()
    conn.close()
    logger.info("Tablas creadas o verificadas correctamente.")

def parse_date(value):
    """Parsea fecha en formato ISO (YYYY-MM-DD) o None."""
    if not value:
        return None
    try:
        # Acepta 'YYYY-MM-DD' u otros ISO-like; nos quedamos con date
        return date.fromisoformat(value[:10])
    except Exception:
        return None

def load_json_to_db(json_path):
    """Carga el JSON en la base creada. Hace upsert en solicitantes y solicitudes;
       reemplaza clases y descripciones para cada solicitud."""
    logger.info("Leyendo JSON: %s", json_path)
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError("El JSON raíz debe ser una lista de objetos (solicitudes).")

    conn = psycopg2.connect(host=PG_HOST, port=int(PG_PORT), dbname=NEW_DB, user=NEW_OWNER, password=NEW_OW_PW)
    cur = conn.cursor()
    total = 0
    for item in data:
        total += 1
        num = str(item.get("solicitud_numero") or "").strip()
        if not num:
            logger.warning("Registro sin 'solicitud_numero', se saltea: %s", item)
            continue

        # --- Upsert solicitante por cedula ---
        sol_data = item.get("solicitante") or {}
        cedula = str(sol_data.get("cedula") or "").strip()
        nombre = sol_data.get("nombre")
        estado_civil = sol_data.get("estado_civil")
        domicilio = sol_data.get("domicilio")

        if cedula:
            cur.execute("""
                INSERT INTO solicitantes (nombre, estado_civil, cedula, domicilio)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (cedula) DO UPDATE SET
                    nombre = EXCLUDED.nombre,
                    estado_civil = EXCLUDED.estado_civil,
                    domicilio = EXCLUDED.domicilio
                RETURNING id;
            """, (nombre, estado_civil, cedula, domicilio))
            solicitante_id = cur.fetchone()[0]
        else:
            # Si no hay cedula, creamos solicitante temporal (no recomendado) - usamos NULL en cedula + generamos row
            cur.execute("""
                INSERT INTO solicitantes (nombre, estado_civil, cedula, domicilio)
                VALUES (%s, %s, %s, %s)
                RETURNING id;
            """, (nombre, estado_civil, None, domicilio))
            solicitante_id = cur.fetchone()[0]

        # --- Upsert solicitud ---
        tipo_marca = item.get("tipo_marca")
        reservas = item.get("reservas")
        fecha_presentacion = parse_date(item.get("fecha_presentacion"))
        fecha_publicacion = parse_date(item.get("fecha_publicacion"))
        registrador = item.get("registrador")
        codigo_interno = item.get("codigo_interno")

        cur.execute("""
            INSERT INTO solicitudes (solicitud_numero, solicitante_id, tipo_marca, reservas,
                                     fecha_presentacion, fecha_publicacion, registrador, codigo_interno)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (solicitud_numero) DO UPDATE SET
                solicitante_id = EXCLUDED.solicitante_id,
                tipo_marca = COALESCE(EXCLUDED.tipo_marca, solicitudes.tipo_marca),
                reservas = COALESCE(EXCLUDED.reservas, solicitudes.reservas),
                fecha_presentacion = COALESCE(EXCLUDED.fecha_presentacion, solicitudes.fecha_presentacion),
                fecha_publicacion = COALESCE(EXCLUDED.fecha_publicacion, solicitudes.fecha_publicacion),
                registrador = COALESCE(EXCLUDED.registrador, solicitudes.registrador),
                codigo_interno = COALESCE(EXCLUDED.codigo_interno, solicitudes.codigo_interno)
            RETURNING solicitud_numero;
        """, (num, solicitante_id, tipo_marca, reservas, fecha_presentacion, fecha_publicacion, registrador, codigo_interno))
        cur.fetchone()

        # --- Reemplazar clases y descripciones para esta solicitud ---
        cur.execute("DELETE FROM solicitud_clases WHERE solicitud_numero = %s;", (num,))
        cur.execute("DELETE FROM solicitud_descripciones WHERE solicitud_numero = %s;", (num,))

        # Clases: lista de enteros
        clases = item.get("clases") or []
        clases_to_insert = []
        for c in clases:
            try:
                clases_to_insert.append((num, int(c)))
            except Exception:
                logger.warning("Clase inválida para %s: %r", num, c)
        if clases_to_insert:
            cur.executemany("INSERT INTO solicitud_clases (solicitud_numero, clase) VALUES (%s, %s) ON CONFLICT DO NOTHING;", clases_to_insert)

        # Descripciones: puede ser dict (con claves '20','40', 'general', etc.) o string
        desc = item.get("descripcion")
        if isinstance(desc, dict):
            desc_rows = []
            for k, v in desc.items():
                if v is None:
                    continue
                if isinstance(k, str) and k.isdigit():
                    clase_val = int(k)
                else:
                    clase_val = None
                text = str(v).strip()
                if text:
                    desc_rows.append((num, clase_val, text))
            if desc_rows:
                cur.executemany("INSERT INTO solicitud_descripciones (solicitud_numero, clase, descripcion) VALUES (%s, %s, %s);", desc_rows)
        else:
            # Si viene string u otro, lo guardamos como general
            if desc:
                cur.execute("INSERT INTO solicitud_descripciones (solicitud_numero, clase, descripcion) VALUES (%s, %s, %s);", (num, None, str(desc)))

        # Commit cada N registros para no mantener transacción gigante en datasets grandes
        if total % 1000 == 0:
            conn.commit()
            logger.info("Procesados %d registros (autocommit parcial).", total)

    conn.commit()
    cur.close()
    conn.close()
    logger.info("Carga finalizada. Total procesado: %d", total)

# Función principal con argparse

def main():
    parser = argparse.ArgumentParser(description="Crear BD/tablas y cargar JSON de solicitudes en PostgreSQL.")
    parser.add_argument(
        "--json",
        required=False,
        help="Ruta al archivo JSON con las solicitudes (lista). Si no se indica, se usará 'solicitudes.json' en la misma carpeta."
    )
    args = parser.parse_args()

    # Si no se pasa --json, usar solicitudes.json en la misma carpeta
    if args.json:
        json_path = args.json
    else:
        import os
        script_dir = os.path.dirname(os.path.abspath(__file__))
        json_path = os.path.join(script_dir, "solicitudes.json")
        print(f"No se indicó --json, se usará el archivo por defecto: {json_path}")

    # 1) Crear rol y base de datos (si no existen)
    create_role_and_db()
    # 2) Crear tablas dentro de la nueva DB (con el rol/new owner)
    create_tables()
    # 3) Cargar el JSON en la DB
    load_json_to_db(json_path)

# Ejecutar main si es script principal

if __name__ == "__main__":
    main()
