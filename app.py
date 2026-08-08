import streamlit as st
import google.generativeai as genai
from docxtpl import DocxTemplate
import json
import re
import io
import os
import time
from datetime import datetime

# ==========================================================
# CONFIGURACIÓN - SOLO GOOGLE API KEY
# ==========================================================

try:
    API_KEY = st.secrets["GOOGLE_API_KEY"]
except:
    API_KEY = os.getenv("GOOGLE_API_KEY")
    if not API_KEY:
        st.error("❌ Falta la clave de API de Google. Configúrala en Secrets (Cloud) o en .env (local).")
        st.stop()

genai.configure(api_key=API_KEY)
model = genai.GenerativeModel('gemini-2.5-flash')

# ==========================================================
# FUNCIONES EXISTENTES (NO MODIFICAR)
# ==========================================================

def limpiar_y_parsear_json(respuesta_texto):
    """Elimina markdown y extrae el primer JSON válido."""
    texto = re.sub(r'```json\s*', '', respuesta_texto)
    texto = re.sub(r'```\s*', '', texto)
    match = re.search(r'(\{.*\})', texto, re.DOTALL)
    if not match:
        raise ValueError("No se encontró un objeto JSON en la respuesta")
    return json.loads(match.group(1))

def normalizar_listas(data):
    """Normaliza las listas según el formato esperado por la plantilla."""
    claves = {
        "ASISTENTES_REUNION": ["nombreasistentereu", "cargoasistentereunion"],
        "TEMAS_TRATADOS_N": ["tema", "responsablet"],
        "COMPROMISOS_DE_REUNION": ["compromiso", "resposablen", "fechac", "fechas"],
        "TEMAS_TRATADOS": ["tema", "desarrollo"],
        "COMPROMISOS_R": ["compromiso", "responsable", "fechaejecucion"],
    }
    for clave, campos in claves.items():
        lista = data.get(clave, [])
        if not isinstance(lista, list):
            lista = []
        for item in lista:
            for campo in campos:
                item.setdefault(campo, "N/A")
        data[clave.lower()] = lista
        if clave in data:
            del data[clave]
    return data

def extraer_con_gemini(texto, reintentos=3):
    """Versión original (no se usa, pero se mantiene por compatibilidad)."""
    prompt = f"""
    Analiza el siguiente texto y extrae la información para los siguientes campos. 
    Devuelve SOLO un JSON válido. Si no hay información, usa "N/A" o [] según corresponda.

    Campos esperados:
    FECHA, HORA_INICIO, HORA_FIN, CIUDAD, SEDE, LUGAR_REUNION, OBJETIVO_DE_LA_REUNION,
    TEMAS_TRATADOS, COMPROMISOS_R, TEMA_PROXIMA_REUNION, FECHA_PROXIMA_REUNION,
    ASISTENTES_REUNION, TEMAS_TRATADOS_N, DESARROLLO_DE_LA_REUNION_Y_CONCLUSIONES,
    OBJETIVO_DE_LA_REUNION_2, COMPROMISOS_DE_REUNION

    Instrucciones especificas:
    - {{FECHA}}: extrae la fecha de la reunión en formato DD/MM/AAAA.
    - {{HORA_INICIO}}: extrae la hora de inicio de la reunión en formato H:mm.
    - {{HORA_FIN}}: extrae la hora de fin de la reunión en formato H:mm.
    - {{CIUDAD}}: extrae la ciudad donde se llevó a cabo la reunión o evento.
    - {{SEDE}}: extrae la sede (oficina, edificio, empresa, etc.) donde se realizó la reunión.
    - {{LUGAR_REUNION}}: extrae el lugar donde se realizo la reunion.
    - {{OBJETIVO_DE_LA_REUNION}}: extrae el objetivo de la reunión explicado de forma clara y completa.
    - {{TEMAS_TRATADOS}}: LISTA de objetos JSON. Cada objeto: {{"tema": "...", "desarrollo": "..."}}
    - {{COMPROMISOS_R}}: LISTA de objetos JSON. Cada objeto: {{"compromiso": "...", "responsable": "...", "fechaejecucion": "DD/MM/AAAA"}}
    - {{TEMA_PROXIMA_REUNION}}: extrae el tema a tratar en la proxima reunion.
    - {{FECHA_PROXIMA_REUNION}}: extrae la fecha en la cual se va a realizar la proxima reunion.
    - {{ASISTENTES_REUNION}}: LISTA de objetos JSON. Cada objeto: {{"nombreasistentereu": "...", "cargoasistentereunion": "..."}}
    - {{TEMAS_TRATADOS_N}}: LISTA de objetos JSON. Cada objeto: {{"tema": "...", "responsablet": "..."}}
    - {{DESARROLLO_DE_LA_REUNION_Y_CONCLUSIONES}}: Redacta un texto con subtítulos en negrilla para cada tema tratado, más una conclusión general.
    - {{OBJETIVO_DE_LA_REUNION_2}}: extrae el objetivo de la reunión de forma clara, precisa y no extensa.
    - {{COMPROMISOS_DE_REUNION}}: LISTA de objetos JSON. Cada objeto: {{"compromiso": "...", "resposablen": "...", "fechac": "DD/MM/AAAA", "fechas": "DD/MM/AAAA"}}

    TEXTO:
    ---
    {texto}
    ---
    JSON:
    """
    for i in range(reintentos):
        try:
            respuesta = model.generate_content(prompt)
            datos = limpiar_y_parsear_json(respuesta.text)
            defaults = {
                "FECHA": "N/A",
                "HORA_INICIO": "N/A",
                "HORA_FIN": "N/A",
                "CIUDAD": "N/A",
                "SEDE": "N/A",
                "LUGAR_REUNION": "N/A",
                "OBJETIVO_DE_LA_REUNION": "N/A",
                "TEMA_PROXIMA_REUNION": "N/A",
                "FECHA_PROXIMA_REUNION": "N/A",
                "DESARROLLO_DE_LA_REUNION_Y_CONCLUSIONES": "N/A",
                "OBJETIVO_DE_LA_REUNION_2": "N/A"
            }
            for key, val in defaults.items():
                if key not in datos or not datos[key]:
                    datos[key] = val
            datos = normalizar_listas(datos)
            return datos
        except Exception as e:
            if i == reintentos - 1:
                raise RuntimeError(f"Falló tras {reintentos} intentos: {e}")
            time.sleep(1.5)
    return None

# ==========================================================
# NUEVAS FUNCIONES PARA ACTAS DETALLADAS (AGREGADAS)
# ==========================================================

def preprocesar_transcripcion(texto):
    """
    Limpia y estructura la transcripción para mejorar la extracción.
    - Elimina marcas de tiempo (Speaker 1: 00:00, etc.)
    - Elimina líneas vacías excesivas.
    - Normaliza espacios y saltos de línea.
    """
    texto = re.sub(r'Speaker\s*\d+:\s*\d+:\d+\s*', '', texto)
    texto = re.sub(r'\d+:\d+\s*', '', texto)
    lineas = texto.split('\n')
    lineas_filtradas = [l for l in lineas if l.strip() and not re.match(r'^[\d\s\-]+$', l.strip())]
    texto = '\n'.join(lineas_filtradas)
    texto = re.sub(r'\s+', ' ', texto).strip()
    return texto

def extraer_con_gemini_detallado(texto, reintentos=3):
    """
    Versión mejorada: pide a Gemini un análisis profundo.
    """
    prompt = f"""
    Eres un asistente experto en la redacción de actas de reunión. 
    A partir de la siguiente transcripción, extrae TODA la información relevante para generar un acta 
    EXTREMADAMENTE DETALLADA Y COMPLETA.

    IMPORTANTE: 
    - Parafrasea todo el diálogo. NUNCA copies textualmente.
    - Redacta en tercera persona (ej. "Se explicó...", "Se acordó...", "Se identificó...").
    - Documenta problemas, soluciones, decisiones y compromisos.
    - Si falta información, usa "N/A" o [] según corresponda.

    DEBES generar un JSON con los siguientes campos EXACTOS:

    1. "FECHA": (string) en formato DD/MM/AAAA.
    2. "HORA_INICIO": (string) en formato H:mm.
    3. "HORA_FIN": (string) en formato H:mm.
    4. "CIUDAD": (string).
    5. "SEDE": (string).
    6. "LUGAR_REUNION": (string).
    7. "OBJETIVO_DE_LA_REUNION": (string) párrafo completo y claro.
    8. "OBJETIVO_DE_LA_REUNION_2": (string) versión resumida y precisa.
    9. "TEMAS_TRATADOS": (lista de objetos) cada objeto con "tema" y "desarrollo".
       - "tema": título corto del tema.
       - "desarrollo": narrativa extensa que incluya: contexto del problema, discusión (con argumentos de las partes), soluciones propuestas, decisiones tomadas.
    10. "COMPROMISOS_R": (lista de objetos) cada objeto con "compromiso", "responsable", "fechaejecucion".
    11. "COMPROMISOS_DE_REUNION": (lista de objetos) cada objeto con "compromiso", "resposablen", "fechac", "fechas" (si aplica).
    12. "ASISTENTES_REUNION": (lista de objetos) cada objeto con "nombreasistentereu" y "cargoasistentereunion".
    13. "TEMAS_TRATADOS_N": (lista de objetos) cada objeto con "tema" y "responsablet" (opcional).
    14. "TEMA_PROXIMA_REUNION": (string).
    15. "FECHA_PROXIMA_REUNION": (string) en DD/MM/AAAA.
    16. "DESARROLLO_DE_LA_REUNION_Y_CONCLUSIONES": (string) texto extenso que resuma toda la reunión, con subtítulos en negrilla para cada tema y una conclusión general.
    17. "NOTA_FINAL": (string) párrafo de cierre que resuma el estado del proceso, problemas identificados y próximos pasos.

    TEXTO DE LA TRANSCRIPCIÓN:
    ---
    {texto}
    ---

    Responde SOLO con el JSON, sin explicaciones adicionales.
    """
    for i in range(reintentos):
        try:
            respuesta = model.generate_content(prompt)
            datos = limpiar_y_parsear_json(respuesta.text)
            # Asegurar campos obligatorios
            defaults = {
                "FECHA": "N/A",
                "HORA_INICIO": "N/A",
                "HORA_FIN": "N/A",
                "CIUDAD": "N/A",
                "SEDE": "N/A",
                "LUGAR_REUNION": "N/A",
                "OBJETIVO_DE_LA_REUNION": "N/A",
                "OBJETIVO_DE_LA_REUNION_2": "N/A",
                "TEMA_PROXIMA_REUNION": "N/A",
                "FECHA_PROXIMA_REUNION": "N/A",
                "DESARROLLO_DE_LA_REUNION_Y_CONCLUSIONES": "N/A",
                "NOTA_FINAL": "N/A"
            }
            for key, val in defaults.items():
                if key not in datos or not datos[key]:
                    datos[key] = val
            # Asegurar que las listas existan
            for lista in ["TEMAS_TRATADOS", "COMPROMISOS_R", "COMPROMISOS_DE_REUNION", 
                          "ASISTENTES_REUNION", "TEMAS_TRATADOS_N"]:
                if lista not in datos or not isinstance(datos[lista], list):
                    datos[lista] = []
            # Normalizar listas (usando la función existente)
            datos = normalizar_listas(datos)
            # Si no hay nota final, extraer de la conclusión
            if "NOTA_FINAL" not in datos or datos["NOTA_FINAL"] == "N/A":
                if "DESARROLLO_DE_LA_REUNION_Y_CONCLUSIONES" in datos:
                    partes = datos["DESARROLLO_DE_LA_REUNION_Y_CONCLUSIONES"].split('\n')
                    if partes:
                        for p in reversed(partes):
                            if "conclusión" in p.lower() or "resumen" in p.lower():
                                datos["NOTA_FINAL"] = p.strip()
                                break
                        if datos["NOTA_FINAL"] == "N/A":
                            datos["NOTA_FINAL"] = partes[-1].strip()
                else:
                    datos["NOTA_FINAL"] = "No se generó nota final."
            return datos
        except Exception as e:
            if i == reintentos - 1:
                raise RuntimeError(f"Falló la extracción detallada tras {reintentos} intentos: {e}")
            time.sleep(1.5)
    return None

def enriquecer_datos(datos):
    """
    Post‑procesamiento: valida y enriquece los datos extraídos.
    - Si no hay participantes, intenta inferirlos de los compromisos.
    - Asegura que los compromisos tengan fecha o N/A.
    """
    # Inferir participantes si están vacíos
    if not datos.get("asistentes_reunion") and datos.get("compromisos_r"):
        nombres = set()
        for c in datos["compromisos_r"]:
            if c.get("responsable") and c["responsable"] != "N/A":
                nombres.add(c["responsable"])
        for nombre in nombres:
            datos["asistentes_reunion"].append({
                "nombreasistentereu": nombre,
                "cargoasistentereunion": "N/A"
            })
    if not datos.get("asistentes_reunion"):
        datos["asistentes_reunion"].append({
            "nombreasistentereu": "No especificado",
            "cargoasistentereunion": "N/A"
        })
    # Asegurar fecha en compromisos
    for c in datos.get("compromisos_r", []):
        if "fechaejecucion" not in c or not c["fechaejecucion"]:
            c["fechaejecucion"] = "N/A"
    return datos

# ==========================================================
# INTERFAZ SIMPLIFICADA (SOLO LO ESENCIAL)
# ==========================================================

st.set_page_config(page_title="Generador Automático de Actas", layout="centered")

st.markdown("<h1 style='text-align: center;'>📄 Generador Automático Actas de Reunión</h1>", unsafe_allow_html=True)
st.markdown("<p style='text-align: center; color: gray;'>Clínica La Ermita · Procesos</p>", unsafe_allow_html=True)

# --- NUEVO: Selector de plantilla ---
st.markdown("### 🧾 Formato del acta")
tipo_acta = st.radio(
    "Selecciona el tipo de plantilla a usar:",
    options=["Interna (Clínica La Ermita)", "Externa"],
    index=0,  # Por defecto la interna
    horizontal=True,
    help="La plantilla interna es la estándar de Clínica La Ermita. La externa se usa para actas de reuniones con terceros."
)

# Mapear la selección al archivo .docx
plantillas = {
    "Interna (Clínica La Ermita)": "CLINICA LA ERMITA.docx",
    "Externa": "EXTERNO.docx"
}
template_path = os.path.join("templates", plantillas[tipo_acta])
# --- Fin selector ---

transcripcion = st.text_area("✍️ Pega aquí la transcripción de la reunión", height=300)

if st.button("🚀 Generar Acta", type="primary", use_container_width=True):
    if not transcripcion or len(transcripcion.strip()) < 30:
        st.warning("⚠️ Ingresa un texto más detallado (mínimo 30 caracteres).")
    else:
        with st.spinner("Procesando con Gemini (modo detallado) ..."):
            try:
                # Preprocesar la transcripción
                texto_limpio = preprocesar_transcripcion(transcripcion)
                
                # Extraer con el modo detallado
                datos = extraer_con_gemini_detallado(texto_limpio)
                datos = enriquecer_datos(datos)
                
                # Verificar que la plantilla seleccionada existe
                if not os.path.exists(template_path):
                    st.error(f"❌ No se encuentra la plantilla '{plantillas[tipo_acta]}'. Verifica la carpeta 'templates'.")
                    st.stop()
                
                doc = DocxTemplate(template_path)
                doc.render(datos)
                
                output = io.BytesIO()
                doc.save(output)
                output.seek(0)
                
                st.success("✅ Acta generada correctamente")
                st.download_button(
                    label="📥 Descargar Acta (Word)",
                    data=output,
                    file_name=f"acta_{datetime.now().strftime('%Y%m%d_%H%M')}.docx",
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    use_container_width=True
                )
                
            except Exception as e:
                st.error(f"❌ Error: {e}")
                st.info("Revisa que el texto de entrada tenga suficiente información (fechas, asistentes, temas...).")
