from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
import os
import pyodbc
from dotenv import load_dotenv, find_dotenv
from datetime import datetime

# Load environment variables from root .env
load_dotenv(find_dotenv())

app = Flask(__name__, static_folder="static", template_folder="templates")
CORS(app)

# Database configuration from .env
# Permitir nombres específicos para Intranet si existen; si no, usar los genéricos
DB_HOST = os.getenv("DB_HOST")
DB_PORT = os.getenv("DB_PORT")
intranet_server = os.getenv("DB_SERVER_INTRANET") or os.getenv("DB_SERVER") or DB_HOST
if intranet_server and DB_PORT and "," not in intranet_server:
    intranet_server = f"{intranet_server},{DB_PORT}"
DB_SERVER = intranet_server
DB_NAME = os.getenv("DB_NAME_INTRANET") or os.getenv("DB_NAME")
DB_USER = os.getenv("DB_USER_INTRANET") or os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD_INTRANET") or os.getenv("DB_PASSWORD")
USE_WINDOWS_AUTH = (os.getenv("USE_WINDOWS_AUTH_INTRANET") or os.getenv("USE_WINDOWS_AUTH", "False")).lower() == "true"
DB_SCHEMA = os.getenv("DB_SCHEMA", "dbo")
DB_TABLE = os.getenv("DB_TABLE", "IngresosPlanchas")

# Configuración BD Testing (segundo origen)
TEST_DB_HOST = os.getenv("TEST_DB_HOST") or os.getenv("DB_HOST")
TEST_DB_PORT = os.getenv("TEST_DB_PORT") or os.getenv("DB_PORT")
_testing_server = os.getenv("TEST_DB_SERVER") or os.getenv("DB_SERVER_TESTING") or os.getenv("DB_SERVER") or TEST_DB_HOST
# Si el servidor incluye instancia nombrada (\\), no concatenar puerto
if _testing_server and TEST_DB_PORT and "," not in _testing_server and "\\" not in _testing_server:
    _testing_server = f"{_testing_server},{TEST_DB_PORT}"
TEST_DB_SERVER = _testing_server
TEST_DB_NAME = os.getenv("TEST_DB_NAME") or os.getenv("DB_NAME_TESTING") or os.getenv("DB_NAME")
TEST_DB_USER = os.getenv("TEST_DB_USER") or os.getenv("DB_USER_TESTING") or os.getenv("DB_USER")
TEST_DB_PASSWORD = os.getenv("TEST_DB_PASSWORD") or os.getenv("DB_PASSWORD_TESTING") or os.getenv("DB_PASSWORD")
TEST_USE_WINDOWS_AUTH = (os.getenv("TEST_USE_WINDOWS_AUTH") or os.getenv("USE_WINDOWS_AUTH_TESTING") or os.getenv("USE_WINDOWS_AUTH", "False")).lower() == "true"
TEST_DB_SCHEMA = os.getenv("TEST_DB_SCHEMA", DB_SCHEMA)
TEST_DB_TABLE = os.getenv("TEST_DB_TABLE", DB_TABLE)
TEST_DB_LOGIN_TIMEOUT = int(os.getenv("TEST_DB_LOGIN_TIMEOUT", "2"))

# Attempt to build a robust connection string for SQL Server
# Usar solo ODBC Driver 17
POSSIBLE_DRIVERS = [
    "ODBC Driver 17 for SQL Server",
]


def _get_connection_generic(server, dbname, user, password, use_windows_auth, login_timeout=None):
    last_error = None
    for driver in POSSIBLE_DRIVERS:
        try:
            if use_windows_auth:
                conn_str = (
                    f"DRIVER={{{driver}}};"
                    f"SERVER={server};"
                    f"DATABASE={dbname};"
                    "Trusted_Connection=yes;"
                    "Encrypt=no;"
                )
            else:
                conn_str = (
                    f"DRIVER={{{driver}}};"
                    f"SERVER={server};"
                    f"DATABASE={dbname};"
                    f"UID={user};PWD={password};"
                    "Encrypt=no;"
                )
            conn = pyodbc.connect(conn_str, timeout=login_timeout) if login_timeout is not None else pyodbc.connect(conn_str)
            return conn
        except Exception as e:
            last_error = e
            continue
    raise RuntimeError(f"No se pudo conectar a SQL Server. Último error: {last_error}")


def get_connection():
    # Intranet (por compatibilidad)
    return _get_connection_generic(DB_SERVER, DB_NAME, DB_USER, DB_PASSWORD, USE_WINDOWS_AUTH)


def get_connection_testing():
    # Testing
    return _get_connection_generic(TEST_DB_SERVER, TEST_DB_NAME, TEST_DB_USER, TEST_DB_PASSWORD, TEST_USE_WINDOWS_AUTH, login_timeout=TEST_DB_LOGIN_TIMEOUT)

# Auto-crea/verifica la tabla con esquema
def ensure_table_exists():
    try:
        full_table = f"{DB_SCHEMA}.{DB_TABLE}"
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(
            f"""
IF OBJECT_ID(N'{full_table}', N'U') IS NULL
BEGIN
    CREATE TABLE {full_table} (
        IdIngresoPlancha INT IDENTITY(1,1) PRIMARY KEY,
        OT NVARCHAR(200) NOT NULL,
        Plancha NVARCHAR(100) NOT NULL,
        Pliego INT NOT NULL,
        Lado NVARCHAR(50) NOT NULL,
        Color NVARCHAR(50) NOT NULL,
        FechaCreacion DATETIME NOT NULL DEFAULT (GETDATE())
    );
END
            """
        )
        conn.commit()
        cursor.close()
        conn.close()
    except Exception:
        # Si no hay permisos para crear/verificar, lo ignoramos
        pass

    # Testing: verificar/crear con columna TipoIngreso
    try:
        full_table_test = f"{TEST_DB_SCHEMA}.{TEST_DB_TABLE}"
        conn2 = get_connection_testing()
        cur2 = conn2.cursor()
        cur2.execute(
            f"""
IF OBJECT_ID(N'{full_table_test}', N'U') IS NULL
BEGIN
    CREATE TABLE {full_table_test} (
        IdIngresoPlancha INT IDENTITY(1,1) PRIMARY KEY,
        OT NVARCHAR(200) NOT NULL,
        Plancha NVARCHAR(100) NOT NULL,
        Pliego INT NOT NULL,
        Lado NVARCHAR(50) NOT NULL,
        Color NVARCHAR(50) NOT NULL,
        FechaCreacion DATETIME NOT NULL DEFAULT (GETDATE()),
        TipoIngreso NVARCHAR(50) NULL
    );
END

-- Asegurar columna TipoIngreso exista si la tabla ya estaba creada
IF COL_LENGTH('{full_table_test}', 'TipoIngreso') IS NULL
BEGIN
    ALTER TABLE {full_table_test} ADD TipoIngreso NVARCHAR(50) NULL;
END
            """
        )
        conn2.commit()
        cur2.close()
        conn2.close()
    except Exception:
        pass


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/health")
def health():
    status = {"intranet": None, "testing": None}
    intranet_err = None
    testing_err = None
    
    # Información de configuración
    config_info = {
        "intranet_server": DB_SERVER,
        "intranet_database": DB_NAME,
        "testing_server": TEST_DB_SERVER,
        "testing_database": TEST_DB_NAME,
        "testing_auth": "Windows Authentication" if TEST_USE_WINDOWS_AUTH else "SQL Server Authentication"
    }
    
    # Test conexión Intranet
    try:
        print(f"[HEALTH] Probando conexión Intranet: {DB_SERVER}")
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT 1")
        cursor.fetchone()
        cursor.close()
        conn.close()
        status["intranet"] = "ok"
        print(f"[HEALTH] Conexión Intranet exitosa")
    except Exception as e:
        status["intranet"] = "error"
        intranet_err = str(e)
        print(f"[HEALTH] Error conexión Intranet: {e}")
    
    # Test conexión Testing
    try:
        print(f"[HEALTH] Probando conexión Testing: {TEST_DB_SERVER}")
        conn2 = get_connection_testing()
        cursor2 = conn2.cursor()
        cursor2.execute("SELECT 1")
        cursor2.fetchone()
        cursor2.close()
        conn2.close()
        status["testing"] = "ok"
        print(f"[HEALTH] Conexión Testing exitosa")
    except Exception as e:
        status["testing"] = "error"
        testing_err = str(e)
        print(f"[HEALTH] Error conexión Testing: {e}")
    
    http_code = 200 if status["intranet"] == "ok" else 500
    
    response_data = {
        "status": status, 
        "config": config_info,
        "intranet_error": intranet_err, 
        "testing_error": testing_err
    }
    
    return jsonify(response_data), http_code


@app.route("/api/ingresos", methods=["POST"])
def crear_ingreso():
    data = request.get_json(force=True)
    debug_info = {"step": "inicio", "data_received": data}
    
    # Campos esperados
    ot = data.get("OT")
    plancha = data.get("Plancha")
    pliego = data.get("Pliego")
    lado = data.get("Lado")
    color = data.get("Color")
    fecha_creacion = data.get("FechaCreacion")

    if not fecha_creacion:
        fecha_creacion = datetime.now()
    else:
        # Si viene como string, convertir a datetime
        if isinstance(fecha_creacion, str):
            try:
                fecha_creacion = datetime.strptime(fecha_creacion, "%Y-%m-%d %H:%M:%S")
            except:
                fecha_creacion = datetime.now()

    # Validaciones básicas
    required = {"OT": ot, "Plancha": plancha, "Pliego": pliego, "Lado": lado, "Color": color}
    faltantes = [k for k, v in required.items() if v in (None, "")]
    if faltantes:
        return jsonify({"ok": False, "message": f"Faltan campos: {', '.join(faltantes)}", "debug": debug_info}), 400

    debug_info["step"] = "validacion_ok"
    
    ensure_table_exists()

    # Convertir Pliego a entero de forma segura
    try:
        pliego_int = int(pliego)
    except Exception:
        digits = ''.join(ch for ch in str(pliego) if ch.isdigit())
        pliego_int = int(digits) if digits else 0

    debug_info["pliego_convertido"] = pliego_int

    # 1) Insertar en Intranet
    intranet_ok = False
    intranet_error = None
    debug_info["step"] = "intentando_intranet"
    
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(
            f"""
            INSERT INTO {DB_SCHEMA}.{DB_TABLE} (OT, Plancha, Pliego, Lado, Color, FechaCreacion)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (str(ot).strip(), str(plancha).strip(), pliego_int, str(lado).strip(), str(color).strip(), fecha_creacion)
        )
        conn.commit()
        cursor.close()
        conn.close()
        intranet_ok = True
        debug_info["intranet_result"] = "SUCCESS"
    except Exception as e:
        intranet_error = str(e)
        intranet_ok = False
        debug_info["intranet_result"] = f"ERROR: {intranet_error}"

    # 2) Insertar en Testing con TipoIngreso
    tipo_ingreso = "Ingreso Online" if intranet_ok else "Ingreso Offline"
    debug_info["step"] = "intentando_testing"
    debug_info["testing_config"] = {
        "server": TEST_DB_SERVER,
        "database": TEST_DB_NAME,
        "windows_auth": TEST_USE_WINDOWS_AUTH,
        "schema": TEST_DB_SCHEMA,
        "table": TEST_DB_TABLE
    }
    
    testing_ok = False
    testing_error = None
    
    try:
        debug_info["testing_connection_attempt"] = "iniciando"
        conn2 = get_connection_testing()
        debug_info["testing_connection_attempt"] = "exitosa"
        
        cur2 = conn2.cursor()
        debug_info["testing_cursor"] = "creado"
        
        sql_query = f"""
            INSERT INTO {TEST_DB_SCHEMA}.{TEST_DB_TABLE} (OT, Plancha, Pliego, Lado, Color, FechaCreacion, TipoIngreso)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """
        debug_info["testing_sql"] = sql_query
        
        # Formatear fecha correctamente para SQL Server
        fecha_sql = fecha_creacion.strftime("%Y-%m-%d %H:%M:%S") if isinstance(fecha_creacion, datetime) else str(fecha_creacion)
        debug_info["testing_params"] = [str(ot).strip(), str(plancha).strip(), pliego_int, str(lado).strip(), str(color).strip(), fecha_sql, tipo_ingreso]
        
        cur2.execute(sql_query, debug_info["testing_params"])
        debug_info["testing_execute"] = "exitoso"
        
        conn2.commit()
        debug_info["testing_commit"] = "exitoso"
        
        cur2.close()
        conn2.close()
        testing_ok = True
        debug_info["testing_result"] = "SUCCESS"
        
    except Exception as e:
        testing_error = str(e)
        testing_ok = False
        debug_info["testing_result"] = f"ERROR: {testing_error}"
        debug_info["testing_error_type"] = type(e).__name__

    # Preparar respuesta con información de debugging
    response_data = {
        "ok": intranet_ok or testing_ok,
        "tipo": tipo_ingreso,
        "intranet_success": intranet_ok,
        "testing_success": testing_ok,
        "debug": debug_info
    }
    
    if intranet_error:
        response_data["intranet_error"] = intranet_error
    if testing_error:
        response_data["testing_error"] = testing_error

    # Determinar código de estado HTTP
    if testing_ok:
        return jsonify(response_data), 200
    else:
        return jsonify(response_data), 500


@app.route("/api/ingresos", methods=["GET"])
def listar_ingresos():
    try:
        ensure_table_exists()
        # Intranet como fuente principal de lectura
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT TOP 50 IdIngresoPlancha, OT, Plancha, Pliego, Lado, Color, FechaCreacion
            FROM {DB_SCHEMA}.{DB_TABLE}
            ORDER BY IdIngresoPlancha DESC
            """
        )
        rows = cursor.fetchall()
        cursor.close()
        conn.close()
        cols = ["IdIngresoPlancha", "OT", "Plancha", "Pliego", "Lado", "Color", "FechaCreacion"]
        data = [dict(zip(cols, row)) for row in rows]
        return jsonify({"ok": True, "data": data})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    app.run(host="0.0.0.0", port=port)