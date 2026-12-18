import streamlit as st
import base64
import os
import pandas as pd
from datetime import datetime
from db_cloud import get_conn, init_db
from pdf_web import generar_pdf_bytes

st.set_page_config(page_title="Facturacion ANSIRE", page_icon="logo.png", layout="wide")

if os.path.exists("logo.png"):
    with open("logo.png", "rb") as f:
        logo_b64 = base64.b64encode(f.read()).decode()
    st.markdown(
        f"""
        <link rel="apple-touch-icon" href="data:image/png;base64,{logo_b64}">
        <link rel="icon" type="image/png" href="data:image/png;base64,{logo_b64}">
        """,
        unsafe_allow_html=True,
    )

VIAS = ["Fontaneria", "Gas", "Electricidad", "Mantenimientos Generales"]

if "autenticado" not in st.session_state:
    st.session_state.autenticado = False

if not st.session_state.autenticado:
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.title("Acceso Privado - ANSIRE")
        pwd = st.text_input("Introduce tu contrasena de acceso:", type="password")
        if st.button("Entrar", use_container_width=True):
            if pwd == st.secrets["APP_PASSWORD"]:
                st.session_state.autenticado = True
                st.rerun()
            else:
                st.error("Contrasena incorrecta.")
    st.stop()

if "db_lista" not in st.session_state:
    init_db()
    st.session_state.db_lista = True

if "lineas_web" not in st.session_state:
    st.session_state.lineas_web = []

def formatear_direccion(calle, num, esc, piso, puerta, cp, loc, prov):
    bloque_via = []
    if calle.strip():
        bloque_via.append(calle.strip())
    if num.strip():
        bloque_via.append(f"N {num.strip()}")
    if esc.strip():
        bloque_via.append(f"Esc. {esc.strip()}")
    if piso.strip():
        bloque_via.append(f"Piso {piso.strip()}")
    if puerta.strip():
        bloque_via.append(f"Pta. {puerta.strip()}")

    parte1 = ", ".join(bloque_via)

    bloque_loc = []
    cp_loc = f"{cp.strip()} {loc.strip()}".strip()
    if cp_loc:
        bloque_loc.append(cp_loc)
    if prov.strip():
        bloque_loc.append(f"({prov.strip()})")

    parte2 = " ".join(bloque_loc)

    if parte1 and parte2:
        return f"{parte1} - {parte2}"
    return parte1 or parte2

@st.cache_data(ttl=120)
def cargar_clientes():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""SELECT id, codigo, nombre, nif, direccion, telefono, email,
                          COALESCE(calle,''), COALESCE(numero_dir,''), COALESCE(escalera,''),
                          COALESCE(piso,''), COALESCE(puerta,''), COALESCE(cp,''),
                          COALESCE(localidad,''), COALESCE(provincia,'')
                   FROM clientes ORDER BY nombre ASC""")
    rows = cur.fetchall()
    conn.close()
    return rows

@st.cache_data(ttl=120)
def cargar_catalogo(categoria):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, codigo, descripcion, precio FROM catalogo WHERE categoria=%s ORDER BY codigo", (categoria,))
    rows = cur.fetchall()
    conn.close()
    return rows

@st.cache_data(ttl=300)
def cargar_emisor():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT nombre, nif, direccion, telefono, email, iban FROM emisor WHERE id=1")
    row = cur.fetchone()
    conn.close()
    return row

@st.cache_data(ttl=300)
def obtener_pdf_cacheado(doc_id):
    return generar_pdf_bytes(doc_id)

def obtener_siguiente_numero(pref, anio):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT numero FROM documentos WHERE numero LIKE %s", (f"{pref}-{anio}-%",))
    nums = cur.fetchall()
    conn.close()
    max_n = 0
    for (n_str,) in nums:
        try:
            parte = int(n_str.split("-")[-1])
            if parte > max_n:
                max_n = parte
        except ValueError:
            pass
    return f"{pref}-{anio}-{max_n + 1:03d}"

@st.dialog("Confirmar Eliminacion")
def confirmar_borrado(titulo, mensaje, callback_borrar):
    st.warning(f"**{titulo}**\n\n{mensaje}")
    c1, c2 = st.columns(2)
    if c1.button("Si, eliminar", type="primary", use_container_width=True):
        callback_borrar()
        st.cache_data.clear()
        st.rerun()
    if c2.button("Cancelar", use_container_width=True):
        st.rerun()

st.title("Sistema de Facturacion - ANSIRE")

tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "1. Crear Documento", "2. Historial y PDFs", "3. Catalogo Vias", "4. Clientes", "5. Mis Datos"
])

# ================= TAB 1: CREAR DOCUMENTO =================
with tab1:
    edit_doc = st.session_state.get("edit_presupuesto", None)
    if edit_doc:
        st.info(f"**MODO EDICION:** Estas modificando el presupuesto **{edit_doc['numero']}**. Al guardar se actualizaran sus datos manteniendo este numero.")
        if st.button("Cancelar edicion y volver a documento nuevo"):
            del st.session_state["edit_presupuesto"]
            st.session_state.lineas_web = []
            st.session_state["txt_memoria_pres"] = ""
            st.rerun()

    tipos_lista = ["Factura", "Presupuesto", "Recibo Parcial", "Recibo Total"]
    idx_tipo = 1 if edit_doc else 0

    c1, c2, c3 = st.columns(3)
    tipo = c1.selectbox("Tipo de documento", tipos_lista, index=idx_tipo, disabled=bool(edit_doc))
    prefs = {"Factura": "FAC", "Presupuesto": "PRES", "Recibo Parcial": "REC", "Recibo Total": "REC"}
    pref = prefs[tipo]
    anio = datetime.now().year

    num_auto = edit_doc["numero"] if edit_doc else obtener_siguiente_numero(pref, anio)
    numero = c2.text_input("Numero", value=num_auto, disabled=bool(edit_doc))
    fecha_def = edit_doc["fecha"] if edit_doc else datetime.now().strftime("%d/%m/%Y")
    fecha = c3.text_input("Fecha", value=fecha_def)

    clientes = cargar_clientes()
    cli_map = {f"{r[1]} - {r[2]} ({r[3]})": r for r in clientes}
    cli_keys = list(cli_map.keys()) if cli_map else ["Sin clientes"]

    idx_cli = 0
    if edit_doc and cli_map:
        for i, k in enumerate(cli_keys):
            if cli_map[k][0] == edit_doc["cliente_id"]:
                idx_cli = i
                break

    col_cli, col_iva = st.columns([3, 1])
    sel_cli = col_cli.selectbox("Cliente", cli_keys, index=idx_cli)
    iva_def = float(edit_doc["iva_pct"]) if edit_doc else (0.0 if tipo in ("Recibo Parcial", "Recibo Total") else 21.0)
    iva_pct = col_iva.number_input("IVA (%)", value=iva_def, step=1.0)

    doc_origen_id = None
    if tipo in ("Recibo Parcial", "Recibo Total") and sel_cli in cli_map:
        cid = cli_map[sel_cli][0]
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("""
            SELECT d.id, d.tipo, d.numero, d.total, COALESCE(SUM(r.total), 0)
            FROM documentos d
            LEFT JOIN documentos r ON r.doc_origen_id = d.id
            WHERE d.cliente_id = %s AND d.tipo IN ('Factura', 'Presupuesto')
            GROUP BY d.id, d.tipo, d.numero, d.total
            ORDER BY d.id DESC
        """, (cid,))
        docs_orig = cur.fetchall()
        conn.close()

        orig_map = {}
        for did, dtipo, dnum, dtot, pag in docs_orig:
            pend = max(0.0, round(dtot - pag, 2))
            orig_map[f"{dnum} ({dtipo}) - Total: {dtot:.2f} EUR | Pendiente: {pend:.2f} EUR"] = (did, dnum, pend)
        sel_orig = st.selectbox("Vincular a Factura / Presupuesto", list(orig_map.keys()) if orig_map else ["Sin documentos"])
        if sel_orig in orig_map:
            doc_origen_id, num_o, pend_o = orig_map[sel_orig]
            if tipo == "Recibo Total" and pend_o > 0:
                if st.button(f"Cargar liquidacion total ({pend_o:.2f} EUR)"):
                    st.session_state.lineas_web = [{"Descripcion": f"Liquidacion total pendiente de {num_o}", "Cantidad": 1.0, "Precio": pend_o}]
                    st.rerun()

    memoria_txt_val = ""
    memoria_img_b64_final = ""
    if tipo == "Presupuesto":
        st.divider()
        st.subheader("Memoria del presupuesto")

        if st.session_state.pop("limpiar_memoria", False):
            st.session_state["txt_memoria_pres"] = ""
        elif "txt_memoria_pres" not in st.session_state:
            st.session_state["txt_memoria_pres"] = edit_doc.get("memoria_txt", "") if edit_doc else ""
        elif edit_doc and st.session_state.get("edit_mem_loaded_id") != edit_doc["id"]:
            st.session_state["txt_memoria_pres"] = edit_doc.get("memoria_txt", "")
            st.session_state["edit_mem_loaded_id"] = edit_doc["id"]

        b_fmt1, b_fmt2, b_fmt3 = st.columns(3)
        if b_fmt1.button("**B**  Insertar Negrita", use_container_width=True):
            st.session_state["txt_memoria_pres"] += "\n**CABECERA EN NEGRITA**\n"
            st.rerun()
        if b_fmt2.button("U  Insertar Subrayado", use_container_width=True):
            st.session_state["txt_memoria_pres"] += " <u>Texto subrayado</u> "
            st.rerun()
        if b_fmt3.button("**U**  Negrita + Subrayado", use_container_width=True):
            st.session_state["txt_memoria_pres"] += "\n**<u>CABECERA NEGRITA Y SUBRAYADA</u>**\n"
            st.rerun()

        st.caption("Usa los botones de arriba o escribe **texto** para negrita y <u>texto</u> para subrayado.")
        memoria_txt_val = st.text_area(
            "Detalle tecnico / Memoria de trabajos (sin limite de palabras)",
            height=220,
            key="txt_memoria_pres"
        )

        if memoria_txt_val.strip():
            with st.expander("Vista previa del formato de la memoria", expanded=True):
                preview_md = memoria_txt_val.replace("\n", "  \n")
                st.markdown(preview_md, unsafe_allow_html=True)

        img_previa = edit_doc.get("memoria_img", "") if edit_doc else ""
        archivo_plano = st.file_uploader("Incluir imagen o plano (PNG / JPEG - opcional)", type=["png", "jpg", "jpeg"], key="img_memoria_pres")

        if archivo_plano is not None:
            memoria_img_b64_final = base64.b64encode(archivo_plano.getvalue()).decode("utf-8")
            st.image(archivo_plano, caption="Vista previa de imagen/plano a incluir", width=350)
        elif img_previa:
            memoria_img_b64_final = img_previa
            st.image(base64.b64decode(img_previa), caption="Imagen/plano guardado actualmente en este presupuesto", width=350)
            if st.checkbox("Eliminar imagen/plano actual de este presupuesto"):
                memoria_img_b64_final = ""

    st.divider()
    st.subheader("Anadir Conceptos")
    modo_c1, modo_c2 = st.columns(2)
    with modo_c1:
        st.markdown("**1. Desde Catalogo**")
        via_sel = st.selectbox("Catalogo / Via", VIAS, key="via_doc")
        cat_rows = cargar_catalogo(via_sel)
        cat_map = {f"[{r[1]}] {r[2]} ({r[3]:.2f} EUR)": (r[2], r[3]) for r in cat_rows}
        sel_cat = st.selectbox("Concepto", list(cat_map.keys()) if cat_map else ["Vacio"])
        cc1, cc2 = st.columns(2)
        cant_cat = cc1.number_input("Cantidad", value=1.0, min_value=0.1, step=1.0, key="cant_cat")
        prec_def = cat_map[sel_cat][1] if sel_cat in cat_map else 0.0
        prec_cat = cc2.number_input("Precio Ud (EUR)", value=float(prec_def), step=1.0, key="prec_cat")
        if st.button("+ Anadir del Catalogo", use_container_width=True) and sel_cat in cat_map:
            st.session_state.lineas_web.append({
                "Descripcion": cat_map[sel_cat][0],
                "Cantidad": float(cant_cat),
                "Precio": float(prec_cat)
            })
            st.rerun()

    with modo_c2:
        st.markdown("**2. Concepto Libre**")
        desc_lib = st.text_input("Descripcion libre")
        cl1, cl2 = st.columns(2)
        cant_lib = cl1.number_input("Cantidad", value=1.0, min_value=0.1, step=1.0, key="cant_lib")
        prec_lib = cl2.number_input("Precio Ud (EUR)", value=0.0, step=1.0, key="prec_lib")
        if st.button("+ Anadir Concepto Libre", use_container_width=True) and desc_lib.strip():
            st.session_state.lineas_web.append({
                "Descripcion": desc_lib.strip(),
                "Cantidad": float(cant_lib),
                "Precio": float(prec_lib)
            })
            st.rerun()

    lineas_finales = []
    if st.session_state.lineas_web:
        st.caption("Puedes editar directamente la descripcion, cantidad o precio en la tabla, o seleccionar una fila para borrarla:")
        df_lineas = pd.DataFrame(st.session_state.lineas_web)
        df_lineas["Importe"] = (df_lineas["Cantidad"] * df_lineas["Precio"]).round(2)

        edited_df = st.data_editor(
            df_lineas,
            num_rows="dynamic",
            use_container_width=True,
            hide_index=True,
            column_config={
                "Descripcion": st.column_config.TextColumn("Descripcion", width="large", required=True),
                "Cantidad": st.column_config.NumberColumn("Cant.", min_value=0.01, step=0.5, format="%.2f"),
                "Precio": st.column_config.NumberColumn("Precio Ud (EUR)", step=1.0, format="%.2f"),
                "Importe": st.column_config.NumberColumn("Importe (EUR)", disabled=True, format="%.2f"),
            },
            key="editor_lineas"
        )

        nuevas_lineas = []
        for _, row in edited_df.iterrows():
            if pd.notna(row["Descripcion"]) and str(row["Descripcion"]).strip():
                cant_v = float(row["Cantidad"]) if pd.notna(row["Cantidad"]) else 1.0
                prec_v = float(row["Precio"]) if pd.notna(row["Precio"]) else 0.0
                imp_v = round(cant_v * prec_v, 2)
                nuevas_lineas.append({"Descripcion": str(row["Descripcion"]).strip(), "Cantidad": cant_v, "Precio": prec_v})
                lineas_finales.append((str(row["Descripcion"]).strip(), cant_v, prec_v, imp_v))

        if nuevas_lineas != st.session_state.lineas_web:
            st.session_state.lineas_web = nuevas_lineas
            st.rerun()

        if st.button("Vaciar todas las lineas"):
            st.session_state.lineas_web = []
            st.rerun()

    notas_def = edit_doc["notas"] if edit_doc else ""
    notas = st.text_input("Observaciones / Detalle", value=notas_def)
    sub = round(sum(x[3] for x in lineas_finales), 2)
    iva_imp = round(sub * (iva_pct / 100), 2)
    total = round(sub + iva_imp, 2)
    st.markdown(f"### TOTAL: {total:.2f} EUR  *(Base: {sub:.2f} + IVA: {iva_imp:.2f})*")

    txt_btn_guardar = f"ACTUALIZAR PRESUPUESTO {edit_doc['numero']} Y GENERAR PDF" if edit_doc else "GUARDAR Y GENERAR PDF"
    if st.button(txt_btn_guardar, type="primary", use_container_width=True):
        if sel_cli not in cli_map or not lineas_finales:
            st.warning("Selecciona un cliente y anade al menos una linea.")
        else:
            conn = get_conn()
            cur = conn.cursor()
            cur.execute("ALTER TABLE documentos ADD COLUMN IF NOT EXISTS memoria_txt TEXT DEFAULT ''")
            cur.execute("ALTER TABLE documentos ADD COLUMN IF NOT EXISTS memoria_img TEXT DEFAULT ''")
            try:
                mem_t_save = memoria_txt_val.strip() if tipo == "Presupuesto" else ""
                mem_i_save = memoria_img_b64_final if tipo == "Presupuesto" else ""

                if edit_doc:
                    doc_id_op = edit_doc["id"]
                    cur.execute("""UPDATE documentos SET fecha=%s, cliente_id=%s, subtotal=%s, iva_pct=%s, iva_imp=%s, total=%s, notas=%s,
                                   memoria_txt=%s, memoria_img=%s
                                   WHERE id=%s""",
                                (fecha.strip(), cli_map[sel_cli][0], sub, iva_pct, iva_imp, total, notas.strip(),
                                 mem_t_save, mem_i_save, doc_id_op))
                    cur.execute("DELETE FROM lineas WHERE doc_id=%s", (doc_id_op,))
                    for d, ca, pr, im in lineas_finales:
                        cur.execute("INSERT INTO lineas (doc_id, descripcion, cantidad, precio, importe) VALUES (%s, %s, %s, %s, %s)", (doc_id_op, d, ca, pr, im))
                    conn.commit()
                    del st.session_state["edit_presupuesto"]
                    st.session_state.lineas_web = []
                    st.session_state["limpiar_memoria"] = True
                    st.cache_data.clear()
                    pdf_bytes, pdf_name = obtener_pdf_cacheado(doc_id_op)
                    st.success(f"Presupuesto {edit_doc['numero']} actualizado correctamente.")
                    st.download_button("DESCARGAR PDF ACTUALIZADO", data=pdf_bytes, file_name=pdf_name, mime="application/pdf", use_container_width=True)
                else:
                    cur.execute("""INSERT INTO documentos (tipo, numero, fecha, cliente_id, subtotal, iva_pct, iva_imp, total, notas, doc_origen_id, memoria_txt, memoria_img)
                                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                                (tipo, numero.strip(), fecha.strip(), cli_map[sel_cli][0], sub, iva_pct, iva_imp, total, notas.strip(), doc_origen_id, mem_t_save, mem_i_save))
                    new_id = cur.fetchone()[0]
                    for d, ca, pr, im in lineas_finales:
                        cur.execute("INSERT INTO lineas (doc_id, descripcion, cantidad, precio, importe) VALUES (%s, %s, %s, %s, %s)", (new_id, d, ca, pr, im))
                    conn.commit()
                    st.session_state.lineas_web = []
                    st.session_state["limpiar_memoria"] = True
                    st.cache_data.clear()
                    pdf_bytes, pdf_name = obtener_pdf_cacheado(new_id)
                    st.success(f"Documento {numero} guardado correctamente.")
                    st.download_button("DESCARGAR PDF AHORA", data=pdf_bytes, file_name=pdf_name, mime="application/pdf", use_container_width=True)
            except Exception as e:
                conn.rollback()
                st.error(f"Error al guardar (puede que el numero ya exista): {e}")
            finally:
                conn.close()

# ================= TAB 2: HISTORIAL Y PDFS =================
with tab2:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        SELECT d.id, d.tipo, d.numero, d.fecha, c.nombre, d.subtotal, d.iva_imp, d.total, c.codigo,
               COALESCE(SUM(r.total), 0) AS pagado,
               (SELECT COUNT(*) FROM documentos f WHERE f.tipo = 'Factura' AND f.notas LIKE '%%' || d.numero || '%%') AS facturado_cnt
        FROM documentos d
        JOIN clientes c ON d.cliente_id = c.id
        LEFT JOIN documentos r ON r.doc_origen_id = d.id
        GROUP BY d.id, d.tipo, d.numero, d.fecha, c.nombre, d.subtotal, d.iva_imp, d.total, c.codigo
        ORDER BY d.id DESC
    """)
    docs_all = cur.fetchall()
    conn.close()

    tot_facturado = sum(r[7] for r in docs_all if r[1] == "Factura")
    tot_cobrado = sum(min(r[7], r[9]) for r in docs_all if r[1] == "Factura")
    tot_pendiente = max(0.0, round(tot_facturado - tot_cobrado, 2))

    m1, m2, m3 = st.columns(3)
    m1.metric("Total Facturado", f"{tot_facturado:.2f} EUR")
    m2.metric("Total Cobrado (Facturas)", f"{tot_cobrado:.2f} EUR")
    m3.metric("Pendiente de Cobro", f"{tot_pendiente:.2f} EUR")
    st.divider()

    fb1, fb2, fb3 = st.columns([2, 1, 1])
    busq = fb1.text_input("Buscar por cliente o numero").strip().lower()
    f_tipo = fb2.selectbox("Filtrar Tipo", ["Todos", "Factura", "Presupuesto", "Recibo Parcial", "Recibo Total"])
    f_est = fb3.selectbox("Filtrar Estado", ["Todos", "Pendiente", "Parcial", "PAGADO", "Facturado", "Abonado"])

    docs_filtrados = {}
    tabla_hist = []
    for r in docs_all:
        did, dtipo, dnum, dfecha, cnom, dsub, diva, dtot, ccod, pag, fact_cnt = r
        estado = "-"
        if dtipo in ("Recibo Parcial", "Recibo Total"):
            estado = "Abonado"
        elif dtipo == "Presupuesto" and fact_cnt > 0:
            estado = "Facturado"
        elif dtipo in ("Factura", "Presupuesto"):
            pend = round(dtot - pag, 2)
            estado = "PAGADO" if (pend <= 0 and dtot > 0) else (f"Parcial (Falta {pend:.2f})" if pag > 0 else "Pendiente")

        if f_tipo != "Todos" and dtipo != f_tipo:
            continue
        if f_est != "Todos" and not estado.startswith(f_est):
            continue
        if busq and (busq not in cnom.lower() and busq not in dnum.lower() and busq not in ccod.lower()):
            continue

        etq = f"{dnum} | {dtipo} | {cnom} | {dtot:.2f} EUR [{estado}]"
        docs_filtrados[etq] = r
        tabla_hist.append({"Numero": dnum, "Tipo": dtipo, "Fecha": dfecha, "Cliente": cnom, "Total": f"{dtot:.2f} EUR", "Estado": estado})

    if tabla_hist:
        st.dataframe(tabla_hist, use_container_width=True, hide_index=True)
        sel_doc = st.selectbox("Seleccionar documento para operar", list(docs_filtrados.keys()))
        doc_sel_row = docs_filtrados[sel_doc]

        bh1, bh2, bh3, bh4 = st.columns(4)
        with bh1:
            pdf_b, pdf_n = obtener_pdf_cacheado(doc_sel_row[0])
            st.download_button("Descargar PDF", data=pdf_b, file_name=pdf_n, mime="application/pdf", use_container_width=True)
        with bh2:
            if doc_sel_row[1] == "Presupuesto":
                if st.button("Modificar Presupuesto", use_container_width=True):
                    conn = get_conn()
                    cur = conn.cursor()
                    cur.execute("SELECT cliente_id, fecha, iva_pct, notas, COALESCE(memoria_txt,''), COALESCE(memoria_img,'') FROM documentos WHERE id=%s", (doc_sel_row[0],))
                    d_info = cur.fetchone()
                    cur.execute("SELECT descripcion, cantidad, precio FROM lineas WHERE doc_id=%s ORDER BY id ASC", (doc_sel_row[0],))
                    l_info = cur.fetchall()
                    conn.close()

                    st.session_state["edit_presupuesto"] = {
                        "id": doc_sel_row[0],
                        "numero": doc_sel_row[2],
                        "cliente_id": d_info[0],
                        "fecha": d_info[1],
                        "iva_pct": d_info[2],
                        "notas": d_info[3] or "",
                        "memoria_txt": d_info[4] or "",
                        "memoria_img": d_info[5] or "",
                    }
                    st.session_state.lineas_web = [
                        {"Descripcion": l[0], "Cantidad": float(l[1]), "Precio": float(l[2])}
                        for l in l_info
                    ]
                    st.toast(f"Presupuesto {doc_sel_row[2]} cargado en la pestana '1. Crear Documento'.")
                    st.rerun()
        with bh3:
            if doc_sel_row[1] == "Presupuesto":
                if st.button("Convertir en Factura", use_container_width=True):
                    n_num = obtener_siguiente_numero("FAC", datetime.now().year)
                    f_hoy = datetime.now().strftime("%d/%m/%Y")
                    conn = get_conn()
                    cur = conn.cursor()
                    cur.execute("SELECT cliente_id, subtotal, iva_pct, iva_imp, total, notas FROM documentos WHERE id=%s", (doc_sel_row[0],))
                    orig = cur.fetchone()
                    n_final = f"{orig[5]} | Factura correspondiente al presupuesto {doc_sel_row[2]}.".strip(" |")
                    cur.execute("""INSERT INTO documentos (tipo, numero, fecha, cliente_id, subtotal, iva_pct, iva_imp, total, notas)
                                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                                ("Factura", n_num, f_hoy, orig[0], orig[1], orig[2], orig[3], orig[4], n_final))
                    nid = cur.fetchone()[0]
                    cur.execute("SELECT descripcion, cantidad, precio, importe FROM lineas WHERE doc_id=%s", (doc_sel_row[0],))
                    for l in cur.fetchall():
                        cur.execute("INSERT INTO lineas (doc_id, descripcion, cantidad, precio, importe) VALUES (%s, %s, %s, %s, %s)", (nid, l[0], l[1], l[2], l[3]))
                    conn.commit()
                    conn.close()
                    st.cache_data.clear()
                    st.success(f"Convertido a Factura {n_num}")
                    st.rerun()
        with bh4:
            if st.button("Borrar Documento", use_container_width=True):
                def _del_doc():
                    c_del = get_conn()
                    cur_d = c_del.cursor()
                    cur_d.execute("DELETE FROM lineas WHERE doc_id=%s", (doc_sel_row[0],))
                    cur_d.execute("DELETE FROM documentos WHERE id=%s", (doc_sel_row[0],))
                    c_del.commit()
                    c_del.close()
                confirmar_borrado(
                    f"Borrar {doc_sel_row[2]}",
                    f"¿Seguro que deseas eliminar permanentemente el documento {doc_sel_row[2]} ({doc_sel_row[4]})?",
                    _del_doc
                )
    else:
        st.info("No hay documentos que coincidan con el filtro.")

# ================= TAB 3: CATALOGO POR VIAS =================
with tab3:
    via_gestion = st.selectbox("Selecciona Via / Especialidad", VIAS, key="via_gestion")
    items_cat = cargar_catalogo(via_gestion)

    with st.form("form_nuevo_cat", clear_on_submit=True):
        st.markdown(f"**Anadir nuevo concepto a {via_gestion}**")
        fc1, fc2 = st.columns([3, 1])
        c_desc = fc1.text_input("Descripcion")
        c_prec = fc2.number_input("Precio Ud (EUR)", value=0.0, step=1.0)
        if st.form_submit_button("Guardar en Catalogo"):
            if c_desc.strip():
                prefs = {"Fontaneria": "FONT", "Gas": "GAS", "Electricidad": "ELEC", "Mantenimientos Generales": "MANT"}
                pref = prefs[via_gestion]
                conn = get_conn()
                cur = conn.cursor()
                cur.execute("SELECT codigo FROM catalogo WHERE codigo LIKE %s", (f"{pref}-%",))
                max_c = 0
                for (c_str,) in cur.fetchall():
                    try:
                        val = int(c_str.split("-")[-1])
                        if val > max_c:
                            max_c = val
                    except ValueError:
                        pass
                cod = f"{pref}-{max_c + 1:03d}"
                cur.execute("INSERT INTO catalogo (codigo, categoria, descripcion, precio) VALUES (%s, %s, %s, %s)", (cod, via_gestion, c_desc.strip(), c_prec))
                conn.commit()
                conn.close()
                st.cache_data.clear()
                st.rerun()

    if items_cat:
        st.dataframe([{"Codigo": x[1], "Descripcion": x[2], "Precio": f"{x[3]:.2f} EUR"} for x in items_cat], use_container_width=True, hide_index=True)
        cat_edit_map = {f"[{x[1]}] {x[2]} ({x[3]:.2f} EUR)": x for x in items_cat}
        sel_edit_c = st.selectbox("Editar o borrar concepto de esta via", list(cat_edit_map.keys()))
        item_c = cat_edit_map[sel_edit_c]
        ec1, ec2 = st.columns([3, 1])
        n_desc = ec1.text_input("Modificar descripcion", value=item_c[2], key="ed_cd")
        n_prec = ec2.number_input("Modificar precio", value=float(item_c[3]), step=1.0, key="ed_cp")
        bc1, bc2 = st.columns(2)
        if bc1.button("Actualizar Concepto", use_container_width=True):
            conn = get_conn()
            cur = conn.cursor()
            cur.execute("UPDATE catalogo SET descripcion=%s, precio=%s WHERE id=%s", (n_desc.strip(), n_prec, item_c[0]))
            conn.commit()
            conn.close()
            st.cache_data.clear()
            st.rerun()
        if bc2.button("Borrar Concepto", use_container_width=True):
            conn = get_conn()
            cur = conn.cursor()
            cur.execute("DELETE FROM catalogo WHERE id=%s", (item_c[0],))
            conn.commit()
            conn.close()
            st.cache_data.clear()
            st.rerun()

# ================= TAB 4: CLIENTES =================
with tab4:
    lista_cli = cargar_clientes()
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT COALESCE(MAX(id), 0) FROM clientes")
    next_cli_num = cur.fetchone()[0] + 1
    conn.close()

    with st.form("form_nuevo_cli", clear_on_submit=True):
        st.markdown("**Registrar Nuevo Cliente**")
        cl_0, cl_a, cl_b = st.columns([1, 2, 1])
        cli_cod = cl_0.text_input("Codigo Cliente *", value=f"CLI-{next_cli_num:03d}")
        cli_nom = cl_a.text_input("Nombre / Empresa *")
        cli_nif = cl_b.text_input("NIF / CIF")

        st.markdown("*Datos de Direccion*")
        d1, d2, d3, d4, d5 = st.columns([3, 1, 1, 1, 1])
        cli_calle = d1.text_input("Direccion")
        cli_num = d2.text_input("Numero")
        cli_esc = d3.text_input("Escalera")
        cli_piso = d4.text_input("Piso")
        cli_pta = d5.text_input("Puerta")

        d6, d7, d8 = st.columns([1, 2, 2])
        cli_cp = d6.text_input("Codigo Postal")
        cli_loc = d7.text_input("Localidad")
        cli_prov = d8.text_input("Provincia")

        st.markdown("*Contacto*")
        cl_c, cl_d = st.columns(2)
        cli_tel = cl_c.text_input("Telefono")
        cli_ema = cl_d.text_input("Email")

        if st.form_submit_button("Anadir Cliente"):
            if cli_nom.strip() and cli_cod.strip():
                dir_completa = formatear_direccion(cli_calle, cli_num, cli_esc, cli_piso, cli_pta, cli_cp, cli_loc, cli_prov)
                conn = get_conn()
                cur = conn.cursor()
                try:
                    cur.execute("""INSERT INTO clientes
                                   (codigo, nombre, nif, direccion, telefono, email, calle, numero_dir, escalera, piso, puerta, cp, localidad, provincia)
                                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                                (cli_cod.strip(), cli_nom.strip(), cli_nif.strip(), dir_completa, cli_tel.strip(), cli_ema.strip(),
                                 cli_calle.strip(), cli_num.strip(), cli_esc.strip(), cli_piso.strip(), cli_pta.strip(),
                                 cli_cp.strip(), cli_loc.strip(), cli_prov.strip()))
                    conn.commit()
                    st.cache_data.clear()
                    st.success(f"Cliente {cli_cod.strip()} creado.")
                    st.rerun()
                except Exception as e:
                    conn.rollback()
                    st.error(f"Ese codigo ya existe o hubo un error: {e}")
                finally:
                    conn.close()

    if lista_cli:
        st.dataframe([
            {
                "Codigo": x[1], "Nombre": x[2], "NIF": x[3],
                "Direccion": x[4], "CP": x[12], "Localidad": x[13], "Provincia": x[14],
                "Telefono": x[5], "Email": x[6]
            } for x in lista_cli
        ], use_container_width=True, hide_index=True)

        cli_edit_map = {f"{x[1]} - {x[2]}": x for x in lista_cli}
        sel_cli_e = st.selectbox("Seleccionar cliente para editar o borrar", list(cli_edit_map.keys()), key="sel_cli_edit_box")
        c_row = cli_edit_map[sel_cli_e]
        cid_e = c_row[0]

        calle_val = c_row[7] if c_row[7] else (c_row[4] or "")

        e0, ea, eb = st.columns([1, 2, 1])
        e_cod = e0.text_input("Codigo Cliente", value=c_row[1] or "", key=f"eccod_{cid_e}")
        e_nom = ea.text_input("Nombre", value=c_row[2] or "", key=f"ecn_{cid_e}")
        e_nif = eb.text_input("NIF", value=c_row[3] or "", key=f"ecnif_{cid_e}")

        ed1, ed2, ed3, ed4, ed5 = st.columns([3, 1, 1, 1, 1])
        e_calle = ed1.text_input("Direccion", value=calle_val, key=f"eccalle_{cid_e}")
        e_num = ed2.text_input("Numero", value=c_row[8] or "", key=f"ecnum_{cid_e}")
        e_esc = ed3.text_input("Escalera", value=c_row[9] or "", key=f"ecesc_{cid_e}")
        e_piso = ed4.text_input("Piso", value=c_row[10] or "", key=f"ecpiso_{cid_e}")
        e_pta = ed5.text_input("Puerta", value=c_row[11] or "", key=f"ecpta_{cid_e}")

        ed6, ed7, ed8 = st.columns([1, 2, 2])
        e_cp = ed6.text_input("Codigo Postal", value=c_row[12] or "", key=f"eccp_{cid_e}")
        e_loc = ed7.text_input("Localidad", value=c_row[13] or "", key=f"ecloc_{cid_e}")
        e_prov = ed8.text_input("Provincia", value=c_row[14] or "", key=f"ecprov_{cid_e}")

        ec, ed = st.columns(2)
        e_tel = ec.text_input("Telefono", value=c_row[5] or "", key=f"ectel_{cid_e}")
        e_ema = ed.text_input("Email", value=c_row[6] or "", key=f"ecema_{cid_e}")

        b_cl1, b_cl2 = st.columns(2)
        if b_cl1.button("Guardar Cambios Cliente", use_container_width=True):
            dir_edit_completa = formatear_direccion(e_calle, e_num, e_esc, e_piso, e_pta, e_cp, e_loc, e_prov)
            conn = get_conn()
            cur = conn.cursor()
            try:
                cur.execute("""UPDATE clientes SET
                               codigo=%s, nombre=%s, nif=%s, direccion=%s, telefono=%s, email=%s,
                               calle=%s, numero_dir=%s, escalera=%s, piso=%s, puerta=%s, cp=%s, localidad=%s, provincia=%s
                               WHERE id=%s""",
                            (e_cod.strip(), e_nom.strip(), e_nif.strip(), dir_edit_completa, e_tel.strip(), e_ema.strip(),
                             e_calle.strip(), e_num.strip(), e_esc.strip(), e_piso.strip(), e_pta.strip(),
                             e_cp.strip(), e_loc.strip(), e_prov.strip(), cid_e))
                conn.commit()
                st.cache_data.clear()
                st.success("Cliente actualizado.")
                st.rerun()
            except Exception as e:
                conn.rollback()
                st.error(f"Error al actualizar (revisa que el codigo no este repetido): {e}")
            finally:
                conn.close()
        if b_cl2.button("Borrar Cliente", use_container_width=True):
            def _del_cli():
                c_del = get_conn()
                cur_d = c_del.cursor()
                cur_d.execute("DELETE FROM clientes WHERE id=%s", (cid_e,))
                c_del.commit()
                c_del.close()
            confirmar_borrado(
                f"Borrar cliente {c_row[2]}",
                "¿Seguro que deseas eliminar este cliente? Si tiene facturas asociadas podrian quedar huerfanas.",
                _del_cli
            )

# ================= TAB 5: MIS DATOS =================
with tab5:
    em = cargar_emisor()

    with st.form("form_emisor"):
        st.markdown("**Datos de cabecera de ANSIRE**")
        em_nom = st.text_input("Nombre / Razon Social", value=em[0] or "")
        em_nif = st.text_input("NIF / CIF", value=em[1] or "")
        em_dir = st.text_input("Direccion", value=em[2] or "")
        em_tel = st.text_input("Telefono", value=em[3] or "")
        em_ema = st.text_input("Email", value=em[4] or "")
        em_iba = st.text_input("IBAN", value=em[5] or "")
        if st.form_submit_button("Guardar Mis Datos"):
            conn = get_conn()
            cur = conn.cursor()
            cur.execute("UPDATE emisor SET nombre=%s, nif=%s, direccion=%s, telefono=%s, email=%s, iban=%s WHERE id=1",
                        (em_nom.strip(), em_nif.strip(), em_dir.strip(), em_tel.strip(), em_ema.strip(), em_iba.strip()))
            conn.commit()
            conn.close()
            st.cache_data.clear()
            st.success("Datos de empresa guardados.")

    st.divider()
    st.subheader("Zona de Reinicio (Limpiar pruebas)")
    st.caption("Usa estas opciones si quieres borrar las pruebas y empezar la numeracion desde cero (conservando tus datos de empresa y tu catalogo).")
    zr1, zr2 = st.columns(2)
    with zr1:
        confirm_docs = st.checkbox("Confirmar borrado de todos los documentos")
        if st.button("Borrar TODOS los Documentos (Reiniciar facturas/presupuestos)", use_container_width=True):
            if confirm_docs:
                conn = get_conn()
                cur = conn.cursor()
                cur.execute("TRUNCATE TABLE lineas, documentos RESTART IDENTITY")
                conn.commit()
                conn.close()
                st.cache_data.clear()
                st.success("Todos los documentos borrados y contadores a cero.")
                st.rerun()
            else:
                st.warning("Marca primero la casilla de confirmacion.")
    with zr2:
        confirm_cli = st.checkbox("Confirmar borrado de todos los clientes")
        if st.button("Borrar TODOS los Clientes (Reiniciar CLI-001)", use_container_width=True):
            if confirm_cli:
                conn = get_conn()
                cur = conn.cursor()
                cur.execute("TRUNCATE TABLE clientes RESTART IDENTITY")
                conn.commit()
                conn.close()
                st.cache_data.clear()
                st.success("Todos los clientes borrados y contador reiniciado a CLI-001.")
                st.rerun()
            else:
                st.warning("Marca primero la casilla de confirmacion.")

