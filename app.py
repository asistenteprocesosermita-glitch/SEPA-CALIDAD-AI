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
# FUNCIONES ROBUSTAS (basadas en el código antiguo)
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
    """Normaliza las listas según el formato esperado por la plantilla (del código antiguo)."""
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
        # Convertir a minúsculas para mantener consistencia con la plantilla
        data[clave.lower()] = lista
        if clave in data:
            del data[clave]
    return data

def extraer_con_gemini(texto, reintentos=3):
    """Envía el texto a Gemini usando el prompt detallado del código antiguo."""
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
            # Asegurar valores por defecto para campos simples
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
            # Normalizar listas
            datos = normalizar_listas(datos)
            return datos
        except Exception as e:
            if i == reintentos - 1:
                raise RuntimeError(f"Falló tras {reintentos} intentos: {e}")
            time.sleep(1.5)
    return None

# ==========================================================
# INTERFAZ - SIMPLE Y DIRECTA
# ==========================================================

st.set_page_config(page_title="Generador Automático de Actas", layout="centered")

st.markdown("<h1 style='text-align: center;'>📄 Generador Automático Actas de Reunion</h1>", unsafe_allow_html=True)
st.markdown("<p style='text-align: center; color: gray;'>Clínica La Ermita · Procesos </p>", unsafe_allow_html=True)

transcripcion = st.text_area("✍️ Pega aquí la transcripción de la reunión", height=300)

if st.button("🚀 Generar Acta", type="primary", use_container_width=True):
    if not transcripcion or len(transcripcion.strip()) < 30:
        st.warning("⚠️ Ingresa un texto más detallado (mínimo 30 caracteres).")
    else:
        with st.spinner("Procesando con Gemini ..."):
            try:
                datos = extraer_con_gemini(transcripcion)
                template_path = "templates/CLINICA LA ERMITA.docx"
                if not os.path.exists(template_path):
                    st.error("❌ No se encuentra la plantilla. Verifica la carpeta 'templates'.")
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
