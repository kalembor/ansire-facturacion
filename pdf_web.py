import os
from fpdf import FPDF
from db_cloud import get_conn

class PDF(FPDF):
    def header(self):
        conn = get_conn()
        c = conn.cursor()
        c.execute("SELECT nombre, nif, direccion, telefono, email, iban FROM emisor WHERE id=1")
        emisor = c.fetchone()
        conn.close()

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
        self.cell(0, 7, emisor[0] or "MI EMPRESA / AUTONOMO", ln=True, align="R")

        self.set_x(60)
        self.set_font("Helvetica", "", 9)
        if emisor[1]:
            self.cell(0, 5, f"NIF/CIF: {emisor[1]}", ln=True, align="R")
            self.set_x(60)
        if emisor[2]:
            self.cell(0, 5, f"Direccion: {emisor[2]}", ln=True, align="R")
            self.set_x(60)
        contacto = []
        if emisor[3]: contacto.append(f"Tel: {emisor[3]}")
        if emisor[4]: contacto.append(f"Email: {emisor[4]}")
        if contacto:
            self.cell(0, 5, " | ".join(contacto), ln=True, align="R")

        y_linea = max(self.get_y() + 4, y_fin_izq + 4, 42)
        self.set_draw_color(200, 0, 0)
        self.set_line_width(0.6)
        self.line(10, y_linea, 200, y_linea)
        self.set_y(y_linea + 5)
        self.set_line_width(0.3)

    def footer(self):
        self.set_y(-20)
        conn = get_conn()
        c = conn.cursor()
        c.execute("SELECT iban FROM emisor WHERE id=1")
        iban = c.fetchone()[0]
        conn.close()
        self.set_font("Helvetica", "I", 8)
        if iban:
            self.cell(0, 5, f"Forma de pago / Transferencia IBAN: {iban}", ln=True, align="C")
        self.cell(0, 5, f"Pagina {self.page_no()}", align="C")

def generar_pdf_bytes(doc_id):
    conn = get_conn()
    c = conn.cursor()
    c.execute("""SELECT d.tipo, d.numero, d.fecha, d.subtotal, d.iva_pct, d.iva_imp, d.total, d.notas,
                        c.codigo, c.nombre, c.nif, c.direccion, c.telefono, c.email, d.doc_origen_id
                 FROM documentos d JOIN clientes c ON d.cliente_id = c.id
                 WHERE d.id = %s""", (doc_id,))
    doc = c.fetchone()
    c.execute("SELECT descripcion, cantidad, precio, importe FROM lineas WHERE doc_id = %s", (doc_id,))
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

    pdf = PDF()
    pdf.add_page()
    pdf.set_draw_color(200, 0, 0)

    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(110, 10, doc[0].upper())
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 10, f"N: {doc[1]}  |  Fecha: {doc[2]}", ln=True, align="R")
    pdf.ln(3)

    pdf.set_fill_color(240, 240, 240)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 7, f" DATOS DEL CLIENTE ({doc[8]})", ln=True, fill=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, f"Nombre / Razon Social: {doc[9]}", ln=True)
    pdf.cell(0, 6, f"NIF/CIF: {doc[10]}   |   Telefono: {doc[12]}", ln=True)
    pdf.cell(0, 6, f"Direccion: {doc[11]}", ln=True)
    pdf.ln(6)

    pdf.set_fill_color(50, 70, 100)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(100, 8, " Descripcion / Concepto", border=1, fill=True)
    pdf.cell(25, 8, "Cant.", border=1, align="C", fill=True)
    pdf.cell(32, 8, "Precio Ud.", border=1, align="R", fill=True)
    pdf.cell(33, 8, "Importe", border=1, align="R", fill=True, ln=True)

    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Helvetica", "", 10)
    for desc, cant, precio, imp in lineas:
        pdf.cell(100, 8, f" {desc}", border=1)
        pdf.cell(25, 8, f"{cant:g}", border=1, align="C")
        pdf.cell(32, 8, f"{precio:.2f} EUR", border=1, align="R")
        pdf.cell(33, 8, f"{imp:.2f} EUR", border=1, align="R", ln=True)

    pdf.ln(5)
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
        pdf.cell(0, 7, f" ESTADO DE CUENTA (Referencia: {resumen_recibo[0]})", border=1, ln=True, fill=True)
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
        pdf.multi_cell(0, 6, doc[7])

    nombre_pdf = f"{doc[1]}_{doc[9].replace(' ', '_')}.pdf"
    return bytes(pdf.output()), nombre_pdf
