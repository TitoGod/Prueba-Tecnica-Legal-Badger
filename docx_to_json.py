import docx
import re
import json
from typing import List, Dict, Any

# Funciones auxiliares

def normalizar_fecha(texto_fecha: str) -> str:
    """
    Convierte una fecha en formato español al formato ISO (YYYY-MM-DD).
    
    Args:
        texto_fecha (str): Fecha en formato español (ej: "7 de agosto de 2025")
        
    Returns:
        str: Fecha en formato ISO (YYYY-MM-DD) o None si no se puede convertir
    """
    meses = {
        "enero": "01", "febrero": "02", "marzo": "03", "abril": "04",
        "mayo": "05", "junio": "06", "julio": "07", "agosto": "08",
        "septiembre": "09", "octubre": "10", "noviembre": "11", "diciembre": "12"
    }
    
    match = re.search(r"(\d{1,2}) de (\w+) de (\d{4})", texto_fecha.lower())
    if match:
        dia, mes, anio = match.groups()
        mes_numero = meses.get(mes)
        if mes_numero:
            return f"{anio}-{mes_numero}-{int(dia):02d}"
    return None

def extraer_nombre_y_estado_civil(texto: str) -> Dict[str, str]:
    """
    Extrae el nombre y estado civil del solicitante del texto de la solicitud.
    Solo devuelve estados civiles válidos: soltero/a, casado/a, divorciado/a, viudo/a, mayor de edad, vecino.
    
    Args:
        texto (str): Texto completo de la solicitud
        
    Returns:
        Dict: Diccionario con nombre y estado civil normalizado
    """
    # Estados civiles válidos (en minúsculas para comparación)
    estados_civiles_validos = {
        'soltero', 'soltera', 'casado', 'casada', 
        'divorciado', 'divorciada', 'viudo', 'viuda',
        'mayor de edad', 'vecino'
    }
    
    # Patrón para extraer nombre y lo que sigue después de la coma
    nombre_match = re.search(r"—([^,]+),\s*([^,]*)", texto)
    
    if not nombre_match:
        return {"nombre": "", "estado_civil": "no especificado"}
    
    nombre = nombre_match.group(1).strip()
    posible_estado_civil = nombre_match.group(2).strip().lower()
    
    # Verificar si el texto extraído es un estado civil válido
    estado_civil = "no especificado"
    
    # Buscar estados civiles válidos en el texto
    for estado_valido in estados_civiles_validos:
        if estado_valido in posible_estado_civil:
            estado_civil = estado_valido
            break
    
    # Si no encontramos un estado civil válido, buscar en el nombre completo
    if estado_civil == "no especificado":
        for estado_valido in estados_civiles_validos:
            if estado_valido in nombre.lower():
                estado_civil = estado_valido
                # Limpiar el estado civil del nombre
                nombre = re.sub(rf",?\s*{estado_valido}", "", nombre, flags=re.IGNORECASE).strip()
                break
    
    return {
        "nombre": nombre,
        "estado_civil": estado_civil
    }

def extraer_cedula(texto: str) -> str:
    """
    Extrae el número de cédula del texto de la solicitud.
    
    Args:
        texto (str): Texto completo de la solicitud
        
    Returns:
        str: Número de cédula o None si no se encuentra
    """
    cedula_match = re.search(r"c[eé]dula(?: de identidad| jur[ií]dica| de residencia)?\s*N?[°º]?\s*([\d-]+)", texto, re.IGNORECASE)
    return cedula_match.group(1) if cedula_match else None

def extraer_domicilio(texto: str) -> str:
    """
    Extrae el domicilio del solicitante del texto de la solicitud.
    
    Args:
        texto (str): Texto completo de la solicitud
        
    Returns:
        str: Domicilio o None si no se encuentra
    """
    domicilio_match = re.search(r"domicilio en (.*?)(?:, solicita| solicita)", texto)
    return domicilio_match.group(1).strip() if domicilio_match else None

def extraer_tipo_marca(texto: str) -> str:
    """
    Extrae el tipo de marca del texto de la solicitud.
    
    Args:
        texto (str): Texto completo de la solicitud
        
    Returns:
        str: Tipo de marca o None si no se encuentra
    """
    tipo_match = re.search(
        r"solicita la inscripción(?: de: .+?)? como ([^.]+?)(?: en clase|\sen clase\(s\)|\.)",
        texto,
        re.I
    )
    return tipo_match.group(1).strip() if tipo_match else None

def extraer_clases(texto: str) -> List[int]:
    """
    Extrae las clases de la marca del texto de la solicitud.
    
    Args:
        texto (str): Texto completo de la solicitud
        
    Returns:
        List[int]: Lista de clases o lista vacía si no se encuentran
    """
    clases = re.findall(r"clase(?:s)?:?\s*(\d+)", texto)
    return [int(c) for c in clases] if clases else []

def extraer_descripcion(texto: str) -> Dict[str, str]:
    """
    Extrae la descripción de la marca del texto de la solicitud.
    """
    desc_match = re.search(
        r"(Para .*?)(?:Reservas:|Fecha:|Presentada el:|San José:|$)",
        texto,
        re.S | re.I,
    )
    if not desc_match:
        return {}
    
    descripcion_texto = desc_match.group(1).strip()
    
    # Limpieza del encabezado: "Para proteger y distinguir lo siguiente:", "Para promocionar...", etc.
    descripcion_texto = re.sub(r"^Para[^:]*:\s*", "", descripcion_texto, flags=re.I)
    
    # Buscamos descripciones por clase
    desc_clases = re.findall(r"en clase\s*(\d+):\s*([^;.\n]+)", descripcion_texto, re.I)
    
    if desc_clases:
        return {c: d.strip() for c, d in desc_clases}
    else:
        return {"general": descripcion_texto}

def extraer_reservas(texto: str) -> str:
    """
    Extrae las reservas de la marca del texto de la solicitud.
    Elimina la parte repetitiva "De conformidad con el artículo..." (case-insensitive) 
    y normaliza a "No hay" cuando no hay información específica.
    
    Args:
        texto (str): Texto completo de la solicitud
        
    Returns:
        str: Reservas limpias o "No hay" si no hay información específica
    """
    reservas_match = re.search(r"Reservas:(.*?)(?:Fecha:|San José:|$)", texto, re.S | re.I)
    
    if not reservas_match:
        return "No hay"
    
    reservas_texto = reservas_match.group(1).strip()
    
    # Eliminar la parte repetitiva sobre conformidad con el artículo (case-insensitive)
    # Esta parte puede aparecer de diferentes formas, así que usamos un patrón amplio
    reservas_limpias = re.sub(
        r"[.,]?\s*[Dd]e conformidad con el (?:artículo|art)\.?\s*\d+.+$", 
        "", 
        reservas_texto,
        flags=re.I
    ).strip()
    
    # Si después de limpiar queda vacío o solo tiene "No hay" con variaciones
    if not reservas_limpias or re.match(r"no\s+hay[.:]?", reservas_limpias, re.I):
        return "No hay"
    
    # Limpiar posibles puntos o comas al final
    reservas_limpias = re.sub(r"[.,]\s*$", "", reservas_limpias)
    
    return reservas_limpias

def extraer_fechas(texto: str) -> Dict[str, str]:
    """
    Extrae las fechas de presentación y publicación del texto de la solicitud.
    
    Args:
        texto (str): Texto completo de la solicitud
        
    Returns:
        Dict: Diccionario con fecha_presentacion y fecha_publicacion
    """
    fecha_pub_match = re.search(r"Fecha:\s*(\d{1,2} de \w+ de \d{4})", texto)
    fecha_pres_match = re.search(r"Presentada el:? (\d{1,2} de \w+ de \d{4})", texto)
    
    return {
        "fecha_publicacion": normalizar_fecha(fecha_pub_match.group(1)) if fecha_pub_match else None,
        "fecha_presentacion": normalizar_fecha(fecha_pres_match.group(1)) if fecha_pres_match else None
    }

def extraer_registrador_y_codigo(texto: str) -> Dict[str, str]:
    """
    Extrae el nombre del registrador y el código interno del texto de la solicitud.
    Maneja variaciones como "Registrador(a)" y "Registradora".
    
    Args:
        texto (str): Texto completo de la solicitud
        
    Returns:
        Dict: Diccionario con registrador y codigo_interno (cadenas vacías si no se encuentra)
    """
    # Busca el patrón al final del texto donde normalmente aparece esta información
    pattern = r"—([A-Za-záéíóúñ\s]+),\s*Registrador(?:\(a\))?\.?—\(\s*([A-Z0-9]+)\s*\)\.?$"
    
    # Buscar en todo el texto, no solo al final
    reg_match = re.search(pattern, texto)
    
    if reg_match:
        return {
            "registrador": reg_match.group(1).strip(),
            "codigo_interno": reg_match.group(2).strip()
        }
    
    # Intentar con el patrón alternativo para "Registradora"
    pattern_alt = r"—([A-Za-záéíóúñ\s]+),\s*Registradora\.?—\(\s*([A-Z0-9]+)\s*\)\.?$"
    reg_match_alt = re.search(pattern_alt, texto)
    
    if reg_match_alt:
        return {
            "registrador": reg_match_alt.group(1).strip(),
            "codigo_interno": reg_match_alt.group(2).strip()
        }
    
    # Si no se encuentra ninguno de los patrones, intentar un patrón más flexible
    pattern_flexible = r"—([A-Za-záéíóúñ\s]+),\s*Registrador[^.]*?—\(\s*([A-Z0-9]+)\s*\)"
    reg_match_flexible = re.search(pattern_flexible, texto)
    
    if reg_match_flexible:
        return {
            "registrador": reg_match_flexible.group(1).strip(),
            "codigo_interno": reg_match_flexible.group(2).strip()
        }
    
    # Último intento: buscar solo el código IN (más simple)
    codigo_match = re.search(r"\(([A-Z]+\d+)\)", texto)
    if codigo_match:
        # Intentar encontrar el nombre del registrador cerca del código
        nombre_match = re.search(r"—([A-Za-záéíóúñ\s]+),", texto)
        if nombre_match:
            return {
                "registrador": nombre_match.group(1).strip(),
                "codigo_interno": codigo_match.group(1).strip()
            }
        return {
            "registrador": "",
            "codigo_interno": codigo_match.group(1).strip()
        }
    
    # Si no se encuentra nada, devolver cadenas vacías
    return {"registrador": "", "codigo_interno": ""}

def procesar_solicitud(texto_solicitud: str) -> Dict[str, Any]:
    """
    Procesa el texto de una solicitud y extrae toda la información relevante.
    
    Args:
        texto_solicitud (str): Texto completo de una solicitud
        
    Returns:
        Dict: Diccionario con toda la información estructurada de la solicitud
    """
    # Extraer número de solicitud
    num_match = re.match(r"(\d{4}-\d+)", texto_solicitud)
    solicitud_numero = num_match.group(1) if num_match else None
    
    # Extraer información del solicitante
    info_solicitante = extraer_nombre_y_estado_civil(texto_solicitud)
    cedula = extraer_cedula(texto_solicitud)
    domicilio = extraer_domicilio(texto_solicitud)
    
    # Extraer información de la marca
    tipo_marca = extraer_tipo_marca(texto_solicitud)
    clases = extraer_clases(texto_solicitud)
    descripcion = extraer_descripcion(texto_solicitud)
    reservas = extraer_reservas(texto_solicitud)
    
    # Extraer fechas
    fechas = extraer_fechas(texto_solicitud)
    
    # Extraer registrador y código interno
    info_registrador = extraer_registrador_y_codigo(texto_solicitud)
    
    # Estructurar la información
    return {
        "solicitud_numero": solicitud_numero,
        "solicitante": {
            "nombre": info_solicitante["nombre"],
            "estado_civil": info_solicitante["estado_civil"],
            "cedula": cedula,
            "domicilio": domicilio
        },
        "tipo_marca": tipo_marca,
        "clases": clases,
        "descripcion": descripcion,
        "reservas": reservas,
        "fecha_presentacion": fechas["fecha_presentacion"],
        "fecha_publicacion": fechas["fecha_publicacion"],
        "registrador": info_registrador["registrador"],
        "codigo_interno": info_registrador["codigo_interno"]
    }

def procesar_documento(ruta_documento: str) -> List[Dict[str, Any]]:
    """
    Procesa un documento de Word con solicitudes de marcas y extrae la información.
    
    Args:
        ruta_documento (str): Ruta al documento de Word
        
    Returns:
        List[Dict]: Lista de diccionarios con la información de cada solicitud
    """
    # Cargar documento Word
    doc = docx.Document(ruta_documento)
    texto = "\n".join([p.text for p in doc.paragraphs])
    
    # Dividir en solicitudes
    solicitudes = re.split(r"Solicitud\s+N[º°]?\s*", texto)[1:]  # quitar primer split vacío
    
    # Procesar cada solicitud
    registros = []
    for solicitud in solicitudes:
        registro = procesar_solicitud(solicitud)
        registros.append(registro)
    
    return registros

def guardar_json(datos: List[Dict[str, Any]], ruta_salida: str) -> None:
    """
    Guarda los datos en un archivo JSON.
    
    Args:
        datos (List[Dict]): Datos a guardar
        ruta_salida (str): Ruta del archivo JSON de salida
    """
    with open(ruta_salida, "w", encoding="utf-8") as f:
        json.dump(datos, f, indent=4, ensure_ascii=False)

# Función principal

def main():
    """
    Función principal que ejecuta el procesamiento completo.
    """
    # Configuración
    ruta_documento = "C:/Users/Dario/Desktop/Prueba Técnica Legal Badger/Prueba técnica - Henry.docx"
    ruta_salida = "solicitudes.json"
    
    try:
        # Procesar documento
        print("Procesando documento...")
        registros = procesar_documento(ruta_documento)
        
        # Guardar resultados
        guardar_json(registros, ruta_salida)
        
        # Mostrar resumen
        print(f"✅ Archivo {ruta_salida} generado con éxito")
        print(f"📄 Se procesaron {len(registros)} solicitudes")
        
    except Exception as e:
        print(f"❌ Error al procesar el documento: {e}")

if __name__ == "__main__":
    main()