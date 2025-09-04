Claro, aquí tienes un ejemplo de README profesional y claro para tu repositorio de GitHub basado en tu estructura y objetivo:

---

# Prueba Técnica Legal Badger

Este repositorio contiene la implementación de una prueba técnica para **Legal Badger**, cuyo objetivo es extraer información de un archivo de texto plano (`.docx`), estructurarla en formato JSON y cargarla en una base de datos **PostgreSQL**.

---

## Estructura del proyecto

```
Prueba Técnica Legal Badger/
│
├─ .env                        # Variables de entorno para la conexión a la base de datos
├─ env.example                  # Ejemplo de configuración de variables de entorno
├─ create_db_and_load_solicitudes.py
│   # Script para crear la base de datos, las tablas y cargar el JSON
├─ docx_to_json.py
│   # Script para extraer la información del .docx y generar el JSON
├─ Prueba técnica - Henry.docx  # Archivo de texto plano con las solicitudes
└─ solicitudes.json             # JSON generado a partir del .docx
```

---

## Requisitos

* Python 3.9+
* PostgreSQL
* Librerías de Python (instalables vía `pip`):

```bash
pip install -r requirements.txt
```

> Nota: Se recomienda crear un entorno virtual para manejar las dependencias.

---

## Configuración

1. Copiar el archivo `.env.example` y renombrarlo a `.env`.
2. Configurar las variables de entorno para la conexión a PostgreSQL:

```
DB_HOST=localhost
DB_PORT=5432
DB_NAME=legalbadger
DB_USER=tu_usuario
DB_PASSWORD=tu_contraseña
```

---

## Uso

### 1. Generar el JSON desde el archivo `.docx`

```bash
python docx_to_json.py
```

* Esto leerá el archivo `Prueba técnica - Henry.docx`.
* Extraerá la información de cada solicitud.
* Creará el archivo `solicitudes.json` estructurado para la base de datos.

---

### 2. Crear la base de datos y cargar los datos

```bash
python create_db_and_load_solicitudes.py
```

* Conecta a PostgreSQL usando las variables de entorno.
* Crea la base de datos y las tablas necesarias.
* Carga los datos desde `solicitudes.json` en las tablas correspondientes.

---

## Estructura del JSON

El JSON generado tiene la siguiente estructura general:

```json
[
  {
    "numero_solicitud": "12345",
    "tipo_marca": "Mixta",
    "denominacion": "Ejemplo",
    "clases": [20, 40],
    "descripcion": {
      "20": "Muebles de lujo",
      "40": "Fabricación de muebles de lujo por encargo"
    }
  },
  ...
]
```

> Nota: En caso de que no haya clases específicas, la descripción se guardará bajo `"general"`.

---

## Contribuciones

Este repositorio es una prueba técnica, por lo que no se aceptan contribuciones externas. Sin embargo, puedes usarlo como referencia para procesos de **ETL** y carga de datos en PostgreSQL desde archivos `.docx`.

---

## Autor

Mauro Diaz Ruffino

