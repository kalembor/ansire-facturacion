import os
import base64
from io import BytesIO
from fpdf import FPDF
from db_cloud import get_conn

def limpiar_texto(txt):
    if txt is None:
        return ""
    reemplazos = {
        "€": "EUR",
        "–": "-",
        "—": "-",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
    }
    res = str(txt)
    for k, v in reemplazos.items():
        res = res.replace(k, v)
    return res.encode("latin-1", "replace").decode("latin-1")

class PDF(FPDF):
    def __init__(self, emisor):
        super().__init__()
        self.emisor = emisor or ("", "", "", "", "", "")

    def header(self):
        tiene_logo = False
        ancho_logo = 42
        for nombre_logo in ("logo.png", "logo.jpg", "logo.jpeg"):
            if os.path.exists(nombre_logo):
                self.image(nombre_logo, x=10, y=8, w=ancho_logo)
                tiene_logo = True
                break

        if tiene_logo:
            self.set_xy(10, 22.5)
            self.set_font("Helvetica", "B", 5.2)
            self.set_text_color(0, 0, 0)
            self.cell(ancho_logo, 3.2, "FONTANERIA - GAS - ELECTRICIDAD", ln=True, align="C")
            self.set_x(10)
            self.set_font("Helvetica", "B", 5.0)
            self.cell(ancho_logo, 3.2, "MANTENIMIENTOS GENERALES", ln=True, align="C")

        y_fin_izq = self.get_y()
        self.set_xy(60, 10)
        self.set_font("Helvetica", "B", 14)
        self.cell(0, 7, limpiar_texto(self.emisor[0] or "MI EMPRESA / AUTONOMO"), ln=True, align="R")

        self.set_x(60)
        self.set_font("Helvetica", "", 9)
        if self.emisor[1]:
            self.cell(0, 5, limpiar_texto(f"NIF/CIF: {self.emisor[1]}"), ln=True, align="R")
            self.set_x(60)
        if self.emisor[2]:
            self.multi_cell(0, 5, limpiar_texto(f"Direccion: {self.emisor[2]}"), align="R")
            self.set_x(60)
        contacto = []
        if self.emisor[3]:
            contacto.append(f"Tel: {self.emisor[3]}")
        if self.emisor[4]:
            contacto.append(f"Email: {self.emisor[4]}")
        if contacto:
            self.cell(0, 5, limpiar_texto(" | ".join(contacto)), ln=True, align="R")

        y_linea = max(self.get_y() + 4, y_fin_izq + 4, 42)
        self.set_draw_color(200, 0, 0)
        self.set_line_width(0.6)
        self.line(10, y_linea, 200, y_linea)
        self.set_y(y_linea + 5)
        self.set_line_width(0.3)

    def footer(self):
        self.set_y(-20)
        iban = self.emisor[5]
        self.set_font("Helvetica", "I", 8)
        if iban:
            self.cell(0, 5, limpiar_texto(f"Forma de pago / Transferencia IBAN: {iban}"), ln=True, align="C")
        self.cell(0, 5, f"Pagina {self.page_no()}", align="C")

def generar_pdf_bytes(doc_id):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT nombre, nif, direccion, telefono, email, iban FROM emisor WHERE id=1")
    emisor = c.fetchone()

    c.execute("""SELECT d.tipo, d.numero, d.fecha, d.subtotal, d.iva_pct, d.iva_imp, d.total, d.notas,
                        c.codigo, c.nombre, c.nif, c.direccion, c.telefono, c.email, d.doc_origen_id,
                        COALESCE(c.calle,''), COALESCE(c.numero_dir,''), COALESCE(c.escalera,''),
                        COALESCE(c.piso,''), COALESCE(c.puerta,''), COALESCE(c.cp,''),
                        COALESCE(c.localidad,''), COALESCE(c.provincia,''),
                        COALESCE(d.memoria_txt,''), COALESCE(d.memoria_img,'')
                 FROM documentos d JOIN clientes c ON d.cliente_id = c.id
                 WHERE d.id = %s""", (doc_id,))
    doc = c.fetchone()

    c.execute("SELECT descripcion, cantidad, precio, importe FROM lineas WHERE doc_id = %s ORDER BY id ASC", (doc_id,))
    lineas = c.fetchall()

    resumen_recibo = None
    esta_pagado = False

    if doc[14]:
        c.execute("SELECT numero, total FROM documentos WHERE id = %s", (doc[14],))
        orig = c.fetchone()
        if orig:
            c.execute("SELECT COALESCE(SUM(total), 0) FROM documentos WHERE doc_origen_id = %s AND id < %s", (doc[14], doc_id))
            pagado_antes = c.fetchone()[0]
            este_pago = doc[6]
            pendiente = max(0.0, round(orig[1] - pagado_antes - este_pago, 2))
            resumen_recibo = (orig[0], orig[1], pagado_antes, este_pago, pendiente)
            if pendiente == 0:
                esta_pagado = True
    elif doc[0] in ("Factura", "Presupuesto"):
        c.execute("SELECT COALESCE(SUM(total), 0) FROM documentos WHERE doc_origen_id = %s", (doc_id,))
        total_pagado = c.fetchone()[0]
        if round(doc[6] - total_pagado, 2) <= 0 and doc[6] > 0:
            esta_pagado = True
    conn.close()

    pdf = PDF(emisor)
    pdf.set_auto_page_break(auto=True, margin=25)
    pdf.add_page()
    pdf.set_draw_color(200, 0, 0)

    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(110, 10, limpiar_texto(doc[0].upper()))
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 10, limpiar_texto(f"N: {doc[1]}  |  Fecha: {doc[2]}"), ln=True, align="R")
    pdf.ln(3)

    pdf.set_fill_color(240, 240, 240)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 7, limpiar_texto(f" DATOS DEL CLIENTE ({doc[8]})"), ln=True, fill=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, limpiar_texto(f"Nombre / Razon Social: {doc[9]}"), ln=True)
    pdf.cell(0, 6, limpiar_texto(f"NIF/CIF: {doc[10]}   |   Telefono: {doc[12]}"), ln=True)

    via_partes = []
    if doc[15].strip(): via_partes.append(doc[15].strip())
    if doc[16].strip(): via_partes.append(f"N {doc[16].strip()}")
    if doc[17].strip(): via_partes.append(f"Esc. {doc[17].strip()}")
    if doc[18].strip(): via_partes.append(f"Piso {doc[18].strip()}")
    if doc[19].strip(): via_partes.append(f"Pta. {doc[19].strip()}")
    linea_1_dir = ", ".join(via_partes)

    if linea_1_dir or doc[20].strip() or doc[21].strip() or doc[22].strip():
        if linea_1_dir:
            pdf.set_x(10)
            pdf.multi_cell(0, 6, limpiar_texto(f"Direccion: {linea_1_dir}"))
        if doc[20].strip():
            pdf.set_x(10)
            pdf.cell(0, 6, limpiar_texto(f"Codigo Postal: {doc[20].strip()}"))
            pdf.ln(6)
        if doc[21].strip():
            pdf.set_x(10)
            pdf.cell(0, 6, limpiar_texto(f"Localidad: {doc[21].strip()}"))
            pdf.ln(6)
        if doc[22].strip():
            pdf.set_x(10)
            pdf.cell(0, 6, limpiar_texto(f"Provincia: {doc[22].strip()}"))
            pdf.ln(6)
    elif doc[11]:
        pdf.set_x(10)
        pdf.multi_cell(0, 6, limpiar_texto(f"Direccion: {doc[11]}"))

    pdf.ln(5)

    # --- BLOQUE MEMORIA DEL PRESUPUESTO ---
    mem_txt = doc[23].strip()
    mem_img_b64 = doc[24].strip()

    if doc[0] == "Presupuesto" and (mem_txt or mem_img_b64):
        if pdf.get_y() > 245:
            pdf.add_page()
        pdf.set_fill_color(240, 240, 240)
        pdf.set_draw_color(180, 180, 180)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 7, " MEMORIA DEL PRESUPUESTO", border=1, ln=True, fill=True)
        pdf.ln(2)

        if mem_txt:
            pdf.set_font("Helvetica", "", 10)
            for parrafo in mem_txt.split("\n"):
                p_limpio = limpiar_texto(parrafo)
                if not p_limpio.strip():
                    pdf.ln(3)
                    continue
                pdf.set_x(12)
                # Convertir **texto** en <b>texto</b> para combinarlo con <u>texto</u> en write_html
                import re
                p_html = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", p_limpio)
                pdf.write_html(f"<p>{p_html}</p>")
            pdf.ln(3)

        if mem_img_b64:
            try:
                img_bytes = base64.b64decode(mem_img_b64)
                img_stream = BytesIO(img_bytes)
                if pdf.get_y() > 190:
                    pdf.add_page()
                pdf.image(img_stream, x=20, w=170)
                pdf.ln(4)
            except Exception:
                pass

        pdf.set_draw_color(180, 180, 180)
        pdf.line(10, pdf.get_y(), 200, pdf.get_y())
        pdf.ln(6)

    # Calcular altura total del cuadro Descripcion/Concepto + Totales para evitar dividirlo
    pdf.set_font("Helvetica", "", 10)
    filas_preparadas = []
    alto_tabla_total = 8  # Cabecera de la tabla

    for desc, cant, precio, imp in lineas:
        texto_desc = limpiar_texto(desc)
        lineas_txt = pdf.multi_cell(98, 6, texto_desc, split_only=True)
        alto_fila = max(8, len(lineas_txt) * 6 + 2)
        filas_preparadas.append((texto_desc, cant, precio, imp, alto_fila))
        alto_tabla_total += alto_fila

    alto_bloque_totales = 28
    alto_necesario = alto_tabla_total + alto_bloque_totales
    espacio_disponible = 270 - pdf.get_y()
    altura_pagina_util = 225  # Espacio util en una hoja nueva completa

    # Si no cabe en el espacio restante actual, pero si cabe entero en una hoja nueva -> saltar de hoja
    if alto_necesario > espacio_disponible and alto_necesario <= altura_pagina_util:
        pdf.add_page()
    elif alto_tabla_total > espacio_disponible and alto_tabla_total <= altura_pagina_util:
        pdf.add_page()

    def dibujar_cabecera_tabla():
        pdf.set_fill_color(50, 70, 100)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(100, 8, " Descripcion / Concepto", border=1, fill=True)
        pdf.cell(25, 8, "Cant.", border=1, align="C", fill=True)
        pdf.cell(32, 8, "Precio Ud.", border=1, align="R", fill=True)
        pdf.cell(33, 8, "Importe", border=1, align="R", fill=True, ln=True)
        pdf.set_text_color(0, 0, 0)
        pdf.set_font("Helvetica", "", 10)

    dibujar_cabecera_tabla()

    for texto_desc, cant, precio, imp, alto_fila in filas_preparadas:
        if pdf.get_y() + alto_fila > 268:
            pdf.add_page()
            dibujar_cabecera_tabla()

        x_ini = pdf.get_x()
        y_ini = pdf.get_y()

        pdf.rect(x_ini, y_ini, 100, alto_fila)
        pdf.set_xy(x_ini + 1, y_ini + 1)
        pdf.multi_cell(98, 6, texto_desc, border=0, align="L")

        pdf.set_xy(x_ini + 100, y_ini)
        pdf.cell(25, alto_fila, f"{cant:g}", border=1, align="C")
        pdf.cell(32, alto_fila, f"{precio:.2f} EUR", border=1, align="R")
        pdf.cell(33, alto_fila, f"{imp:.2f} EUR", border=1, align="R", ln=True)

    pdf.ln(5)
    if pdf.get_y() > 245:
        pdf.add_page()

    if not resumen_recibo:
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(125, 7, "")
        pdf.cell(32, 7, "Base Imponible:", align="R")
        pdf.cell(33, 7, f"{doc[3]:.2f} EUR", align="R", ln=True)
        pdf.cell(125, 7, "")
        pdf.cell(32, 7, f"IVA ({doc[4]:g}%):", align="R")
        pdf.cell(33, 7, f"{doc[5]:.2f} EUR", align="R", ln=True)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(125, 9, "")
    pdf.cell(32, 9, "TOTAL RECIBO:" if resumen_recibo else "TOTAL:", align="R")
    pdf.cell(33, 9, f"{doc[6]:.2f} EUR", border="T", align="R", ln=True)

    if esta_pagado:
        pdf.ln(4)
        pdf.set_text_color(200, 0, 0)
        pdf.set_line_width(0.8)
        pdf.set_font("Helvetica", "B", 16)
        pdf.cell(145, 11, "")
        pdf.cell(45, 11, "PAGADO", border=1, align="C", ln=True)
        pdf.set_text_color(0, 0, 0)
        pdf.set_line_width(0.3)

    if resumen_recibo:
        pdf.ln(6)
        pdf.set_fill_color(245, 248, 255)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 7, limpiar_texto(f" ESTADO DE CUENTA (Referencia: {resumen_recibo[0]})"), border=1, ln=True, fill=True)
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(95, 7, f" Importe Total Documento: {resumen_recibo[1]:.2f} EUR", border="L")
        pdf.cell(95, 7, f"Pagado anteriormente: {resumen_recibo[2]:.2f} EUR ", border="R", align="R", ln=True)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(95, 7, f" Abonado en este recibo: {resumen_recibo[3]:.2f} EUR", border="LB")
        pdf.cell(95, 7, f"PENDIENTE DE PAGO: {resumen_recibo[4]:.2f} EUR ", border="RB", align="R", ln=True)

    if doc[7]:
        pdf.ln(8)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 6, "Observaciones / Detalle de pago:", ln=True)
        pdf.set_font("Helvetica", "", 10)
        pdf.multi_cell(0, 6, limpiar_texto(doc[7]))

    nombre_pdf = f"{doc[1]}_{limpiar_texto(doc[9]).replace(' ', '_')}.pdf"
    return bytes(pdf.output()), nombre_pdf
